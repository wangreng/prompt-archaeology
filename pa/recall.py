"""Read-only topic recall: locate matching topic(s) and build a token-bounded Topic Brief."""
from collections import Counter, defaultdict
import json
import math
import re
import numpy as np

from .local_agents import redact
from .ontology_view import centroid
from .search import search
from .wiki_view import period_label, prose

# Calibrated confidence thresholds for local hybrid recall (all-MiniLM-L6-v2).
MIN_VECTOR_ONLY_SCORE = 0.72
MIN_HYBRID_VECTOR_SCORE = 0.62
MIN_CJK_VECTOR_ONLY_SCORE = 0.90
STRONG_VECTOR_SCORE = 0.80
SECONDARY_TOPIC_RATIO = 0.45
MAX_PROMPT_CHARS = 2000
DEFAULT_TOKEN_BUDGET = 2200
MIN_TOKEN_BUDGET = 600
MAX_TOKEN_BUDGET = 4000

_ACRONYMS = {
    'ai': 'AI',
    'agi': 'AGI',
    'api': 'API',
    'cli': 'CLI',
    'cpu': 'CPU',
    'css': 'CSS',
    'csv': 'CSV',
    'db': 'DB',
    'f1': 'F1',
    'gpu': 'GPU',
    'html': 'HTML',
    'http': 'HTTP',
    'https': 'HTTPS',
    'ia': 'IA',
    'ios': 'iOS',
    'json': 'JSON',
    'llm': 'LLM',
    'mcp': 'MCP',
    'nfl': 'NFL',
    'os': 'OS',
    'pr': 'PR',
    'sdk': 'SDK',
    'sql': 'SQL',
    'ui': 'UI',
    'url': 'URL',
    'ux': 'UX',
}

# Curated 2-char domain/technical tokens allowed during lexical matching.
_SHORT_DOMAIN_TOKENS = frozenset({
    'ai', 'cd', 'ci', 'db', 'dl', 'f1', 'go', 'io', 'ip', 'js',
    'k8', 'ml', 'os', 'pr', 'py', 'qa', 'rl', 'ts', 'ui', 'ux', '5g',
})

_STOPWORDS = frozenset({
    # English function words & common 2-letter words
    'a', 'about', 'after', 'all', 'also', 'am', 'an', 'and', 'any', 'are', 'as', 'at',
    'be', 'been', 'before', 'being', 'between', 'both', 'but', 'by',
    'can', 'could', 'de', 'did', 'do', 'does', 'down',
    'each', 'en', 'few', 'for', 'from',
    'get', 'give', 'go', 'good', 'had', 'has', 'have', 'he', 'help', 'her', 'here',
    'hey', 'hi', 'him', 'his', 'how',
    'i', 'if', 'in', 'into', 'is', 'it', 'its',
    'just', 'know', 'la', 'like', 'make', 'may', 'me', 'might', 'more', 'most', 'must', 'my',
    'need', 'new', 'no', 'not', 'now',
    'of', 'off', 'ok', 'okay', 'on', 'one', 'only', 'or', 'other', 'our', 'out', 'over', 'own',
    'please', 'pm', 're',
    'same', 'shall', 'she', 'should', 'show', 'so', 'some', 'something', 'still', 'such',
    'tell', 'than', 'thanks', 'that', 'the', 'their', 'them', 'then', 'there', 'these',
    'they', 'thing', 'things', 'think', 'this', 'those', 'through', 'time', 'to', 'too', 'try',
    'up', 'us', 'use', 'used', 'using',
    'very', 'vs',
    'want', 'was', 'way', 'we', 'were', 'what', 'when', 'where', 'which', 'who', 'whom',
    'whose', 'why', 'will', 'with', 'work', 'working', 'works', 'would', 'write',
    'explain', 'question', 'answer', 'best', 'hello', 'you', 'your',
    # Chinese function words
    '什么', '怎么', '为什么', '可以', '能否', '请问', '一下', '这个', '那个',
    '这里', '那里', '我们', '你们', '他们', '自己', '还是', '或者', '但是',
    '因为', '所以', '如果', '已经', '没有', '不是', '就是', '一个', '一些',
    '如何', '是否', '关于', '帮我', '帮忙', '解释', '介绍', '告诉我',
})

_TRIVIAL_CORRECTIONS = frozenset({
    'no', 'no.', 'nope', 'wrong', 'wrong.', 'incorrect', 'incorrect.', 'not quite',
    'actually', 'try again', 'fix it', 'please fix', 'ok', 'okay',
    '不是', '不对', '错了', '不行', '没用', '算了', '算了吧', '再来', '重写', '重来', '不对吧',
})

_CJK_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]')
_ASCII_WORD_RE = re.compile(r'[A-Za-z0-9_]+')
_CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]+')


def _display_label(value):
    text = str(value or '').strip()
    if not text:
        return ''
    out = []
    for i, word in enumerate(text.split()):
        bare = re.sub(r'^[^A-Za-z0-9]+|[^A-Za-z0-9]+$', '', word).lower()
        if bare in _ACRONYMS:
            out.append(re.sub(re.escape(bare), _ACRONYMS[bare], word, flags=re.I))
        elif i == 0 and word.islower():
            out.append(word[:1].upper() + word[1:])
        else:
            out.append(word)
    return ' '.join(out)


def _plural(count, singular, plural=None):
    word = singular if abs(count) == 1 else (plural or f'{singular}s')
    return f'{count} {word}'


def _excerpt(text, limit=180):
    cleaned = ' '.join((text or '').split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit - 1].rstrip() + '…'


def _has_cjk(text):
    return bool(_CJK_RE.search(text or ''))


def _estimate_tokens(text):
    """Deterministic bilingual token estimator (~1 token/CJK char, ~1 token/4 ASCII chars)."""
    if not text:
        return 0
    cjk_chars = len(_CJK_RE.findall(text))
    non_cjk_chars = max(0, len(text) - cjk_chars)
    return int(math.ceil(cjk_chars * 1.05 + non_cjk_chars / 4.0))


def _tokens(text):
    """Extract meaningful domain tokens while suppressing 2-letter English noise."""
    raw = text or ''
    found = []
    seen = set()

    def _add(tok):
        if tok and tok not in seen:
            seen.add(tok)
            found.append(tok)

    for m in _ASCII_WORD_RE.finditer(raw):
        word = m.group(0)
        low = word.casefold()
        if low in _STOPWORDS:
            continue
        if len(low) >= 3:
            _add(low)
        elif len(low) == 2 and (low in _SHORT_DOMAIN_TOKENS or word.isupper()):
            _add(low)

    for m in _CJK_RUN_RE.finditer(raw):
        run = m.group(0)
        if len(run) < 2 or run in _STOPWORDS:
            continue
        _add(run)
        if len(run) >= 4:
            # Emit 2-char CJK chunks for overlap checks against longer Chinese sentences.
            for i in range(0, len(run) - 1):
                bi = run[i:i + 2]
                if bi not in _STOPWORDS:
                    _add(bi)
    return found


def _core_tokens(text):
    """Top-level tokens without CJK bigram expansion (for counting query specificity)."""
    raw = text or ''
    found = []
    seen = set()
    for m in _ASCII_WORD_RE.finditer(raw):
        word = m.group(0)
        low = word.casefold()
        if low in _STOPWORDS:
            continue
        if len(low) >= 3 or (len(low) == 2 and (low in _SHORT_DOMAIN_TOKENS or word.isupper())):
            if low not in seen:
                seen.add(low)
                found.append(low)
    for m in _CJK_RUN_RE.finditer(raw):
        run = m.group(0)
        if len(run) >= 2 and run not in _STOPWORDS and run not in seen:
            seen.add(run)
            found.append(run)
    return found


def _format_gap(minutes):
    if minutes is None:
        return ''
    if minutes < 1:
        return '<1m'
    if minutes < 60:
        return f'{int(round(minutes))}m'
    if minutes < 1440:
        return f'{int(round(minutes / 60))}h'
    return f'{int(round(minutes / 1440))}d'


def _format_delta(value, unit=''):
    if value is None:
        return None
    sign = '+' if value >= 0 else ''
    if not unit:
        return f'{sign}{value:g}'
    singular = unit[:-1] if unit.endswith('s') and len(unit) > 1 else unit
    label = singular if abs(value) == 1 else unit
    return f'{sign}{value:g} {label}'


def _format_habit(habit):
    name = (habit.get('name') or '').replace('_', ' ')
    raw = habit.get('value')
    if raw is None or raw == '':
        return name
    raw_str = str(raw)
    if habit.get('name', '').endswith('_share'):
        try:
            return f'{name}: {float(raw_str) * 100:.0f}%'
        except ValueError:
            pass
    if raw_str.startswith('{'):
        try:
            data = json.loads(raw_str)
            if isinstance(data, dict):
                parts = [f'{k} {v}' for k, v in data.items() if v]
                return f"{name}: {', '.join(parts)}" if parts else name
        except ValueError:
            pass
    try:
        num = float(raw_str)
        return f'{name}: {num:g}'
    except ValueError:
        return f'{name}: {raw_str}'


def _match_channels(hit):
    has_ft = hit.get('fulltext_rank') is not None
    has_vec = hit.get('vector_rank') is not None
    if has_ft and has_vec:
        return 'words & meaning'
    if has_ft:
        return 'words'
    if has_vec:
        return 'meaning'
    return 'label'


