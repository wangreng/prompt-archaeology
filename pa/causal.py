"""Read-only observational contrasts. No provider, embeddings, or inferred model IDs."""
from collections import defaultdict
from datetime import datetime, timezone
import math
import random
import re
from statistics import mean
from .ingest import CORRECTION

TRAITS = ('constraints', 'examples', 'context')
OUTCOMES = {'correction_loops': 'Correction follow-ups',
            'turns_to_success': 'Requests before resolution acknowledgement',
            'abandoned': 'No resolution acknowledgement (proxy)'}
ACK = re.compile(r'^(?:(?:great|perfect|thanks|thank you)[,! .]+)?(?:that works|it works|works now|that fixed it|this works|solved|fixed|all tests pass|tests pass)(?:[!., ]*(?:thanks|thank you)[!. ]*|[!. ]*)$', re.I)
NEGATIVE = re.compile(r'\b(but|not|no|fails?|wrong|still|however)\b|\?', re.I)


def extract_features(conversation, turns, task):
    """Features use first user prompt only; acknowledgements never imply verified success."""
    turns = sorted((t for t in turns if t.get('role', 'user') in (None, 'user', 'human')),
                   key=lambda t: (t.get('position') or 0, t.get('id') or ''))
    prompt = (turns[0].get('text') if turns else conversation.get('prompt')) or ''
    try:
        date = datetime.fromisoformat(str(conversation.get('created_at')).replace('Z', '+00:00'))
        date = date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date.astimezone(timezone.utc)
        month, quarter = date.strftime('%Y-%m'), f'{date.year}-Q{(date.month-1)//3+1}'
        dated = date.isoformat()
    except (TypeError, ValueError):
        month = quarter = dated = 'unknown'
    fenced = re.findall(r'```[\s\S]*?(?:```|$)', prompt)
    context_chars = sum(map(len, fenced))
    remaining = re.sub(r'```[\s\S]*?(?:```|$)', '', prompt)
    if len(remaining) > 2000 or re.search(r'(?im)^(?:traceback|error:|file:|diff --git|@@ |\s*(?:def |class |import |const |function ))', remaining):
        context_chars += len(remaining)
    constraints = bool(re.search(r"\b(must|don['’]t|do not|only|should)\b|^\s*\d+[.)]\s", prompt, re.I | re.M))
    examples = bool(fenced or re.search(r'\b(for example|e\.g\.|sample|example|input\s*:|output\s*:)', prompt, re.I))
    # Require an explicit acknowledgement after a request; count requests, not the acknowledgement.
    success = next((i for i, t in enumerate(turns) if i and ACK.search((t.get('text') or '').strip())
                    and not NEGATIVE.search(t.get('text') or '')), None)
    corrections = conversation.get('corrections')
    if corrections is None and turns:
        corrections = sum(bool(t.get('followup_kind') == 'correction' or t.get('is_correction')
                               or CORRECTION.search((t.get('text') or '').strip())) for t in turns[1:])
    has_prompt = bool(prompt.strip())
    return {'id': conversation.get('id'), 'model': str(conversation.get('model') or 'unknown'),
            'month': month, 'quarter': quarter, 'date': dated, 'task': task or 'unknown',
            'prompt_chars': len(prompt) if has_prompt else None, 'length_bucket': 'unknown' if not has_prompt else 'short' if len(prompt) < 180 else 'medium' if len(prompt) <= 2000 else 'long',
            'constraints': constraints if has_prompt else None, 'examples': examples if has_prompt else None, 'context': context_chars > 0 if has_prompt else None,
            'context_chars': context_chars if has_prompt else None, 'context_bucket': 'unknown' if not has_prompt else 'none' if not context_chars else 'short' if context_chars <= 2000 else 'long',
            'correction_loops': corrections, 'turns_to_success': success, 'abandoned': int(success is None) if turns else None}


def read_features(db):
    conversations = db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.prompt AS prompt,c.model AS model,c.created_at AS created_at,c.corrections AS corrections ORDER BY c.id')
    turns = defaultdict(list)
    for t in db.execute('MATCH(c:Conversation)-[:CONTAINS]->(t:Turn) RETURN c.id AS cid,t.id AS id,t.text AS text,t.role AS role,t.position AS position,t.is_correction AS is_correction,t.followup_kind AS followup_kind'):
        turns[t['cid']].append(t)
    tasks = defaultdict(set)
    topics = defaultdict(set)
    for row in db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN c.id AS cid,t.id AS task'):
        tasks[row['cid']].add(row['task'])
    for row in db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:Topic) RETURN c.id AS cid,t.id AS task'):
        topics[row['cid']].add(row['task'])
    # A combination of existing memberships is a stratum; never duplicate conversations.
    return [extract_features(c, turns[c['id']], ' + '.join(sorted(tasks[c['id']] or topics[c['id']]))) for c in conversations]


