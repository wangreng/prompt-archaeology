"""Read-only topic recall: locate matching topic(s) and extract a compact subgraph."""
from collections import Counter, defaultdict
import json
import re
import numpy as np

from .local_agents import redact
from .ontology_view import centroid
from .search import search
from .wiki_view import period_label, prose

MIN_VECTOR_SCORE = 0.64
SECONDARY_TOPIC_RATIO = 0.40
MAX_PROMPT_CHARS = 2000

_ACRONYMS = {'api': 'API', 'sql': 'SQL', 'csv': 'CSV', 'json': 'JSON', 'http': 'HTTP', 'mcp': 'MCP', 'ui': 'UI', 'ia': 'IA'}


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

_STOPWORDS = frozenset({
    'a', 'also', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'can', 'could',
    'do', 'for', 'from', 'get', 'has', 'have', 'help', 'how', 'i', 'in', 'is',
    'it', 'just', 'like', 'make', 'me', 'my', 'need', 'not', 'of', 'on', 'or',
    'our', 'please', 'should', 'some', 'still', 'that', 'the', 'this', 'to',
    'try', 'us', 'use', 'using', 'want', 'we', 'what', 'when', 'where',
    'which', 'why', 'with', 'would', 'you',
})


def _excerpt(text, limit=180):
    cleaned = ' '.join((text or '').split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit - 1].rstrip() + '…'


def _tokens(text):
    return [
        tok.casefold()
        for tok in re.findall(r'\w+', text or '')
        if len(tok) >= 2 and tok.casefold() not in _STOPWORDS
    ]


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
    return f'{sign}{value:g} {unit}' if unit else f'{sign}{value:g}'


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


def _is_relevant_hit(hit, query_tokens):
    vscore = hit.get('vector_score')
    if vscore is not None and float(vscore) >= MIN_VECTOR_SCORE:
        return True
    if hit.get('fulltext_rank') is not None:
        if not query_tokens:
            return True
        haystack = ((hit.get('excerpt') or '') + ' ' + (hit.get('title') or '')).casefold()
        hay_tokens = set(re.findall(r'\w+', haystack))
        if any(tok in hay_tokens or (len(tok) >= 3 and tok in haystack) for tok in query_tokens):
            return True
    return False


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