def _lexical_overlap(query_tokens, core_query_tokens, haystack_text):
    """Return (matched_count, ratio) against a lowercased haystack."""
    if not query_tokens or not haystack_text:
        return 0, 0.0
    haystack = haystack_text.casefold()
    hay_ascii = set(_ASCII_WORD_RE.findall(haystack))
    matched_core = 0
    for tok in core_query_tokens:
        if _has_cjk(tok):
            if tok in haystack:
                matched_core += 1
            elif len(tok) >= 4:
                bis = [tok[i:i + 2] for i in range(len(tok) - 1) if tok[i:i + 2] not in _STOPWORDS]
                if any(bi in haystack for bi in bis):
                    matched_core += 1
        elif len(tok) <= 2:
            if tok in hay_ascii:
                matched_core += 1
        else:
            if tok in hay_ascii or tok in haystack:
                matched_core += 1
    denom = max(1, len(core_query_tokens))
    return matched_core, matched_core / denom


def _evaluate_hit(hit, query_tokens, core_query_tokens, is_cjk_query):
    """Assess whether a search hit clears confidence threshold; returns (relevant, confidence)."""
    vscore = float(hit['vector_score']) if hit.get('vector_score') is not None else 0.0
    haystack = ((hit.get('title') or '') + ' ' + (hit.get('excerpt') or '')).strip()
    overlap_count, overlap_ratio = _lexical_overlap(query_tokens, core_query_tokens, haystack)
    has_ft = hit.get('fulltext_rank') is not None

    # 1) Hybrid match: both meaningful lexical overlap and semantic signal.
    if overlap_count >= 1 and vscore >= MIN_HYBRID_VECTOR_SCORE:
        conf = min(1.0, 0.55 * vscore + 0.45 * min(1.0, overlap_ratio + 0.25))
        return True, conf

    # 2) Strong lexical match (fulltext rank + real non-stopword overlap).
    if has_ft and overlap_count >= 1:
        if overlap_count >= 2 or (len(core_query_tokens) <= 2 and overlap_ratio >= 0.5):
            conf = min(0.92, 0.58 + 0.14 * min(overlap_count, 3) + 0.12 * max(0.0, vscore - 0.5))
            return True, conf

    # 3) Strong vector-only match (higher bar; stricter for CJK due to English-centric embeddings).
    vec_bar = MIN_CJK_VECTOR_ONLY_SCORE if is_cjk_query else MIN_VECTOR_ONLY_SCORE
    if vscore >= vec_bar:
        conf = min(0.95, max(0.55, vscore))
        return True, conf

    return False, min(vscore, 0.45)


def _is_substantive_correction(text):
    """Filter out bare 2-char / context-free interjections like '不是' or 'no'."""
    cleaned = ' '.join((text or '').split()).strip()
    if not cleaned:
        return False
    stripped = re.sub(r'^[\s\W_]+|[\s\W_]+$', '', cleaned, flags=re.UNICODE).casefold()
    if not stripped or stripped in _TRIVIAL_CORRECTIONS:
        return False
    cjk_count = len(_CJK_RE.findall(cleaned))
    if cjk_count > 0:
        return cjk_count >= 5 or len(cleaned) >= 12
    words = [w for w in _ASCII_WORD_RE.findall(cleaned) if len(w) >= 2]
    return len(cleaned) >= 14 and len(words) >= 3


def _norm_statement(text):
    return ' '.join(re.sub(r'\s+', ' ', (text or '')).strip().casefold().split())


def _topic_embeddings(db):
    """Return {topic_id: unit centroid} from TaskIntent.embedding (reuses ontology_view)."""
    buckets = defaultdict(list)
    for row in db.execute(
        'MATCH (i:TaskIntent)-[:IN_TOPIC]->(t:Topic) '
        'WHERE i.embedding IS NOT NULL '
        'RETURN t.id AS tid, i.embedding AS embedding'
    ):
        buckets[row['tid']].append(row['embedding'])
    out = {}
    for tid, vecs in buckets.items():
        c = centroid(vecs)
        if c is not None:
            out[tid] = c
    return out


def _build_evolution_arc(conversations, evolution, decisions, proposals):
    """Synthesize a 2-4 bullet chronological evolution arc grounded in observed graph edges/chats."""
    if not conversations:
        return []
    conv_map = {c['id']: c for c in conversations}
    bullets = []

    if evolution:
        # Sort edges chronologically by source date, then target date.
        ordered = sorted(
            evolution,
            key=lambda e: (
                conv_map.get(e['source'], {}).get('created_at') or '',
                conv_map.get(e['target'], {}).get('created_at') or '',
                e['relation'] != 'RETRIED_AS',
                e['source'],
            ),
        )
        retries = [e for e in ordered if e['relation'] == 'RETRIED_AS']
        revisits = [e for e in ordered if e['relation'] == 'REVISITED_AS']

        chosen_edges = []
        # Always include up to 2 highest-signal retries (strongest turn drop first, then chronological).
        if retries:
            top_retries = sorted(
                retries,
                key=lambda e: (not e.get('verified'), e.get('turns_delta') if e.get('turns_delta') is not None else 0, conv_map.get(e['source'], {}).get('created_at') or ''),
            )[:2]
            chosen_edges.extend(top_retries)

        # Include revisits: if >2 revisits form a chain, collapse into earliest-to-latest progression;
        # otherwise include up to 2 chronological revisits.
        if len(revisits) > 2 and not retries:
            first_e = revisits[0]
            last_e = revisits[-1]
            start_c = conv_map.get(first_e['source'], {})
            end_c = conv_map.get(last_e['target'], {})
            # Bullet 1: starting point (and any proposal/decision context)
            first_note = f"Started with {start_c.get('title', 'initial chat')} ({_plural(start_c.get('turns') or 0, 'turn')}, {_plural(start_c.get('corrections') or 0, 'correction')})"
            bullets.append({
                'date': start_c.get('date') or 'undated',
                'kind': 'milestone',
                'summary': first_note,
                'detail': f"`{start_c.get('id')}`",
                'conversation_ids': [start_c['id']] if start_c.get('id') else [],
            })
            # Bullet 2: decision landed or first revisit transition
            if decisions:
                dec = decisions[0]
                bullets.append({
                    'date': dec.get('period') or 'undated',
                    'kind': 'decision',
                    'summary': f"Decision recorded: {_excerpt(dec['statement'], 140)}",
                    'detail': f"fact `{dec['id']}`" + (f" · src `{dec['evidence_ids'][0]}`" if dec.get('evidence_ids') else ''),
                    'conversation_ids': dec.get('evidence_ids', [])[:1],
                })
            # Bullet 3: cross-era revisit arc
            era_start = first_e.get('inferred_era_from') or start_c.get('model_era') or ''
            era_end = last_e.get('inferred_era_to') or end_c.get('model_era') or ''
            era_note = f" across {era_start} → {era_end} (inferred eras)" if era_start and era_end and era_start != era_end else ''
            t_delta = (end_c.get('turns') or 0) - (start_c.get('turns') or 0)
            c_delta = (end_c.get('corrections') or 0) - (start_c.get('corrections') or 0)
            bullets.append({
                'date': f"{start_c.get('date') or '?'} → {end_c.get('date') or '?'}",
                'kind': 'revisit',
                'summary': (
                    f"Revisited {len(revisits)} times{era_note}: "
                    f"{start_c.get('turns', '?')}t/{start_c.get('corrections', '?')}c → "
                    f"{end_c.get('turns', '?')}t/{end_c.get('corrections', '?')}c "
                    f"({_format_delta(t_delta, 'turns')}, {_format_delta(c_delta, 'corrections')})"
                ),
                'detail': f"`{first_e['source']}` → `{last_e['target']}`",
                'conversation_ids': [cid for cid in (first_e['source'], last_e['target']) if cid],
            })
            # Bullet 4: latest conversation if distinct from last_e target
            latest_c = conversations[-1]
            if latest_c['id'] != last_e['target'] and len(bullets) < 4:
                bullets.append({
                    'date': latest_c.get('date') or 'undated',
                    'kind': 'latest',
                    'summary': f"Latest chat: {latest_c['title']} ({_plural(latest_c['turns'], 'turn')}, {_plural(latest_c['corrections'], 'correction')})",
                    'detail': f"`{latest_c['id']}`",
                    'conversation_ids': [latest_c['id']],
                })
            return bullets[:4]

        # Standard case: retries + up to 2 revisits, chronologically sorted
        for e in revisits[:2]:
            if e not in chosen_edges:
                chosen_edges.append(e)
        chosen_edges.sort(key=lambda e: (conv_map.get(e['source'], {}).get('created_at') or '', conv_map.get(e['target'], {}).get('created_at') or '', e['source']))

        touched = set()
        for e in chosen_edges[:3]:
            a = conv_map.get(e['source'], {})
            b = conv_map.get(e['target'], {})
            touched.update((e['source'], e['target']))
            is_retry = e['relation'] == 'RETRIED_AS'
            gap = _format_gap(e.get('gap_minutes'))
            delta_bits = []
            td = _format_delta(e.get('turns_delta'), 'turns')
            cd = _format_delta(e.get('corrections_delta'), 'corrections')
            if td:
                delta_bits.append(td)
            if cd:
                delta_bits.append(cd)
            delta_str = ', '.join(delta_bits)
            era_str = ''
            if e.get('inferred_era_from') and e.get('inferred_era_to') and e['inferred_era_from'] != e['inferred_era_to']:
                era_str = f" · {e['inferred_era_from']} → {e['inferred_era_to']} (inferred)"
            verb = f"Retried {gap} later" if is_retry and gap else ('Retried in fresh chat' if is_retry else (f"Revisited {gap} later" if gap else 'Revisited later'))
            date_label = a.get('date') or '?'
            if b.get('date') and b.get('date') != date_label:
                date_label = f"{date_label} → {b['date']}"
            summary = (
                f"{verb}: {a.get('turns', '?')}t/{a.get('corrections', '?')}c → "
                f"{b.get('turns', '?')}t/{b.get('corrections', '?')}c"
                + (f" ({delta_str})" if delta_str else '')
                + era_str
            )
            bullets.append({
                'date': date_label,
                'kind': 'retry' if is_retry else 'revisit',
                'summary': summary,
                'detail': f"{e['relation']} · `{e['source']}` → `{e['target']}`",
                'conversation_ids': [e['source'], e['target']],
            })

        # Add latest conversation milestone if not already covered and we have room (up to 4 bullets).
        latest_c = conversations[-1]
        if latest_c['id'] not in touched and len(bullets) < 4:
            bullets.append({
                'date': latest_c.get('date') or 'undated',
                'kind': 'latest',
                'summary': f"Latest chat: {latest_c['title']} ({_plural(latest_c['turns'], 'turn')}, {_plural(latest_c['corrections'], 'correction')})",
                'detail': f"`{latest_c['id']}`",
                'conversation_ids': [latest_c['id']],
            })
        elif len(bullets) < 2 and len(conversations) >= 2:
            # Ensure at least 2 chronological points when multiple chats exist.
            earliest_c = conversations[0]
            if earliest_c['id'] not in touched:
                bullets.insert(0, {
                    'date': earliest_c.get('date') or 'undated',
                    'kind': 'milestone',
                    'summary': f"Earlier chat: {earliest_c['title']} ({_plural(earliest_c['turns'], 'turn')}, {_plural(earliest_c['corrections'], 'correction')})",
                    'detail': f"`{earliest_c['id']}`",
                    'conversation_ids': [earliest_c['id']],
                })
        return bullets[:4]

    # No RETRIED_AS / REVISITED_AS edges: build 2-4 chronological milestones from conversations.
    milestones = []
    if len(conversations) <= 4:
        milestones = list(conversations)
    else:
        first_c = conversations[0]
        last_c = conversations[-1]
        middle = [c for c in conversations[1:-1]]
        # Pick up to 2 highest-signal middle chats (matched rank or highest friction/turns).
        middle.sort(key=lambda c: (not c.get('matched'), c.get('matched_rank') or 999, -(c.get('corrections') or 0), -(c.get('turns') or 0)))
        picked = [first_c] + sorted(middle[:2], key=lambda c: (c.get('created_at') or '', c['id'])) + [last_c]
        seen = set()
        for c in picked:
            if c['id'] not in seen:
                seen.add(c['id'])
                milestones.append(c)

    for idx, c in enumerate(milestones[:4]):
        role = 'Latest' if idx == len(milestones[:4]) - 1 and len(milestones) > 1 else ('Earliest' if idx == 0 and len(milestones) > 1 else 'Milestone')
        title_clean = _excerpt(c['title'], 90)
        prompt_clean = _excerpt(c.get('matched_excerpt') or c.get('prompt') or '', 110)
        extra_prompt = f" — “{prompt_clean}”" if prompt_clean and _norm_statement(prompt_clean) != _norm_statement(title_clean) else ''
        bullets.append({
            'date': c.get('date') or 'undated',
            'kind': 'latest' if role == 'Latest' else 'milestone',
            'summary': f"{role}: {title_clean} ({_plural(c['turns'], 'turn')}, {_plural(c['corrections'], 'correction')}){extra_prompt}",
            'detail': f"`{c['id']}`",
            'conversation_ids': [c['id']],
        })
    return bullets