def _summary(groups, samples, rng):
    """Pooled-size weighted standardized mean difference over fixed eligible strata."""
    n0 = sum(len(a) for a, b in groups)
    n1 = sum(len(b) for a, b in groups)
    n = n0 + n1
    if not groups or not n0 or not n1:
        return {'effect': None, 'ci': None, 'n': n, 'n0': n0, 'n1': n1}
    weights = [(len(a)+len(b))/n for a, b in groups]
    effect = sum(w*(mean(b)-mean(a)) for w, (a, b) in zip(weights, groups))
    draws = sorted(sum(w*(mean(rng.choices(b, k=len(b)))-mean(rng.choices(a, k=len(a))))
                       for w, (a, b) in zip(weights, groups)) for _ in range(samples))
    return {'effect': effect, 'ci': [draws[int(.025*(samples-1))], draws[int(.975*(samples-1))]],
            'n': n, 'n0': n0, 'n1': n1}


def estimate(rows, treatment, outcome, strata, *, samples=400, seed=1729):
    """Difference arm 1 minus arm 0; each adjusted arm needs n>=3.

    Percentile bootstrap resamples within each arm/stratum, holding observed
    stratum weights fixed. CIs condition on overlap and are not causal guarantees.
    """
    if samples < 2:
        raise ValueError('At least two bootstrap samples required')
    cells = defaultdict(lambda: [[], []])
    pooled = [[], []]
    missing = 0
    for row in rows:
        arm = row.get(treatment)
        if arm not in (0, 1):
            continue
        y = row.get(outcome)
        if y is None or not isinstance(y, (int, float)) or not math.isfinite(y):
            missing += 1
            continue
        pooled[int(arm)].append(y)
        cells[tuple(str(row.get(s, 'unknown')) for s in strata)][int(arm)].append(y)
    pooled = [sorted(a) for a in pooled]
    groups, details = [], []
    for key, (a, b) in sorted(cells.items()):
        a, b = sorted(a), sorted(b)
        eligible = min(len(a), len(b)) >= 3 and not any(v in ('unknown', 'None') for v in key)
        if eligible:
            groups.append((a, b))
        details.append({'label': ' · '.join(key), 'n0': len(a), 'n1': len(b), 'n': len(a)+len(b),
                        'eligible': eligible, 'effect': mean(b)-mean(a) if a and b else None})
    adjusted = _summary(groups, samples, random.Random(seed))
    for s in details:
        s['weight'] = s['n']/adjusted['n'] if s['eligible'] else 0
    return {'naive': _summary([pooled], samples, random.Random(seed)), 'adjusted': adjusted,
            'strata': details, 'missing_outcome': missing, 'adjusters': list(strata)}


def analyze(rows, outcome='correction_loops', time=True, older=None, newer=None):
    if outcome not in OUTCOMES:
        raise ValueError('Unknown outcome')
    known = sorted({r['model'] for r in rows if r['model'] != 'unknown'})
    first = {m: min(r['date'] for r in rows if r['model'] == m) for m in known}
    models = sorted(known, key=lambda m: (first[m], m))
    dated_models = [m for m in models if first[m] != 'unknown']
    older = older or (dated_models[0] if dated_models else None)
    newer = newer or (dated_models[-1] if len(dated_models) > 1 else None)
    if (older and older not in models) or (newer and newer not in models) or (newer and older == newer):
        raise ValueError('Choose two distinct recorded models')
    common = ['task'] + (['quarter'] if time else [])
    model_rows = [dict(r, treatment=int(r['model'] == newer)) for r in rows
                  if newer and r['model'] in (older, newer)]
    comparisons = [{'title': 'Model difference', 'control': older or 'No recorded model',
                    'treated': newer or 'No second model',
                    'estimate': estimate(model_rows, 'treatment', outcome, common + list(TRAITS) + ['length_bucket', 'context_bucket'])}]
    for trait in TRAITS:
        eligible = [r for r in rows if r['model'] != 'unknown']
        adjusters = common + ['model'] + [t for t in TRAITS if t != trait] + ['length_bucket']
        # Context amount is part of the context treatment, not an adjustment variable for it.
        if trait != 'context':
            adjusters += ['context_bucket']
        comparisons.append({'title': trait.capitalize(), 'control': 'Without '+trait, 'treated': 'With '+trait,
                            'estimate': estimate(eligible, trait, outcome, adjusters)})
    return {'total': len(rows), 'unknown_models': sum(r['model'] == 'unknown' for r in rows),
            'unknown_tasks': sum(r['task'] == 'unknown' for r in rows),
            'unknown_dates': sum(r['date'] == 'unknown' for r in rows),
            'acknowledged': sum(r['turns_to_success'] is not None for r in rows),
            'models': models, 'older': older, 'newer': newer,
            'outcome': outcome, 'outcomes': OUTCOMES, 'time': time, 'comparisons': comparisons}