def recall_topic(db, prompt, max_topics=2, max_conversations=6, embedder=None):
    """Locate matching topic(s) for a prompt and return a structured compact subgraph."""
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

    query_slice = cleaned[:500]
    try:
        raw_hits = search(db, query_slice, limit=max(12, max_conversations * 2), embedder=embedder)
    except Exception:
        raw_hits = []

    query_tokens = set(_tokens(cleaned))
    hits = [h for h in raw_hits if _is_relevant_hit(h, query_tokens)]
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
    intent_to_topics = defaultdict(set)
    topic_intents = defaultdict(list)
    for r in intent_rows:
        if r['topic_id'] and r['topic_id'] in all_topics:
            intent_to_topics[r['id']].add(r['topic_id'])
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

    # Score candidate topics from search hits + direct label overlap.
    topic_scores = defaultdict(float)
    topic_hit_counts = Counter()
    topic_label_matches = set()

    for h in hits:
        cid = h['id']
        weight = float(h.get('score') or 0.0)
        if h.get('fulltext_rank') is not None:
            weight *= 1.15
        for tid in conv_topics.get(cid, ()):
            topic_scores[tid] += weight
            topic_hit_counts[tid] += 1

    if query_tokens:
        for tid, info in all_topics.items():
            label_tokens = set(_tokens(info['label']))
            overlap = query_tokens & label_tokens
            if overlap:
                ratio = len(overlap) / max(1, len(label_tokens))
                if ratio >= 0.5 or len(overlap) >= 2:
                    topic_scores[tid] += 0.025 * ratio
                    topic_label_matches.add(tid)
        for iid, info in intents_by_id.items():
            tid = info.get('topic_id')
            if not tid or tid not in all_topics:
                continue
            label_tokens = set(_tokens(info.get('label') or ''))
            overlap = query_tokens & label_tokens
            if overlap and (len(overlap) >= 2 or (len(label_tokens) <= 2 and len(overlap) == len(label_tokens))):
                topic_scores[tid] += 0.02 * (len(overlap) / max(1, len(label_tokens)))
                topic_label_matches.add(tid)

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
            return _empty_result(cleaned)
        unclustered_mode = True
        selected_topic_ids = ['topic-unassigned']

    # Gather all conversations in the located topic(s).
    topic_all_convs = defaultdict(dict)  # tid -> {cid: row}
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
        # Legacy direct ABOUT Topic fallback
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
        return _empty_result(cleaned)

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

    # Commitment & topic Wiki facts linked to the located topic(s).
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

    facts_by_id = {}
    for row in raw_facts:
        f = dict(row['fact'])
        # Keep active facts (and superseded only if connected below).
        if f.get('active', True):
            facts_by_id[f['id']] = f

    fact_ids = sorted(facts_by_id)
    fact_links = []
    if fact_ids:
        fact_links = db.execute(
            'MATCH (a:Fact)-[r:LANDED_AS|SUPERSEDED_BY|CONTRADICTS]->(b:Fact) '
            'WHERE a.id IN $ids AND b.id IN $ids '
            'RETURN a.id AS source, b.id AS target, type(r) AS kind, r.at AS at, r.reason AS reason '
            'ORDER BY kind, source, target',
            {'ids': fact_ids},
        )
    fact_evidence = defaultdict(list)
    if fact_ids:
        for r in db.execute(
            'MATCH (f:Fact)-[:EVIDENCE_VERSION]->(e:WikiEvidence) WHERE f.id IN $ids '
            'RETURN DISTINCT f.id AS fid, e.cid AS cid ORDER BY fid, cid',
            {'ids': fact_ids},
        ):
            if r['cid']:
                fact_evidence[r['fid']].append(r['cid'])
        for r in db.execute(
            'MATCH (f:Fact)-[:EVIDENCED_BY]->(c) WHERE f.id IN $ids AND (c:Conversation OR c:Session) '
            'RETURN DISTINCT f.id AS fid, c.id AS cid ORDER BY fid, cid',
            {'ids': fact_ids},
        ):
            if r['cid'] and r['cid'] not in fact_evidence[r['fid']]:
                fact_evidence[r['fid']].append(r['cid'])

    landed_sources = {e['source'] for e in fact_links if e['kind'] == 'LANDED_AS'}
    landed_targets = {e['source']: e['target'] for e in fact_links if e['kind'] == 'LANDED_AS'}

    decisions = []
    proposals = []
    observations = []
    commitment_cids = set()
    for fid, f in facts_by_id.items():
        cids = fact_evidence.get(fid, [])
        p_start = f.get('period_start') or ''
        p_end = f.get('period_end') or ''
        period = p_start if p_start and p_start == p_end else (period_label(f) if p_start and p_end else p_start)
        item = {
            'id': fid,
            'statement': _excerpt(f.get('statement') or prose(f), 220),
            'commitment': f.get('commitment', 'unknown'),
            'status': f.get('status', 'current'),
            'period': period,
            'period_start': p_start,
            'subject': f.get('subject'),
            'subject_label': f.get('subject_label') or '',
            'page': f.get('page') or '',
            'evidence_ids': cids[:5],
            'evidence_count': len(cids) or int(f.get('evidence_count') or 0),
        }
        if item['commitment'] == 'decided':
            item['state'] = 'decided'
            decisions.append(item)
            commitment_cids.update(cids)
        elif item['commitment'] == 'proposed':
            if fid in landed_sources:
                item['state'] = 'landed'
                item['landed_as'] = landed_targets[fid]
            else:
                item['state'] = 'open_proposal'
            proposals.append(item)
            commitment_cids.update(cids)
        else:
            item['state'] = item['status']
            observations.append(item)

    decisions.sort(key=lambda x: (x['period_start'], x['id']), reverse=True)
    proposals.sort(key=lambda x: (x['state'] != 'open_proposal', x['period_start'], x['id']), reverse=True)
    observations.sort(key=lambda x: (x['period_start'], x['id']), reverse=True)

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

    # Order selected conversations chronologically for clear evolution display.
    selected_cids.sort(key=lambda c: (all_topic_conv_map[c].get('created_at') or '', c))
    selected_cid_set = set(selected_cids)

    conversations = []
    for cid in selected_cids:
        row = all_topic_conv_map[cid]
        hit = hit_by_cid.get(cid)
        conversations.append({
            'id': cid,
            'title': row['title'] or cid,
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

    # Evolution edges restricted to selected conversations (plus summary counts over whole topic).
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

    # Corrections / friction turns in the located topic(s).
    correction_rows = db.execute(
        'MATCH (c:Conversation)-[:CONTAINS]->(t:Turn) '
        'WHERE c.id IN $ids AND t.is_correction = true AND coalesce(t.role, "user") = "user" '
        'RETURN c.id AS cid, coalesce(c.title, c.prompt, c.id) AS title, c.created_at AS created_at, '
        't.id AS turn_id, t.position AS position, t.text AS text '
        'ORDER BY c.created_at DESC, t.position, t.id',
        {'ids': all_topic_cids},
    )
    corrections = []
    seen_corr_text = set()
    # Prefer corrections from selected conversations first.
    correction_rows.sort(key=lambda r: (r['cid'] not in selected_cid_set, r['created_at'] or '', r['turn_id']), reverse=False)
    correction_rows.sort(key=lambda r: (r['cid'] not in selected_cid_set, -(1 if r['cid'] in hit_by_cid else 0)))
    for r in correction_rows:
        snippet = _excerpt(r['text'], 180)
        key = snippet.casefold()
        if not snippet or key in seen_corr_text:
            continue
        seen_corr_text.add(key)
        corrections.append({
            'conversation_id': r['cid'],
            'conversation_title': r['title'],
            'date': (r['created_at'] or '')[:10],
            'turn_id': r['turn_id'],
            'position': r['position'],
            'text': snippet,
        })
        if len(corrections) >= 6:
            break

    # Patterns & Habits evidenced by this topic.
    pattern_counts = Counter()
    for cid in all_topic_cids:
        for pat in all_topic_conv_map[cid].get('patterns') or []:
            pattern_counts[pat] += 1
    patterns = [{'name': name, 'count': count} for name, count in pattern_counts.most_common(6)]

    habits = db.execute(
        'MATCH (h:Habit)-[:EVIDENCED_BY]->(c:Conversation) WHERE c.id IN $ids '
        'RETURN h.name AS name, h.value AS value, count(DISTINCT c) AS topic_support '
        'ORDER BY topic_support DESC, name LIMIT 5',
        {'ids': all_topic_cids},
    )

    # Linked topics: cross-topic SIMILAR_TO + shared Project + Topic centroid similarity.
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
                'detail': f"{r['n']} similar {'chat' if r['n'] == 1 else 'chats'}",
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
                    'detail': f"{r['n']} shared {'project' if r['n'] == 1 else 'projects'}",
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
                    'label': info['label'] or iid,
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
            'intents': t_intents[:5],
        })

    # Build explicit typed subgraph (nodes + edges) for both UI rendering and LLM injection.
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

    key_facts = (decisions[:3] + proposals[:3])[:5]
    if not key_facts and observations:
        key_facts = observations[:1]
    # Order commitment facts chronologically (proposed -> decided) so LANDED_AS flows left-to-right.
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

    result = {
        'query': cleaned,
        'matched': True,
        'topics': located_topics,
        'conversations': conversations,
        'evolution': evolution,
        'decisions': decisions[:5],
        'proposals': proposals[:5],
        'observations': observations[:4],
        'fact_links': fact_links,
        'corrections': corrections,
        'patterns': patterns,
        'habits': habits,
        'linked_topics': linked_topics,
        'subgraph': {'nodes': nodes, 'edges': edges},
        'rows': hits[:10],
    }
    result['markdown'] = format_recall_markdown(result)
    return result