def _starter_prompt_for(topics, query):
    """Build a topic-specific starter prompt for continuing in an MCP-capable AI client."""
    primary = topics[0]
    topic_label = primary['label']
    topic_id = primary['id']
    snippet = _excerpt(query, 140)
    return (
        f'Use the `recall_topic` MCP tool (or the `continue` prompt) for "{topic_label}" '
        f'(topic `{topic_id}`), respect my past decisions and corrections, and help me continue on: {snippet}'
    )


def _cypher_drilldown_hint(topics, conversations):
    """One concrete read-only Cypher snippet usable with pa mcp or Relate's Cypher MCP."""
    if conversations:
        cid = conversations[0]['id']
        return f"MATCH (c:Conversation {{id: '{cid}'}})-[:CONTAINS]->(t:Turn) RETURN t.position, t.text ORDER BY t.position"
    if topics and not topics[0].get('unclustered'):
        tid = topics[0]['id']
        return f"MATCH (c:Conversation)-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(t:Topic {{id: '{tid}'}}) RETURN c.id, c.created_at, c.title ORDER BY c.created_at DESC LIMIT 20"
    return "MATCH (t:Topic) RETURN t.id, t.label ORDER BY t.label LIMIT 25"


def recall_topic(db, prompt, max_topics=2, max_conversations=6, max_tokens=DEFAULT_TOKEN_BUDGET, embedder=None):
    """Locate matching topic(s) for a prompt and return a token-bounded Topic Brief + subgraph."""
    if not isinstance(prompt, str):
        raise ValueError('Prompt must be a string')
    cleaned = redact(prompt.strip())
    if not cleaned:
        raise ValueError('Provide a non-empty prompt')
    if len(cleaned) > MAX_PROMPT_CHARS:
        raise ValueError(f'Prompt accepts up to {MAX_PROMPT_CHARS} characters')
    if not 1 <= max_topics <= 5:
        raise ValueError('max_topics must be between 1 and 5')
    if not 1 <= max_conversations <= 20:
        raise ValueError('max_conversations must be between 1 and 20')
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not MIN_TOKEN_BUDGET <= max_tokens <= MAX_TOKEN_BUDGET:
        raise ValueError(f'max_tokens must be between {MIN_TOKEN_BUDGET} and {MAX_TOKEN_BUDGET}')

    query_slice = cleaned[:500]
    try:
        raw_hits = search(db, query_slice, limit=max(12, max_conversations * 2), embedder=embedder)
    except Exception:
        raw_hits = []

    query_tokens = _tokens(cleaned)
    core_query_tokens = _core_tokens(cleaned)
    is_cjk_query = _has_cjk(cleaned)

    hits = []
    hit_conf_by_cid = {}
    max_observed_conf = 0.0
    for h in raw_hits:
        relevant, conf = _evaluate_hit(h, query_tokens, core_query_tokens, is_cjk_query)
        max_observed_conf = max(max_observed_conf, conf)
        if relevant:
            h_copy = dict(h)
            h_copy['confidence'] = round(conf, 3)
            hits.append(h_copy)
            hit_conf_by_cid[h['id']] = conf

    hit_by_cid = {h['id']: h for h in hits}
    hit_rank_by_cid = {h['id']: idx + 1 for idx, h in enumerate(hits)}

    # Load Topic catalog and TaskIntent -> Topic map.
    all_topics = {
        r['id']: {'id': r['id'], 'label': _display_label(r['label'] or r['id'])}
        for r in db.execute('MATCH (t:Topic) RETURN t.id AS id, t.label AS label ORDER BY t.id')
    }
    intent_rows = db.execute(
        'MATCH (i:TaskIntent) '
        'OPTIONAL MATCH (i)-[:IN_TOPIC]->(t:Topic) '
        'RETURN i.id AS id, i.label AS label, i.verified AS verified, t.id AS topic_id '
        'ORDER BY i.id'
    )
    intents_by_id = {r['id']: r for r in intent_rows}
    topic_intents = defaultdict(list)
    for r in intent_rows:
        if r['topic_id'] and r['topic_id'] in all_topics:
            topic_intents[r['topic_id']].append(r['id'])

    # Map hit conversations to topics (standard path + legacy direct ABOUT Topic).
    hit_cids = [h['id'] for h in hits]
    conv_topics = defaultdict(set)
    if hit_cids:
        for r in db.execute(
            'MATCH (c:Conversation)-[:ABOUT]->(i:TaskIntent)-[:IN_TOPIC]->(t:Topic) '
            'WHERE c.id IN $ids RETURN c.id AS cid, t.id AS tid',
            {'ids': hit_cids},
        ):
            conv_topics[r['cid']].add(r['tid'])
        for r in db.execute(
            'MATCH (c:Conversation)-[:ABOUT]->(t:Topic) '
            'WHERE c.id IN $ids RETURN c.id AS cid, t.id AS tid',
            {'ids': hit_cids},
        ):
            conv_topics[r['cid']].add(r['tid'])

    # Score candidate topics from relevant search hits (diminishing returns so large catch-all
    # topics don't drown out focused matches) + specific Topic/TaskIntent label overlap.
    topic_scores = defaultdict(float)
    topic_hit_counts = Counter()
    topic_label_matches = set()
    topic_best_conf = defaultdict(float)

    for h in hits:
        cid = h['id']
        conf = hit_conf_by_cid.get(cid, 0.5)
        weight = float(h.get('score') or 0.01) * (0.6 + conf)
        if h.get('fulltext_rank') is not None:
            weight *= 1.2
        for tid in conv_topics.get(cid, ()):
            topic_hit_counts[tid] += 1
            # Diminishing weight beyond the top hits in a topic prevents giant catch-all buckets
            # from outranking a focused, exact-match topic purely on hit volume.
            rank_in_topic = topic_hit_counts[tid]
            if rank_in_topic <= 4:
                topic_scores[tid] += weight / math.sqrt(rank_in_topic)
            topic_best_conf[tid] = max(topic_best_conf[tid], conf)

    if core_query_tokens:
        query_set = set(core_query_tokens)
        for tid, info in all_topics.items():
            label_tokens = set(_core_tokens(info['label']))
            overlap = query_set & label_tokens
            if not overlap:
                continue
            ratio = len(overlap) / max(1, len(label_tokens))
            if len(overlap) >= 2 or (ratio >= 0.5 and (len(label_tokens) <= 2 or len(core_query_tokens) <= 2)):
                boost = 0.085 * ratio if (ratio >= 0.75 or len(overlap) >= 2) else 0.04 * ratio
                topic_scores[tid] += boost
                topic_label_matches.add(tid)
                topic_best_conf[tid] = max(topic_best_conf[tid], 0.78 if ratio >= 0.75 else 0.68)
        for iid, info in intents_by_id.items():
            tid = info.get('topic_id')
            if not tid or tid not in all_topics:
                continue
            label_tokens = set(_core_tokens(info.get('label') or ''))
            overlap = query_set & label_tokens
            if overlap and (len(overlap) >= 2 or (len(label_tokens) <= 2 and len(overlap) == len(label_tokens))):
                ratio = len(overlap) / max(1, len(label_tokens))
                topic_scores[tid] += 0.045 * ratio
                topic_label_matches.add(tid)
                topic_best_conf[tid] = max(topic_best_conf[tid], 0.70)

    ranked_topics = sorted(
        topic_scores.items(),
        key=lambda item: (-item[1], -topic_hit_counts[item[0]], item[0]),
    )

    selected_topic_ids = []
    if ranked_topics:
        top_score = ranked_topics[0][1]
        for tid, score in ranked_topics:
            if len(selected_topic_ids) >= max_topics:
                break
            if not selected_topic_ids or score >= top_score * SECONDARY_TOPIC_RATIO:
                selected_topic_ids.append(tid)

    unclustered_mode = False
    if not selected_topic_ids:
        if not hits:
            return _empty_result(cleaned, max_tokens=max_tokens, best_score=max_observed_conf)
        unclustered_mode = True
        selected_topic_ids = ['topic-unassigned']

    # Gather all conversations in the located topic(s).
    topic_all_convs = defaultdict(dict)
    if unclustered_mode:
        rows = db.execute(
            'MATCH (c:Conversation) WHERE c.id IN $ids '
            'RETURN c.id AS id, coalesce(c.title, c.prompt, c.id) AS title, '
            'c.prompt AS prompt, c.created_at AS created_at, c.turns AS turns, '
            'c.corrections AS corrections, c.model AS model, c.model_era AS model_era, '
            'c.patterns AS patterns, coalesce(c.source, c.platform, "unknown") AS source '
            'ORDER BY c.created_at, c.id',
            {'ids': hit_cids},
        )
        for r in rows:
            topic_all_convs['topic-unassigned'][r['id']] = r
    else:
        rows = db.execute(
            'MATCH (c:Conversation)-[:ABOUT]->(i:TaskIntent)-[:IN_TOPIC]->(t:Topic) '
            'WHERE t.id IN $tids '
            'RETURN DISTINCT t.id AS tid, c.id AS id, coalesce(c.title, c.prompt, c.id) AS title, '
            'c.prompt AS prompt, c.created_at AS created_at, c.turns AS turns, '
            'c.corrections AS corrections, c.model AS model, c.model_era AS model_era, '
            'c.patterns AS patterns, coalesce(c.source, c.platform, "unknown") AS source '
            'ORDER BY c.created_at, c.id',
            {'tids': selected_topic_ids},
        )
        for r in rows:
            tid = r['tid']
            topic_all_convs[tid][r['id']] = {k: v for k, v in r.items() if k != 'tid'}
        legacy_rows = db.execute(
            'MATCH (c:Conversation)-[:ABOUT]->(t:Topic) WHERE t.id IN $tids '
            'RETURN DISTINCT t.id AS tid, c.id AS id, coalesce(c.title, c.prompt, c.id) AS title, '
            'c.prompt AS prompt, c.created_at AS created_at, c.turns AS turns, '
            'c.corrections AS corrections, c.model AS model, c.model_era AS model_era, '
            'c.patterns AS patterns, coalesce(c.source, c.platform, "unknown") AS source '
            'ORDER BY c.created_at, c.id',
            {'tids': selected_topic_ids},
        )
        for r in legacy_rows:
            tid = r['tid']
            topic_all_convs[tid].setdefault(r['id'], {k: v for k, v in r.items() if k != 'tid'})

    all_topic_conv_map = {}
    conv_to_located_topics = defaultdict(list)
    for tid in selected_topic_ids:
        for cid, row in topic_all_convs[tid].items():
            all_topic_conv_map[cid] = row
            if tid not in conv_to_located_topics[cid]:
                conv_to_located_topics[cid].append(tid)

    all_topic_cids = sorted(all_topic_conv_map)
    if not all_topic_cids:
        return _empty_result(cleaned, max_tokens=max_tokens, best_score=max_observed_conf)

    # Determine calibrated match confidence & status.
    primary_tid = selected_topic_ids[0]
    best_hit_conf = max((hit_conf_by_cid[cid] for cid in hit_cids if cid in all_topic_conv_map), default=0.0)
    confidence = round(max(best_hit_conf, topic_best_conf.get(primary_tid, 0.0)), 3)
    primary_hits = [h for h in hits if h['id'] in all_topic_conv_map]
    has_hybrid_hit = any(h.get('fulltext_rank') is not None and h.get('vector_rank') is not None for h in primary_hits)
    has_high_vec = any((h.get('vector_score') or 0.0) >= STRONG_VECTOR_SCORE for h in primary_hits)
    if has_hybrid_hit or has_high_vec or len(primary_hits) >= 2 or (primary_tid in topic_label_matches and len(primary_hits) >= 1):
        match_status = 'strong'
    else:
        match_status = 'moderate'

    # Conversation -> TaskIntent map for topic conversations.
    conv_intents = defaultdict(list)
    intent_conv_counts = Counter()
    for r in db.execute(
        'MATCH (c:Conversation)-[:ABOUT]->(i:TaskIntent) WHERE c.id IN $ids '
        'RETURN DISTINCT c.id AS cid, i.id AS iid, i.label AS label, i.verified AS verified '
        'ORDER BY i.id',
        {'ids': all_topic_cids},
    ):
        conv_intents[r['cid']].append({'id': r['iid'], 'label': r['label'] or r['iid'], 'verified': bool(r['verified'])})
        intent_conv_counts[r['iid']] += 1

    # History edges (RETRIED_AS / REVISITED_AS) within topic conversations.
    raw_history = db.execute(
        'MATCH (a:Conversation)-[r:RETRIED_AS|REVISITED_AS]->(b:Conversation) '
        'WHERE a.id IN $ids AND b.id IN $ids '
        'RETURN a.id AS source, b.id AS target, type(r) AS relation, '
        'coalesce(r.intent_verified, false) AS verified, r.gap_minutes AS gap_minutes, '
        'r.turns_delta AS turns_delta, r.corrections_delta AS corrections_delta, '
        'r.prompt_similarity AS prompt_similarity, '
        'r.inferred_era_from AS inferred_era_from, r.inferred_era_to AS inferred_era_to '
        'ORDER BY a.created_at, b.created_at, a.id, b.id',
        {'ids': all_topic_cids},
    )

    # Commitment & topic Wiki facts linked to the located topic(s) — include both active and superseded.
    located_intent_ids = sorted({
        iid for tid in selected_topic_ids for iid in topic_intents.get(tid, ())
    } | {i['id'] for items in conv_intents.values() for i in items})
    topic_wiki_slugs = [f'topic-{tid}' for tid in selected_topic_ids if not unclustered_mode]
    existing_wiki_pages = {
        r['slug']
        for r in db.execute(
            'MATCH (p:WikiPage) WHERE p.slug IN $slugs RETURN p.slug AS slug',
            {'slugs': topic_wiki_slugs},
        )
    } if topic_wiki_slugs else set()

    raw_facts = db.execute(
        'MATCH (f:Fact) '
        'WHERE (f.subject IN $iids AND f.commitment IN ["proposed", "decided"]) '
        '   OR (f.page IN $slugs) '
        'RETURN properties(f) AS fact '
        'ORDER BY f.period_start DESC, f.id',
        {'iids': located_intent_ids, 'slugs': topic_wiki_slugs},
    ) if (located_intent_ids or topic_wiki_slugs) else []

    all_facts_by_id = {dict(row['fact'])['id']: dict(row['fact']) for row in raw_facts}
    all_fact_ids = sorted(all_facts_by_id)
    fact_links = []
    if all_fact_ids:
        fact_links = db.execute(
            'MATCH (a:Fact)-[r:LANDED_AS|SUPERSEDED_BY|CONTRADICTS]->(b:Fact) '
            'WHERE a.id IN $ids AND b.id IN $ids '
            'RETURN a.id AS source, b.id AS target, type(r) AS kind, r.at AS at, r.reason AS reason '
            'ORDER BY kind, source, target',
            {'ids': all_fact_ids},
        )
    fact_evidence = defaultdict(list)
    if all_fact_ids:
        for r in db.execute(
            'MATCH (f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence) WHERE f.id IN $ids '
            'RETURN DISTINCT f.id AS fid, e.cid AS cid ORDER BY fid, cid',
            {'ids': all_fact_ids},
        ):
            if r['cid']:
                fact_evidence[r['fid']].append(r['cid'])
        for r in db.execute(
            'MATCH (f:Fact)-[:EVIDENCED_BY]->(c) WHERE f.id IN $ids AND (c:Conversation OR c:Session) '
            'RETURN DISTINCT f.id AS fid, c.id AS cid ORDER BY fid, cid',
            {'ids': all_fact_ids},
        ):
            if r['cid'] and r['cid'] not in fact_evidence[r['fid']]:
                fact_evidence[r['fid']].append(r['cid'])

    landed_targets = {e['source']: e['target'] for e in fact_links if e['kind'] == 'LANDED_AS'}
    superseded_targets = {e['source']: e['target'] for e in fact_links if e['kind'] == 'SUPERSEDED_BY'}

    active_decisions = []
    open_proposals = []
    landed_proposals = []
    superseded_items = []
    conflicts = []
    observations = []
    commitment_cids = set()

    def _make_fact_item(fid, f):
        cids = fact_evidence.get(fid, [])
        p_start = f.get('period_start') or ''
        p_end = f.get('period_end') or ''
        period = p_start if p_start and p_start == p_end else (period_label(f) if p_start and p_end else p_start)
        raw_stmt = f.get('statement') or prose(f)
        if f.get('commitment') not in ('decided', 'proposed') and (f.get('page') or '').startswith('topic-'):
            raw_stmt = _display_label(raw_stmt)
        return {
            'id': fid,
            'statement': _excerpt(raw_stmt, 220),
            'commitment': f.get('commitment') or 'unknown',
            'status': f.get('status') or 'current',
            'active': bool(f.get('active', True)),
            'period': period,
            'period_start': p_start,
            'subject': f.get('subject'),
            'subject_label': f.get('subject_label') or '',
            'page': f.get('page') or '',
            'evidence_ids': cids[:5],
            'evidence_count': len(cids) or int(f.get('evidence_count') or 0),
        }

    # Pass 1: active/current facts first so we can deduplicate recompilation-superseded duplicates.
    active_norm_statements = set()
    for fid, f in all_facts_by_id.items():
        is_active = bool(f.get('active', True))
        is_sup = (not is_active) or f.get('status') == 'superseded' or fid in superseded_targets
        if is_sup:
            continue
        item = _make_fact_item(fid, f)
        norm = _norm_statement(item['statement'])
        if item['status'] == 'conflict':
            item['state'] = 'conflict'
            conflicts.append(item)
            active_norm_statements.add(norm)
            commitment_cids.update(item['evidence_ids'])
        elif item['commitment'] == 'decided':
            item['state'] = 'decided'
            active_decisions.append(item)
            active_norm_statements.add(norm)
            commitment_cids.update(item['evidence_ids'])
        elif item['commitment'] == 'proposed':
            if fid in landed_targets:
                item['state'] = 'landed'
                item['landed_as'] = landed_targets[fid]
                landed_proposals.append(item)
            else:
                item['state'] = 'open_proposal'
                open_proposals.append(item)
                active_norm_statements.add(norm)
            commitment_cids.update(item['evidence_ids'])
        else:
            item['state'] = item['status']
            observations.append(item)
            active_norm_statements.add(norm)

    # Pass 2: superseded commitment facts (excluding identical-text recompilation revisions).
    seen_sup_statements = set(active_norm_statements) | {_norm_statement(p['statement']) for p in landed_proposals}
    for fid, f in all_facts_by_id.items():
        if f.get('commitment') not in ('decided', 'proposed'):
            continue
        is_active = bool(f.get('active', True))
        is_sup = (not is_active) or f.get('status') == 'superseded' or fid in superseded_targets
        if not is_sup:
            continue
        item = _make_fact_item(fid, f)
        norm = _norm_statement(item['statement'])
        if not norm or norm in seen_sup_statements:
            continue
        seen_sup_statements.add(norm)
        item['state'] = 'superseded'
        if fid in superseded_targets:
            item['superseded_by'] = superseded_targets[fid]
        superseded_items.append(item)

    matched_intent_ids = {
        i['id']
        for cid in hit_by_cid
        if cid in conv_intents
        for i in conv_intents[cid]
    }
    broad_topic = len(all_topic_cids) > 25

    def _fact_relevance(item):
        ev_ids = set(item.get('evidence_ids') or [])
        hits_ev = bool(ev_ids & set(hit_by_cid))
        subj_matched = bool(item.get('subject') and item['subject'] in matched_intent_ids)
        ov_count, _ = _lexical_overlap(query_tokens, core_query_tokens, item.get('statement') or '')
        return (1 if hits_ev else 0, 1 if subj_matched else 0, min(ov_count, 3))

    def _filter_broad(items):
        if not broad_topic:
            return items
        focused = [it for it in items if any(_fact_relevance(it))]
        return focused

    active_decisions = _filter_broad(active_decisions)
    open_proposals = _filter_broad(open_proposals)
    landed_proposals = _filter_broad(landed_proposals)
    superseded_items = _filter_broad(superseded_items)

    active_decisions.sort(key=lambda x: (_fact_relevance(x), x['period_start'], x['id']), reverse=True)
    open_proposals.sort(key=lambda x: (_fact_relevance(x), x['period_start'], x['id']), reverse=True)
    landed_proposals.sort(key=lambda x: (_fact_relevance(x), x['period_start'], x['id']), reverse=True)
    superseded_items.sort(key=lambda x: (_fact_relevance(x), x['period_start'], x['id']), reverse=True)
    conflicts.sort(key=lambda x: (x['period_start'], x['id']), reverse=True)
    observations.sort(key=lambda x: (x['period_start'], x['id']), reverse=True)

    # Combined current_state and superseded lists for the Topic Brief.
    current_state = (active_decisions[:4] + open_proposals[:3] + conflicts[:2])[:6]
    if not current_state and observations:
        current_state = observations[:1]
    superseded_brief = (landed_proposals[:3] + superseded_items[:3])[:4]
    all_proposals = open_proposals + landed_proposals

    # Select up to max_conversations representative conversations for the subgraph.
    selected_cids = []
    seen_cids = set()

    def _add_cid(cid):
        if cid in all_topic_conv_map and cid not in seen_cids and len(selected_cids) < max_conversations:
            seen_cids.add(cid)
            selected_cids.append(cid)

    # 1) Directly matched conversations (in search rank order)
    for h in hits:
        _add_cid(h['id'])

    # 2) Verified retry endpoints first (highest signal of thinking evolution)
    retries_sorted = sorted(
        raw_history,
        key=lambda e: (
            e['relation'] != 'RETRIED_AS',
            not e['verified'],
            e['turns_delta'] if e['turns_delta'] is not None else 0,
            e['source'],
        ),
    )
    for edge in retries_sorted:
        if edge['source'] in seen_cids or edge['target'] in seen_cids or len(selected_cids) < max_conversations:
            _add_cid(edge['source'])
            _add_cid(edge['target'])

    # 3) Conversations evidencing decisions / proposals
    for cid in sorted(commitment_cids, key=lambda c: (all_topic_conv_map.get(c, {}).get('created_at') or '', c), reverse=True):
        _add_cid(cid)

    # 4) Most recent remaining conversations in located topic(s)
    recent_cids = sorted(
        all_topic_cids,
        key=lambda c: (all_topic_conv_map[c].get('created_at') or '', c),
        reverse=True,
    )
    for cid in recent_cids:
        _add_cid(cid)

    # Order selected conversations chronologically.
    selected_cids.sort(key=lambda c: (all_topic_conv_map[c].get('created_at') or '', c))
    selected_cid_set = set(selected_cids)

    conversations = []
    for cid in selected_cids:
        row = all_topic_conv_map[cid]
        hit = hit_by_cid.get(cid)
        conversations.append({
            'id': cid,
            'title': _display_label(row['title'] or cid),
            'created_at': row.get('created_at') or '',
            'date': (row.get('created_at') or '')[:10],
            'turns': row.get('turns') or 0,
            'corrections': row.get('corrections') or 0,
            'model': row.get('model') or 'unknown',
            'model_era': row.get('model_era') or '',
            'source': row.get('source') or 'unknown',
            'prompt': _excerpt(row.get('prompt') or row.get('title') or '', 200),
            'patterns': list(row.get('patterns') or []),
            'topic_ids': conv_to_located_topics.get(cid, []),
            'intents': conv_intents.get(cid, []),
            'matched': hit is not None,
            'matched_rank': hit_rank_by_cid.get(cid),
            'matched_turn_id': hit['turn_id'] if hit else None,
            'matched_excerpt': _excerpt(hit['excerpt'], 200) if hit else None,
            'match_channels': _match_channels(hit) if hit else None,
            'search_score': round(float(hit['score']), 5) if hit and hit.get('score') is not None else None,
        })

    # Evolution edges restricted to selected conversations.
    evolution = [e for e in raw_history if e['source'] in selected_cid_set and e['target'] in selected_cid_set]
    evolution.sort(key=lambda e: (e['relation'] != 'RETRIED_AS', not e['verified'], all_topic_conv_map[e['source']].get('created_at') or '', e['source']))

    # Intra-topic SIMILAR_TO links between selected conversations.
    sim_edges = []
    if len(selected_cids) > 1:
        seen_sim = set()
        for r in db.execute(
            'MATCH (a:Conversation)-[:CONTAINS]->(:Turn)-[s:SIMILAR_TO]->(:Turn)<-[:CONTAINS]-(b:Conversation) '
            'WHERE a.id IN $ids AND b.id IN $ids AND a.id <> b.id '
            'RETURN a.id AS source, b.id AS target, max(s.score) AS similarity',
            {'ids': selected_cids},
        ):
            pair = tuple(sorted((r['source'], r['target'])))
            if pair in seen_sim:
                continue
            seen_sim.add(pair)
            sim_edges.append({
                'source': pair[0],
                'target': pair[1],
                'relation': 'SIMILAR_TO',
                'similarity': round(float(r['similarity']), 3) if r['similarity'] is not None else None,
            })
        sim_edges.sort(key=lambda e: (-(e['similarity'] or 0.0), e['source'], e['target']))
        sim_edges = sim_edges[:8]

    # First-class corrections & constraints: filter out bare 2-char noise and diversify across chats.
    corr_scope_cids = all_topic_cids
    if broad_topic:
        focused_cids = set(selected_cid_set) | {
            cid for cid, items in conv_intents.items() if any(i['id'] in matched_intent_ids for i in items)
        }
        if focused_cids:
            corr_scope_cids = sorted(focused_cids)
    correction_rows = db.execute(
        'MATCH (c:Conversation)-[:CONTAINS]->(t:Turn) '
        'WHERE c.id IN $ids AND t.is_correction = true AND coalesce(t.role, "user") = "user" '
        'RETURN c.id AS cid, coalesce(c.title, c.prompt, c.id) AS title, c.created_at AS created_at, '
        't.id AS turn_id, t.position AS position, t.text AS text '
        'ORDER BY c.created_at DESC, t.position, t.id',
        {'ids': corr_scope_cids},
    )
    # Prefer substantive corrections from matched/selected conversations, most recent first.
    correction_rows.sort(
        key=lambda r: (
            r['cid'] not in selected_cid_set,
            r['cid'] not in hit_by_cid,
            -(1 if _is_substantive_correction(r['text']) else 0),
        )
    )
    substantive_rows = [r for r in correction_rows if _is_substantive_correction(r['text'])]
    # Diversify: up to 2 per conversation first, then backfill if fewer than 5.
    corrections = []
    seen_corr_text = set()
    per_conv_counts = Counter()
    for pass_cap in (2, 5):
        for r in substantive_rows:
            if len(corrections) >= 5:
                break
            if per_conv_counts[r['cid']] >= pass_cap:
                continue
            snippet = _excerpt(r['text'], 180)
            key = snippet.casefold()
            if not snippet or key in seen_corr_text:
                continue
            seen_corr_text.add(key)
            per_conv_counts[r['cid']] += 1
            corrections.append({
                'conversation_id': r['cid'],
                'conversation_title': _display_label(r['title']),
                'date': (r['created_at'] or '')[:10],
                'turn_id': r['turn_id'],
                'position': r['position'],
                'text': snippet,
            })

    # Patterns & Habits evidenced by this topic.
    pattern_counts = Counter()
    for cid in all_topic_cids:
        for pat in all_topic_conv_map[cid].get('patterns') or []:
            pattern_counts[pat] += 1
    patterns = [{'name': name, 'count': count} for name, count in pattern_counts.most_common(5)]

    habits = db.execute(
        'MATCH (h:Habit)-[:EVIDENCED_BY]->(c:Conversation) WHERE c.id IN $ids '
        'RETURN h.name AS name, h.value AS value, count(DISTINCT c) AS topic_support '
        'ORDER BY topic_support DESC, name LIMIT 4',
        {'ids': all_topic_cids},
    )

    # Neighbor / linked topics: cross-topic SIMILAR_TO + shared Project + Topic centroid similarity.
    linked_topics = []
    if not unclustered_mode:
        linked_map = {}
        for r in db.execute(
            'MATCH (c1:Conversation)-[:CONTAINS]->(:Turn)-[:SIMILAR_TO]-(:Turn)<-[:CONTAINS]-(c2:Conversation)'
            '-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(other:Topic) '
            'WHERE c1.id IN $cids AND NOT other.id IN $tids '
            'RETURN other.id AS id, other.label AS label, count(DISTINCT c2) AS n '
            'ORDER BY n DESC, other.id LIMIT 6',
            {'cids': all_topic_cids, 'tids': selected_topic_ids},
        ):
            linked_map[r['id']] = {
                'id': r['id'],
                'label': _display_label(r['label'] or r['id']),
                'relation': 'similar_prompts',
                'detail': _plural(r['n'], 'similar chat'),
                'weight': float(r['n']),
            }
        for r in db.execute(
            'MATCH (c1:Conversation)-[:IN_PROJECT]->(p:Project)<-[:IN_PROJECT]-(c2:Conversation)'
            '-[:ABOUT]->(:TaskIntent)-[:IN_TOPIC]->(other:Topic) '
            'WHERE c1.id IN $cids AND NOT other.id IN $tids '
            'RETURN other.id AS id, other.label AS label, count(DISTINCT p) AS n '
            'ORDER BY n DESC, other.id LIMIT 6',
            {'cids': all_topic_cids, 'tids': selected_topic_ids},
        ):
            if r['id'] not in linked_map:
                linked_map[r['id']] = {
                    'id': r['id'],
                    'label': _display_label(r['label'] or r['id']),
                    'relation': 'shared_project',
                    'detail': _plural(r['n'], 'shared project'),
                    'weight': float(r['n']) * 0.9,
                }
        topic_vecs = _topic_embeddings(db)
        for tid in selected_topic_ids:
            v1 = topic_vecs.get(tid)
            if v1 is None:
                continue
            for other_id, v2 in topic_vecs.items():
                if other_id in selected_topic_ids or other_id in linked_map or len(v1) != len(v2):
                    continue
                sim = float(np.dot(v1, v2))
                if sim >= 0.35:
                    linked_map[other_id] = {
                        'id': other_id,
                        'label': all_topics.get(other_id, {}).get('label', other_id),
                        'relation': 'centroid_similarity',
                        'detail': f'semantic similarity {sim:.2f}',
                        'weight': round(sim, 3),
                    }
        linked_topics = sorted(
            linked_map.values(),
            key=lambda x: (x['relation'] == 'centroid_similarity', -x['weight'], x['id']),
        )[:4]

    # Build located topics summary list.
    located_topics = []
    for tid in selected_topic_ids:
        convs_for_topic = list(topic_all_convs[tid].values())
        dates = sorted(c['created_at'][:10] for c in convs_for_topic if c.get('created_at'))
        tid_cids = set(topic_all_convs[tid])
        tid_retries = sum(1 for e in raw_history if e['relation'] == 'RETRIED_AS' and e['source'] in tid_cids and e['target'] in tid_cids)
        tid_revisits = sum(1 for e in raw_history if e['relation'] == 'REVISITED_AS' and e['source'] in tid_cids and e['target'] in tid_cids)
        t_intents = []
        for iid in topic_intents.get(tid, ()):
            if intent_conv_counts[iid] > 0:
                info = intents_by_id[iid]
                t_intents.append({
                    'id': iid,
                    'label': _display_label(info['label'] or iid),
                    'verified': bool(info['verified']),
                    'count': intent_conv_counts[iid],
                })
        t_intents.sort(key=lambda x: (-x['count'], x['label']))
        wiki_slug = f'topic-{tid}'
        located_topics.append({
            'id': tid,
            'label': 'Matching conversations (unclustered)' if unclustered_mode else all_topics[tid]['label'],
            'unclustered': unclustered_mode,
            'score': round(topic_scores.get(tid, 0.0), 5),
            'matched_hits': topic_hit_counts.get(tid, len(hits) if unclustered_mode else 0),
            'label_matched': tid in topic_label_matches,
            'conversation_count': len(convs_for_topic),
            'first_date': dates[0] if dates else '',
            'last_date': dates[-1] if dates else '',
            'retry_count': tid_retries,
            'revisit_count': tid_revisits,
            'wiki_page': wiki_slug if wiki_slug in existing_wiki_pages else None,
            'intents': t_intents[:4],
        })

    # Build explicit typed subgraph (nodes + edges) for Web UI visualization and JSON mode.
    nodes = []
    edges = []
    node_ids = set()

    def _add_node(nid, kind, label, **extra):
        if nid not in node_ids:
            node_ids.add(nid)
            nodes.append({'id': nid, 'kind': kind, 'label': label, **extra})

    for t in located_topics:
        _add_node(
            t['id'], 'Topic', t['label'],
            conversation_count=t['conversation_count'],
            unclustered=t['unclustered'],
            wiki_page=t['wiki_page'],
        )
        for intent in t['intents'][:3]:
            _add_node(intent['id'], 'TaskIntent', intent['label'], verified=intent['verified'], count=intent['count'])
            edges.append({'source': intent['id'], 'target': t['id'], 'relation': 'IN_TOPIC'})

    for c in conversations:
        _add_node(
            c['id'], 'Conversation', c['title'],
            date=c['date'],
            turns=c['turns'],
            corrections=c['corrections'],
            matched=c['matched'],
            matched_turn_id=c['matched_turn_id'],
        )
        linked_intent = False
        for intent in c['intents']:
            if intent['id'] in node_ids:
                edges.append({'source': c['id'], 'target': intent['id'], 'relation': 'ABOUT'})
                linked_intent = True
        if not linked_intent:
            for tid in c['topic_ids']:
                if tid in node_ids:
                    edges.append({'source': c['id'], 'target': tid, 'relation': 'ABOUT'})

    for e in evolution:
        edges.append({
            'source': e['source'],
            'target': e['target'],
            'relation': e['relation'],
            'verified': e['verified'],
            'gap_minutes': e['gap_minutes'],
            'turns_delta': e['turns_delta'],
            'corrections_delta': e['corrections_delta'],
        })

    history_pairs = {(e['source'], e['target']) for e in evolution} | {(e['target'], e['source']) for e in evolution}
    for s in sim_edges:
        if (s['source'], s['target']) not in history_pairs:
            edges.append({
                'source': s['source'],
                'target': s['target'],
                'relation': 'SIMILAR_TO',
                'similarity': s['similarity'],
            })

    key_facts = (current_state[:3] + superseded_brief[:2])[:4]
    key_facts = sorted(key_facts, key=lambda f: (f.get('period_start') or '', f.get('state') == 'decided', f['id']))
    for f in key_facts:
        _add_node(
            f['id'], 'Fact', _display_label(f['statement']),
            state=f['state'],
            commitment=f['commitment'],
            period=f['period'],
        )
        attached = False
        for cid in f['evidence_ids']:
            if cid in node_ids:
                edges.append({'source': f['id'], 'target': cid, 'relation': 'EVIDENCED_BY'})
                attached = True
        if not attached and f.get('subject') in node_ids:
            edges.append({'source': f['id'], 'target': f['subject'], 'relation': 'ABOUT'})
        elif not attached and located_topics:
            edges.append({'source': f['id'], 'target': located_topics[0]['id'], 'relation': 'ABOUT'})

    for fl in fact_links:
        if fl['source'] in node_ids and fl['target'] in node_ids:
            edges.append({'source': fl['source'], 'target': fl['target'], 'relation': fl['kind']})

    primary_topic_id = located_topics[0]['id']
    for lt in linked_topics:
        _add_node(lt['id'], 'LinkedTopic', lt['label'], detail=lt['detail'], link_relation=lt['relation'])
        edges.append({'source': primary_topic_id, 'target': lt['id'], 'relation': 'LINKED_TOPIC', 'detail': lt['detail']})

    # Build the canonical Topic Brief (shared by MCP Markdown and Web UI).
    evolution_arc = _build_evolution_arc(conversations, evolution, active_decisions, all_proposals)

    # Deduplicate repeated excerpts across conversation handles so handles stay crisp.
    seen_handle_excerpts = set()
    conv_handles = []
    for c in conversations:
        raw_ex = c.get('matched_excerpt') or c.get('prompt') or ''
        ex_short = _excerpt(raw_ex, 120)
        ex_norm = _norm_statement(ex_short)
        include_ex = bool(ex_short) and ex_norm not in seen_handle_excerpts and ex_norm != _norm_statement(c['title'])
        if include_ex:
            seen_handle_excerpts.add(ex_norm)
        conv_handles.append({
            'id': c['id'],
            'date': c['date'] or 'undated',
            'title': c['title'],
            'turns': c['turns'],
            'corrections': c['corrections'],
            'matched': c['matched'],
            'matched_turn_id': c['matched_turn_id'],
            'match_channels': c['match_channels'],
            'excerpt': ex_short if include_ex else '',
        })

    intent_handles = []
    seen_ih = set()
    for t in located_topics:
        for i in t['intents'][:3]:
            if i['id'] not in seen_ih:
                seen_ih.add(i['id'])
                intent_handles.append({'id': i['id'], 'label': i['label']})

    brief = {
        'matched': True,
        'match_status': match_status,
        'confidence': confidence,
        'topics': located_topics,
        'current_state': current_state,
        'superseded': superseded_brief,
        'corrections': corrections,
        'evolution_arc': evolution_arc,
        'handles': {
            'topics': [{'id': t['id'], 'label': t['label']} for t in located_topics],
            'intents': intent_handles,
            'neighbor_topics': linked_topics,
            'conversations': conv_handles,
            'patterns': patterns,
            'habits': [{'name': h['name'], 'formatted': _format_habit(h)} for h in habits],
            'cypher_hint': _cypher_drilldown_hint(located_topics, conversations),
        },
        'starter_prompt': _starter_prompt_for(located_topics, cleaned),
    }

    markdown, approx_tokens, trimmed = _fit_brief_to_budget(brief, max_tokens=max_tokens)
    brief['approx_tokens'] = approx_tokens
    brief['token_budget'] = max_tokens
    brief['trimmed'] = trimmed

    return {
        'query': cleaned,
        'matched': True,
        'match_status': match_status,
        'confidence': confidence,
        'approx_tokens': approx_tokens,
        'token_budget': max_tokens,
        'trimmed': trimmed,
        'brief': brief,
        'topics': located_topics,
        'conversations': conversations,
        'evolution': evolution,
        'decisions': active_decisions[:5],
        'proposals': all_proposals[:5],
        'superseded': superseded_brief,
        'observations': observations[:4],
        'fact_links': fact_links,
        'corrections': corrections,
        'patterns': patterns,
        'habits': habits,
        'linked_topics': linked_topics,
        'subgraph': {'nodes': nodes, 'edges': edges},
        'rows': hits[:10],
        'markdown': markdown,
    }


def _empty_result(cleaned, max_tokens=DEFAULT_TOKEN_BUDGET, best_score=0.0):
    note = (
        'No relevant history found — nothing in this local graph cleared the confidence threshold '
        f'(requires keyword overlap or semantic similarity ≥ {MIN_VECTOR_ONLY_SCORE:.2f}). '
        'Treat this as a fresh conversation without injecting unrelated history.'
    )
    md = (
        f'# Topic Brief — No relevant history found\n\n'
        f'- **Status**: no relevant history found\n'
        f'- **Query**: "{_excerpt(cleaned, 120)}"\n\n'
        f'{note}\n\n'
        f'_If you explicitly want to explore the graph directly, use `get_schema` or `read_cypher`._'
    )
    approx_tokens = _estimate_tokens(md)
    brief = {
        'matched': False,
        'match_status': 'none',
        'confidence': round(float(best_score or 0.0), 3),
        'message': note,
        'topics': [],
        'current_state': [],
        'superseded': [],
        'corrections': [],
        'evolution_arc': [],
        'handles': {
            'topics': [],
            'intents': [],
            'neighbor_topics': [],
            'conversations': [],
            'patterns': [],
            'habits': [],
            'cypher_hint': '',
        },
        'starter_prompt': '',
        'approx_tokens': approx_tokens,
        'token_budget': max_tokens,
        'trimmed': False,
    }
    return {
        'query': cleaned,
        'matched': False,
        'match_status': 'none',
        'confidence': round(float(best_score or 0.0), 3),
        'approx_tokens': approx_tokens,
        'token_budget': max_tokens,
        'trimmed': False,
        'brief': brief,
        'topics': [],
        'conversations': [],
        'evolution': [],
        'decisions': [],
        'proposals': [],
        'superseded': [],
        'observations': [],
        'fact_links': [],
        'corrections': [],
        'patterns': [],
        'habits': [],
        'linked_topics': [],
        'subgraph': {'nodes': [], 'edges': []},
        'rows': [],
        'markdown': md,
    }