def _empty_result(cleaned):
    md = (
        f'# Topic Recall: No matching topic found\n\n'
        f'Query: "{_excerpt(cleaned, 120)}"\n\n'
        f'No past conversations or topics in this graph matched closely enough '
        f'(requires keyword overlap or semantic similarity ≥ {MIN_VECTOR_SCORE}). '
        f'Treat this as a fresh topic, or query the graph directly with `read_cypher` if you want broader exploration.'
    )
    return {
        'query': cleaned,
        'matched': False,
        'topics': [],
        'conversations': [],
        'evolution': [],
        'decisions': [],
        'proposals': [],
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


def format_recall_markdown(result):
    """Format a topic recall result as concise, LLM-injectable Markdown with IDs."""
    if not result.get('matched'):
        return result.get('markdown', 'No matching topic found in this graph.')

    topics = result['topics']
    primary = topics[0]
    lines = []
    if len(topics) == 1:
        lines.append(f"# Recalled Topic: {primary['label']} (`{primary['id']}`)")
    else:
        header_topics = ', '.join(f"{t['label']} (`{t['id']}`)" for t in topics)
        lines.append(f"# Recalled Topics: {header_topics}")

    for t in topics:
        span = f"{t['first_date']} to {t['last_date']}" if t['first_date'] and t['last_date'] and t['first_date'] != t['last_date'] else (t['first_date'] or 'undated')
        parts = [f"{t['conversation_count']} chats ({span})"]
        if t['retry_count']:
            parts.append(f"{t['retry_count']} {'retry' if t['retry_count'] == 1 else 'retries'}")
        if t['revisit_count']:
            parts.append(f"{t['revisit_count']} {'revisit' if t['revisit_count'] == 1 else 'revisits'}")
        if t['intents']:
            intent_str = ', '.join(f"{i['label']} (`{i['id']}`)" for i in t['intents'][:3])
            parts.append(f"intents: {intent_str}")
        prefix = f"- **{t['label']}**: " if len(topics) > 1 else '- '
        lines.append(prefix + ' · '.join(parts))

    # Decisions & open proposals
    decisions = result.get('decisions') or []
    proposals = result.get('proposals') or []
    if decisions or proposals:
        lines.append('\n## Decisions & open proposals')
        for d in decisions[:4]:
            ev = ', '.join(f'`{cid}`' for cid in d['evidence_ids'][:2])
            lines.append(f"- [decided · {d['period']}] {d['statement']} (fact `{d['id']}`" + (f", src {ev})" if ev else ')'))
        for p in proposals[:4]:
            tag = 'landed' if p['state'] == 'landed' else 'open proposal'
            ev = ', '.join(f'`{cid}`' for cid in p['evidence_ids'][:2])
            extra = f" → landed as `{p['landed_as']}`" if p.get('landed_as') else ''
            lines.append(f"- [{tag} · {p['period']}] {p['statement']}{extra} (fact `{p['id']}`" + (f", src {ev})" if ev else ')'))

    # Evolution (RETRIED_AS / REVISITED_AS)
    evolution = result.get('evolution') or []
    conv_lookup = {c['id']: c for c in result.get('conversations') or []}
    if evolution:
        lines.append('\n## How thinking evolved')
        for e in evolution[:6]:
            a = conv_lookup.get(e['source'], {})
            b = conv_lookup.get(e['target'], {})
            d_parts = []
            gap = _format_gap(e.get('gap_minutes'))
            if gap:
                d_parts.append(f'gap {gap}')
            td = _format_delta(e.get('turns_delta'), 'turns')
            if td:
                d_parts.append(td)
            cd = _format_delta(e.get('corrections_delta'), 'corrections')
            if cd:
                d_parts.append(cd)
            if e.get('inferred_era_from') and e.get('inferred_era_to') and e['inferred_era_from'] != e['inferred_era_to']:
                d_parts.append(f"{e['inferred_era_from']} → {e['inferred_era_to']} (inferred era)")
            qual = 'verified' if e.get('verified') else 'heuristic'
            details = ' · '.join(d_parts)
            lines.append(
                f"- `{e['source']}` ({a.get('date', '?')}, {a.get('turns', '?')}t) "
                f"--[{e['relation']}, {qual}]--> `{e['target']}` ({b.get('date', '?')}, {b.get('turns', '?')}t)"
                + (f": {details}" if details else '')
            )

    # Past corrections / friction
    corrections = result.get('corrections') or []
    if corrections:
        lines.append('\n## Past corrections & constraints')
        for corr in corrections[:5]:
            lines.append(f"- ({corr['date']}, `{corr['conversation_id']}` / `{corr['turn_id']}`): \"{corr['text']}\"")

    # Related past conversations
    conversations = result.get('conversations') or []
    if conversations:
        lines.append('\n## Related past conversations')
        for c in conversations:
            tag = f" [match #{c['matched_rank']}: {c['match_channels']}]" if c.get('matched') else ''
            excerpt = c.get('matched_excerpt') or c.get('prompt')
            model_note = c['model'] if c['model'] and c['model'] != 'unknown' else (f"{c['model_era']} (inferred)" if c.get('model_era') else 'model unknown')
            lines.append(
                f"- **{c['date'] or 'undated'} · {c['title']}** (`{c['id']}`){tag} — "
                f"{c['turns']} turns, {c['corrections']} corrections, {model_note}\n"
                f"  > {excerpt}"
            )

    # Linked topics, patterns, and habits
    linked = result.get('linked_topics') or []
    patterns = result.get('patterns') or []
    habits = result.get('habits') or []
    if linked or patterns or habits:
        lines.append('\n## Connected context')
        if linked:
            lt_str = '; '.join(f"{lt['label']} (`{lt['id']}`, {lt['detail']})" for lt in linked)
            lines.append(f"- **Linked topics**: {lt_str}")
        if patterns:
            pat_str = ', '.join(f"{p['name']} ({p['count']})" for p in patterns)
            lines.append(f"- **Recurring patterns**: {pat_str}")
        if habits:
            hab_str = ', '.join(_format_habit(h) for h in habits)
            lines.append(f"- **Evidenced habits**: {hab_str}")

    # Compact subgraph topology summary
    sg = result.get('subgraph') or {}
    sg_edges = sg.get('edges') or []
    if sg_edges:
        lines.append(f"\n## Subgraph ({len(sg.get('nodes') or [])} nodes, {len(sg_edges)} edges)")
        for edge in sg_edges[:18]:
            extra = ''
            if edge['relation'] in ('RETRIED_AS', 'REVISITED_AS') and edge.get('turns_delta') is not None:
                extra = f" (turns {_format_delta(edge['turns_delta'], '')})"
            elif edge['relation'] == 'LINKED_TOPIC' and edge.get('detail'):
                extra = f" ({edge['detail']})"
            lines.append(f"- `{edge['source']}` --[{edge['relation']}]--> `{edge['target']}`{extra}")
        if len(sg_edges) > 18:
            lines.append(f"- … +{len(sg_edges) - 18} more edges")

    lines.append('\n_Evidence is local chat history (observed patterns, not causal claims). Call `get_conversation` with any conversation ID or `read_cypher` to inspect full turns._')
    return '\n'.join(lines)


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
        f"# Conversation: {c['title']} (`{c['id']}`)",
        f"- Date: {(c.get('created_at') or 'unknown')[:16]} · Turns: {c.get('turns') or len(detail['turns'])} · Corrections: {c.get('corrections') or 0} · Source: {c.get('source')}",
    ]
    if detail['intents']:
        intent_str = ', '.join(
            f"{i['label']} (`{i['id']}`)" + (f" in {i['topic_label']} (`{i['topic_id']}`)" if i.get('topic_id') else '')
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