def _render_brief_markdown(brief):
    """Render a Topic Brief dict into concise, structured, LLM-ready Markdown."""
    if not brief.get('matched'):
        return brief.get('message', 'No relevant history found.')

    topics = brief['topics']
    status_label = 'Strong match' if brief.get('match_status') == 'strong' else 'Moderate match'
    header_topics = ', '.join(f"{t['label']} (`{t['id']}`)" for t in topics)
    lines = [
        f"# Topic Brief: {header_topics}",
        f"- **Match**: {status_label} (confidence {brief.get('confidence', 0.0):.2f})",
    ]
    for t in topics:
        span = (
            f"{t['first_date']} to {t['last_date']}"
            if t['first_date'] and t['last_date'] and t['first_date'] != t['last_date']
            else (t['first_date'] or 'undated')
        )
        parts = [f"{_plural(t['conversation_count'], 'chat')} ({span})"]
        if t.get('retry_count'):
            parts.append(_plural(t['retry_count'], 'retry', 'retries'))
        if t.get('revisit_count'):
            parts.append(_plural(t['revisit_count'], 'revisit'))
        if t.get('intents'):
            intent_str = ', '.join(f"{i['label']} (`{i['id']}`)" for i in t['intents'][:3])
            parts.append(f"intents: {intent_str}")
        prefix = f"- **{t['label']}**: " if len(topics) > 1 else '- **Scope**: '
        lines.append(prefix + ' · '.join(parts))

    # 2. Current state & latest decisions (clearly separated from superseded ones)
    current_state = brief.get('current_state') or []
    superseded = brief.get('superseded') or []
    if current_state or superseded:
        lines.append('\n## Current state & decisions')
        if current_state:
            for item in current_state:
                state = item.get('state') or 'current'
                tag = 'decided' if state == 'decided' else ('open proposal' if state == 'open_proposal' else ('conflict' if state == 'conflict' else 'observed'))
                period = f" · {item['period']}" if item.get('period') else ''
                ev = ', '.join(f"`{cid}`" for cid in (item.get('evidence_ids') or [])[:2])
                cite = f" (fact `{item['id']}`" + (f", src {ev})" if ev else ')')
                lines.append(f"- [{tag}{period}] {item['statement']}{cite}")
        else:
            lines.append('- No active recorded decisions yet; see earlier superseded items below.')
        if superseded:
            lines.append('\n### Superseded / landed earlier (historical, do not treat as active)')
            for item in superseded:
                state = item.get('state') or 'superseded'
                period = f" · {item['period']}" if item.get('period') else ''
                if state == 'landed':
                    target = f" → landed as `{item['landed_as']}`" if item.get('landed_as') else ''
                    tag = 'proposed → landed'
                else:
                    target = f" → superseded by `{item['superseded_by']}`" if item.get('superseded_by') else ''
                    tag = 'superseded'
                ev = ', '.join(f"`{cid}`" for cid in (item.get('evidence_ids') or [])[:1])
                cite = f" (fact `{item['id']}`" + (f", src {ev})" if ev else ')')
                lines.append(f"- [{tag}{period}] {item['statement']}{target}{cite}")

    # 3. Corrections & constraints (first-class, so the agent avoids repeating rejected paths)
    corrections = brief.get('corrections') or []
    if corrections:
        lines.append('\n## Corrections & constraints (avoid repeating)')
        for corr in corrections:
            lines.append(
                f"- ({corr['date']}, `{corr['conversation_id']}` / `{corr['turn_id']}`): \"{corr['text']}\""
            )

    # 4. Evolution arc (2-4 concise chronological bullets)
    arc = brief.get('evolution_arc') or []
    if arc:
        lines.append('\n## Evolution arc')
        for b in arc:
            detail = f" [{b['detail']}]" if b.get('detail') else ''
            lines.append(f"- **{b['date']}** — {b['summary']}{detail}")

    # 5. Drill-down handles (neighbor topics, conversation/prompt IDs, Cypher handle)
    handles = brief.get('handles') or {}
    neighbors = handles.get('neighbor_topics') or []
    convs = handles.get('conversations') or []
    patterns = handles.get('patterns') or []
    habits = handles.get('habits') or []
    cypher_hint = handles.get('cypher_hint') or ''

    lines.append('\n## Drill-down handles')
    if neighbors:
        lt_str = '; '.join(f"{lt['label']} (`{lt['id']}`, {lt['detail']})" for lt in neighbors)
        lines.append(f"- **Neighbor topics**: {lt_str}")
    if convs:
        lines.append('- **Conversations & prompt IDs**:')
        for c in convs:
            match_tag = f" [match: {c['match_channels']}]" if c.get('matched') else ''
            turn_tag = f", turn `{c['matched_turn_id']}`" if c.get('matched_turn_id') else ''
            ex_tag = f" — “{c['excerpt']}”" if c.get('excerpt') else ''
            lines.append(
                f"  - `{c['id']}` ({c['date']}, {_plural(c['turns'], 'turn')}, {_plural(c['corrections'], 'correction')}{turn_tag}){match_tag}: {c['title']}{ex_tag}"
            )
    if patterns:
        pat_str = ', '.join(f"{p['name']} ({p['count']})" for p in patterns)
        lines.append(f"- **Observed patterns**: {pat_str}")
    if habits:
        hab_str = ', '.join(h['formatted'] for h in habits)
        lines.append(f"- **Evidenced habits**: {hab_str}")
    if cypher_hint:
        lines.append(f"- **Relate Cypher drill-down**: `{cypher_hint}`")

    lines.append(
        '\n_Grounded in local chat history (observed patterns, not causal claims). '
        'Use `get_conversation` with any conversation ID or `read_cypher` (or Relate Cypher MCP) to inspect full turns._'
    )
    return '\n'.join(lines)


def _fit_brief_to_budget(brief, max_tokens=DEFAULT_TOKEN_BUDGET):
    """Trim lower-priority details in place so rendered Markdown stays within max_tokens."""
    md = _render_brief_markdown(brief)
    tokens = _estimate_tokens(md)
    if tokens <= max_tokens:
        return md, tokens, False

    trimmed = True
    handles = brief['handles']

    def _check():
        nonlocal md, tokens
        md = _render_brief_markdown(brief)
        tokens = _estimate_tokens(md)
        return tokens <= max_tokens

    # Step 1: drop habits, then patterns.
    if handles.get('habits'):
        handles['habits'] = []
        if _check():
            return md, tokens, trimmed
    if handles.get('patterns'):
        handles['patterns'] = []
        if _check():
            return md, tokens, trimmed

    # Step 2: drop excerpts from conversation handles (keep IDs + titles).
    if any(c.get('excerpt') for c in handles.get('conversations') or []):
        for c in handles['conversations']:
            c['excerpt'] = ''
        if _check():
            return md, tokens, trimmed

    # Step 3: trim conversation handles list.
    for cap in (4, 3):
        if len(handles.get('conversations') or []) > cap:
            handles['conversations'] = handles['conversations'][:cap]
            if _check():
                return md, tokens, trimmed

    # Step 4: trim neighbor topics & superseded items.
    if len(handles.get('neighbor_topics') or []) > 2:
        handles['neighbor_topics'] = handles['neighbor_topics'][:2]
        if _check():
            return md, tokens, trimmed
    if len(brief.get('superseded') or []) > 1:
        brief['superseded'] = brief['superseded'][:1]
        if _check():
            return md, tokens, trimmed

    # Step 5: tighten evolution arc and corrections.
    if len(brief.get('evolution_arc') or []) > 2:
        brief['evolution_arc'] = brief['evolution_arc'][:2]
        if _check():
            return md, tokens, trimmed
    if len(brief.get('corrections') or []) > 3:
        brief['corrections'] = brief['corrections'][:3]
        if _check():
            return md, tokens, trimmed

    # Step 6: shorten quoted strings cleanly.
    for corr in brief.get('corrections') or []:
        corr['text'] = _excerpt(corr['text'], 100)
    for item in brief.get('current_state') or []:
        item['statement'] = _excerpt(item['statement'], 120)
    if _check():
        return md, tokens, trimmed

    # Final line-boundary guard.
    out_lines = []
    running = 0
    footer = '_… trimmed to stay within token budget. Use `get_conversation` or `read_cypher` for full details._'
    budget_for_body = max(100, max_tokens - _estimate_tokens(footer) - 8)
    for line in md.splitlines():
        cost = _estimate_tokens(line + '\n')
        if running + cost > budget_for_body and out_lines:
            break
        out_lines.append(line)
        running += cost
    out_lines.append('')
    out_lines.append(footer)
    md = '\n'.join(out_lines)
    return md, _estimate_tokens(md), trimmed


def format_recall_markdown(result):
    """Format a topic recall result as a concise, token-bounded Topic Brief in Markdown."""
    if not result.get('matched'):
        return result.get('markdown', 'No relevant history found.')
    if result.get('brief'):
        return _render_brief_markdown(result['brief'])
    return result.get('markdown', '')


def inspect_conversation(db, conversation_id, max_turns=30):
    """Read-only drilldown into a single conversation's user turns, intents, and facts."""
    if not isinstance(conversation_id, str) or not conversation_id.strip():
        raise ValueError('conversation_id is required')
    cid = conversation_id.strip()
    rows = db.execute(
        'MATCH (c {id: $id}) WHERE c:Conversation OR c:Session '
        'RETURN c.id AS id, coalesce(c.title, c.prompt, c.id) AS title, '
        'c.created_at AS created_at, c.turns AS turns, c.corrections AS corrections, '
        'c.model AS model, c.model_era AS model_era, c.patterns AS patterns, '
        'coalesce(c.source, c.platform, "unknown") AS source',
        {'id': cid},
    )
    if not rows:
        return None
    conv = dict(rows[0])
    turns = db.execute(
        'MATCH (c {id: $id})-[:CONTAINS]->(t:Turn) '
        'WHERE coalesce(t.role, "user") = "user" '
        'RETURN t.id AS id, t.position AS position, t.text AS text, '
        'coalesce(t.is_correction, false) AS is_correction '
        'ORDER BY position, id LIMIT $limit',
        {'id': cid, 'limit': max(1, min(int(max_turns), 100))},
    )
    intents = db.execute(
        'MATCH (c {id: $id})-[:ABOUT]->(i:TaskIntent) '
        'OPTIONAL MATCH (i)-[:IN_TOPIC]->(t:Topic) '
        'RETURN DISTINCT i.id AS id, i.label AS label, t.id AS topic_id, t.label AS topic_label',
        {'id': cid},
    )
    links = db.execute(
        'MATCH (c {id: $id})-[r:RETRIED_AS|REVISITED_AS]-(other:Conversation) '
        'RETURN other.id AS other_id, other.created_at AS other_date, type(r) AS relation, '
        'startNode(r).id = $id AS outgoing, coalesce(r.intent_verified, false) AS verified, '
        'r.gap_minutes AS gap_minutes, r.turns_delta AS turns_delta, r.corrections_delta AS corrections_delta',
        {'id': cid},
    )
    return {
        'conversation': conv,
        'turns': turns,
        'intents': intents,
        'links': links,
    }


def format_conversation_markdown(detail):
    """Format a conversation drilldown for LLM consumption."""
    c = detail['conversation']
    lines = [
        f"# Conversation: {_display_label(c['title'])} (`{c['id']}`)",
        f"- Date: {(c.get('created_at') or 'unknown')[:16]} · Turns: {c.get('turns') or len(detail['turns'])} · Corrections: {c.get('corrections') or 0} · Source: {c.get('source')}",
    ]
    if detail['intents']:
        intent_str = ', '.join(
            f"{_display_label(i['label'])} (`{i['id']}`)" + (f" in {_display_label(i['topic_label'])} (`{i['topic_id']}`)" if i.get('topic_id') else '')
            for i in detail['intents']
        )
        lines.append(f"- Intents: {intent_str}")
    if detail['links']:
        lines.append('\n## History links')
        for l in detail['links']:
            arrow = f"--[{l['relation']}]-->" if l['outgoing'] else f"<--[{l['relation']}]--"
            lines.append(f"- `{c['id']}` {arrow} `{l['other_id']}` ({(l.get('other_date') or '')[:10]}, {'verified' if l['verified'] else 'heuristic'})")
    lines.append('\n## User turns')
    for idx, t in enumerate(detail['turns'], 1):
        flag = ' [correction]' if t.get('is_correction') else ''
        lines.append(f"{idx}. (`{t['id']}`{flag}) {t['text']}")
    return '\n'.join(lines)
