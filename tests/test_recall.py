"""Tests for Topic Brief recall, confidence thresholds, token bounding, and /api/recall (synthetic fixtures)."""
import numpy as np
import pytest

from pa.ontology import ensure_schema, materialize_lexical
from pa.recall import (
    _display_label,
    _tokens,
    format_conversation_markdown,
    inspect_conversation,
    recall_topic,
)
from pa.store import Store
from pa.web import create_app


class FixedEmbedder:
    def __init__(self, mapping=None, default=None):
        self.mapping = mapping or {}
        self.default = default or ([1.0] + [0.0] * 383)

    def embed(self, texts):
        for text in texts:
            low = text.lower()
            vec = self.default
            for key, candidate in self.mapping.items():
                if key in low:
                    vec = candidate
                    break
            yield np.array(vec, dtype=float)


def _vec(a=0.0, b=0.0, c=0.0):
    arr = np.zeros(384, dtype=float)
    arr[0], arr[1], arr[2] = a, b, c
    norm = np.linalg.norm(arr)
    return (arr / norm).tolist() if norm > 0 else arr.tolist()


def seed_rich_graph(path):
    v_api = _vec(1.0, 0.0, 0.0)
    v_linked = _vec(0.75, 0.66, 0.0)
    v_other = _vec(0.0, 0.0, 1.0)
    with Store(path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (t1:Topic {id:"topic-api", label:"checkout api errors"}) '
            'CREATE (t2:Topic {id:"topic-gw", label:"gateway timeouts"}) '
            'CREATE (t3:Topic {id:"topic-garden", label:"garden herbs"}) '
            'CREATE (i1:TaskIntent {id:"intent-api", label:"diagnose checkout api errors", verified:true, embedding:$v1}) '
            'CREATE (i2:TaskIntent {id:"intent-gw", label:"configure gateway timeouts", verified:true, embedding:$v2}) '
            'CREATE (i3:TaskIntent {id:"intent-garden", label:"grow basil indoors", verified:true, embedding:$v3}) '
            'CREATE (i1)-[:IN_TOPIC]->(t1) '
            'CREATE (i2)-[:IN_TOPIC]->(t2) '
            'CREATE (i3)-[:IN_TOPIC]->(t3) '
            'CREATE (p1:WikiPage {slug:"topic-topic-api", title:"Checkout api errors"}) '
            'CREATE (f_prop:Fact {id:"fact-prop", page:"profile", metric:"commitment:1", statement:"Maybe we could try raising upstream keepalive timeout.", commitment:"proposed", subject:"intent-api", subject_label:"diagnose checkout api errors", period_start:"2025-03-01", period_end:"2025-03-01", status:"current", active:true, source:"all", evidence_count:1}) '
            'CREATE (f_dec:Fact {id:"fact-dec", page:"profile", metric:"commitment:2", statement:"We decided on raising upstream keepalive timeout above load balancer idle.", commitment:"decided", subject:"intent-api", subject_label:"diagnose checkout api errors", period_start:"2025-03-02", period_end:"2025-03-02", status:"current", active:true, source:"all", evidence_count:1}) '
            'CREATE (f_dup:Fact {id:"fact-dec-gen1", page:"profile", metric:"commitment:2", statement:"We decided on raising upstream keepalive timeout above load balancer idle.", commitment:"decided", subject:"intent-api", subject_label:"diagnose checkout api errors", period_start:"2025-03-02", period_end:"2025-03-02", status:"superseded", active:false, source:"all", evidence_count:1}) '
            'CREATE (f_old_dec:Fact {id:"fact-old-dec", page:"profile", metric:"commitment:0", statement:"We decided on disabling HTTP keepalive completely.", commitment:"decided", subject:"intent-api", subject_label:"diagnose checkout api errors", period_start:"2025-02-10", period_end:"2025-02-10", status:"superseded", active:false, source:"all", evidence_count:1}) '
            'CREATE (f_open:Fact {id:"fact-open", page:"profile", metric:"commitment:3", statement:"Should we add circuit breaker metrics?", commitment:"proposed", subject:"intent-api", subject_label:"diagnose checkout api errors", period_start:"2025-06-15", period_end:"2025-06-15", status:"current", active:true, source:"all", evidence_count:1}) '
            'CREATE (f_prop)-[:LANDED_AS]->(f_dec) '
            'CREATE (f_dup)-[:SUPERSEDED_BY]->(f_dec) '
            'CREATE (f_old_dec)-[:SUPERSEDED_BY]->(f_dec)',
            {'v1': v_api, 'v2': v_linked, 'v3': v_other},
        )
        convs = [
            ('c1', 'Diagnose checkout 502', '2025-03-01T10:00:00Z', 12, 4, 'unknown', 'Claude 3 era', ['correction-loop'], 'Our checkout API throws 502 errors.', v_api, 'intent-api'),
            ('c2', 'Retry checkout 502', '2025-03-01T10:25:00Z', 2, 0, 'unknown', 'Claude 3 era', ['one-liner'], 'We decided on raising upstream keepalive timeout for checkout API.', v_api, 'intent-api'),
            ('c3', 'Revisit checkout API', '2025-06-15T09:00:00Z', 3, 1, 'claude-sonnet-4', 'Claude 4 era', ['constraints-list'], 'Should we add circuit breaker metrics to checkout API?', v_api, 'intent-api'),
            ('c4', 'Gateway proxy timeouts', '2025-04-01T08:00:00Z', 4, 0, 'claude-sonnet-4', 'Claude 4 era', ['one-liner'], 'Configure upstream gateway proxy timeout headers.', v_linked, 'intent-gw'),
            ('c5', 'Indoor basil soil', '2025-05-01T08:00:00Z', 2, 0, 'claude-sonnet-4', 'Claude 4 era', ['one-liner'], 'How much water does indoor basil need?', v_other, 'intent-garden'),
        ]
        for cid, title, ts, turns, corr, model, era, pats, prompt, vec, iid in convs:
            db.execute(
                'CREATE (c:Conversation {id:$id, title:$title, prompt:$prompt, created_at:$ts, turns:$turns, corrections:$corr, model:$model, model_era:$era, patterns:$pats, source:"claude"}) '
                'CREATE (c)-[:CONTAINS]->(t:Turn {id:$tid, text:$prompt, position:0, role:"user", embedding:$vec}) '
                'WITH c MATCH (i:TaskIntent {id:$iid}) CREATE (c)-[:ABOUT]->(i)',
                {'id': cid, 'title': title, 'prompt': prompt, 'ts': ts, 'turns': turns, 'corr': corr, 'model': model, 'era': era, 'pats': pats, 'tid': f'{cid}:0', 'vec': vec, 'iid': iid},
            )
        # Add both substantive correction and trivial 2-char noise correction to verify filtering.
        db.execute(
            'MATCH (c1:Conversation {id:"c1"}), (c2:Conversation {id:"c2"}), (c3:Conversation {id:"c3"}), '
            '(t1:Turn {id:"c1:0"}), (t4:Turn {id:"c4:0"}), '
            '(fp:Fact {id:"fact-prop"}), (fd:Fact {id:"fact-dec"}), (fo:Fact {id:"fact-open"}), (fold:Fact {id:"fact-old-dec"}) '
            'CREATE (c1)-[:CONTAINS]->(:Turn {id:"c1:1", text:"No, the app is not crashing; check upstream keepalive ordering.", position:1, role:"user", is_correction:true}) '
            'CREATE (c3)-[:CONTAINS]->(:Turn {id:"c3:1", text:"不是", position:1, role:"user", is_correction:true}) '
            'CREATE (c3)-[:CONTAINS]->(:Turn {id:"c3:2", text:"no", position:2, role:"user", is_correction:true}) '
            'CREATE (c1)-[:RETRIED_AS {intent_verified:true, schema_version:3, gap_minutes:25.0, turns_delta:-10, corrections_delta:-4, prompt_similarity:0.95}]->(c2) '
            'CREATE (c2)-[:REVISITED_AS {intent_verified:true, schema_version:3, gap_minutes:152640.0, turns_delta:1, corrections_delta:1, inferred_era_from:"Claude 3 era", inferred_era_to:"Claude 4 era"}]->(c3) '
            'CREATE (t1)-[:SIMILAR_TO {score:0.84}]->(t4) '
            'CREATE (fp)-[:EVIDENCED_BY]->(c1) '
            'CREATE (fd)-[:EVIDENCED_BY]->(c2) '
            'CREATE (fo)-[:EVIDENCED_BY]->(c3) '
            'CREATE (fold)-[:EVIDENCED_BY]->(c1)'
        )
        materialize_lexical(db)


def test_recall_builds_ordered_token_bounded_topic_brief(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    embedder = FixedEmbedder(
        mapping={'checkout': _vec(1.0, 0.0, 0.0), 'basil': _vec(0.0, 0.0, 1.0)},
        default=_vec(0.0, 1.0, 0.0),
    )
    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'Our checkout API is throwing 502 errors', embedder=embedder)

    assert res['matched'] is True
    assert res['match_status'] == 'strong'
    assert res['approx_tokens'] <= res['token_budget']
    assert [t['id'] for t in res['topics']] == ['topic-api']
    assert res['topics'][0]['label'] == 'Checkout API errors'
    assert res['topics'][0]['wiki_page'] == 'topic-topic-api'
    assert [c['id'] for c in res['conversations']] == ['c1', 'c2', 'c3']

    brief = res['brief']
    # Active current decisions/open proposals separated from landed & superseded facts;
    # identical-text recompilation duplicate (fact-dec-gen1) is suppressed.
    current_ids = {f['id'] for f in brief['current_state']}
    superseded_ids = {f['id'] for f in brief['superseded']}
    assert {'fact-dec', 'fact-open'} <= current_ids
    assert {'fact-prop', 'fact-old-dec'} <= superseded_ids
    assert 'fact-dec-gen1' not in superseded_ids

    # First-class corrections keep substantive constraint and drop 2-char noise ("不是", "no").
    corr_texts = [c['text'] for c in brief['corrections']]
    assert any('keepalive ordering' in t for t in corr_texts)
    assert '不是' not in corr_texts
    assert 'no' not in corr_texts

    # 2-4 bullet chronological evolution arc.
    assert 2 <= len(brief['evolution_arc']) <= 4

    # Drill-down handles include neighbor topics, conversation IDs, and Cypher handle.
    assert any(lt['id'] == 'topic-gw' for lt in brief['handles']['neighbor_topics'])
    assert [c['id'] for c in brief['handles']['conversations']] == ['c1', 'c2', 'c3']
    assert 'MATCH (c:Conversation' in brief['handles']['cypher_hint']
    assert 'Checkout API errors' in brief['starter_prompt']

    # Markdown follows exact Topic Brief order without a raw subgraph edge dump.
    md = res['markdown']
    assert '# Topic Brief: Checkout API errors' in md
    assert '## Subgraph' not in md
    idx_current = md.index('## Current state & decisions')
    idx_sup = md.index('### Superseded / landed earlier')
    idx_corr = md.index('## Corrections & constraints')
    idx_arc = md.index('## Evolution arc')
    idx_handles = md.index('## Drill-down handles')
    assert idx_current < idx_sup < idx_corr < idx_arc < idx_handles


def test_recall_token_budget_trims_cleanly(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    embedder = FixedEmbedder(mapping={'checkout': _vec(1.0, 0.0, 0.0)}, default=_vec(0.0, 1.0, 0.0))
    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'Our checkout API is throwing 502 errors', max_tokens=600, embedder=embedder)
    assert res['matched'] is True
    assert res['approx_tokens'] <= 600
    assert '# Topic Brief: Checkout API errors' in res['markdown']


def test_recall_confidence_threshold_rejects_weak_and_generic_prompts(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    # Vector with cosine 0.30 to v_api (Relate similarity 0.65 < MIN_VECTOR_ONLY_SCORE 0.72)
    # and orthogonal to v_linked/v_other in dim 5.
    weak = np.zeros(384, dtype=float)
    weak[0], weak[5] = 0.30, float(np.sqrt(1.0 - 0.30 ** 2))
    embedder = FixedEmbedder(default=weak.tolist())
    with Store(store_path, read_only=True) as db:
        res_weak = recall_topic(db, 'Explain quicksort time complexity', embedder=embedder)
        res_noise = recall_topic(db, 'so if no up go', embedder=embedder)
    for res in (res_weak, res_noise):
        assert res['matched'] is False
        assert res['match_status'] == 'none'
        assert res['topics'] == []
        assert res['subgraph'] == {'nodes': [], 'edges': []}
        assert 'no relevant history found' in res['markdown'].lower()
        assert res['brief']['starter_prompt'] == ''


def test_acronym_casing_and_two_letter_token_filtering():
    assert _display_label('ai model') == 'AI model'
    assert _display_label('diagnose checkout api errors') == 'Diagnose checkout API errors'
    assert _display_label('fix sql join totals') == 'Fix SQL join totals'
    # Generic 2-letter English words are dropped; real 2-letter tech tokens are kept.
    assert 'if' not in _tokens('if so no up go')
    assert 'so' not in _tokens('if so no up go')
    assert 'ai' in _tokens('ai model drift')
    assert 'ui' in _tokens('ui layout')


def test_recall_unclustered_fallback_without_topics(tmp_path):
    store_path = tmp_path / 'unclustered'
    with Store(store_path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (c:Conversation {id:"u1", title:"Offline parser fix", prompt:"Fix quoted parser edge case", created_at:"2025-09-01T00:00:00Z", turns:3, corrections:1}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"u1:0", text:"Fix quoted parser edge case", position:0, role:"user", embedding:$v})',
            {'v': _vec(1.0, 0.0, 0.0)},
        )
        materialize_lexical(db)
    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'quoted parser', embedder=FixedEmbedder(default=_vec(1.0, 0.0, 0.0)))
    assert res['matched'] is True
    assert res['topics'][0]['unclustered'] is True
    assert res['conversations'][0]['id'] == 'u1'
    assert len(res['brief']['evolution_arc']) == 1


def test_recall_validation_and_conversation_drilldown(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    with Store(store_path, read_only=True) as db:
        with pytest.raises(ValueError):
            recall_topic(db, '   ')
        with pytest.raises(ValueError):
            recall_topic(db, 'x' * 2001)
        with pytest.raises(ValueError):
            recall_topic(db, 'checkout', max_topics=0)
        with pytest.raises(ValueError):
            recall_topic(db, 'checkout', max_tokens=100)
        detail = inspect_conversation(db, 'c1')
        assert detail is not None
        assert len(detail['turns']) == 2
        assert detail['turns'][1]['is_correction'] is True
        md = format_conversation_markdown(detail)
        assert '[correction]' in md
        assert inspect_conversation(db, 'missing-id') is None


def test_web_recall_api_and_homepage_ui(tmp_path, monkeypatch):
    import pa.search as retrieval

    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    orthogonal = np.zeros(384, dtype=float)
    orthogonal[9] = 1.0
    embedder = FixedEmbedder(mapping={'checkout': _vec(1.0, 0.0, 0.0)}, default=orthogonal.tolist())
    monkeypatch.setattr(retrieval, 'local_embedder', lambda: embedder)

    client = create_app(store_path).test_client()
    # Homepage renders recall box, muted MCP footer hint (initially hidden), and safely escapes ?q=
    home = client.get('/?q=<script>alert(1)</script>')
    assert home.status_code == 200
    assert b'Recall a topic' in home.data
    assert b'Continue this in your AI client via MCP' in home.data
    assert b'Copy starter prompt' in home.data
    assert b'MCP setup' in home.data
    assert b'pa mcp --store' in home.data
    assert b'<script>alert(1)</script>' not in home.data
    assert b'&lt;script&gt;alert(1)&lt;/script&gt;' in home.data

    # Valid /api/recall call returns mirrored Topic Brief + URLs
    resp = client.post('/api/recall', json={'q': 'checkout API 502'})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['matched'] is True
    assert data['brief']['match_status'] == 'strong'
    assert data['brief']['topics'][0]['id'] == 'topic-api'
    assert data['brief']['topics'][0]['wiki_url'].startswith('/wiki?')
    assert data['brief']['topics'][0]['graph_url'].endswith('#relationship-graph')
    assert data['brief']['handles']['conversations'][0]['url'].startswith('/conversation/c1')
    assert data['brief']['handles']['neighbor_topics'][0]['graph_url'].endswith('#relationship-graph')
    assert 'Checkout API errors' in data['brief']['starter_prompt']
    assert 'pa mcp --store' in data['mcp_command']

    # No-match /api/recall call returns matched=False & explicit no relevant history found
    miss = client.post('/api/recall', json={'q': 'What is the capital of France?'})
    assert miss.status_code == 200
    miss_data = miss.get_json()
    assert miss_data['matched'] is False
    assert miss_data['brief']['match_status'] == 'none'
    assert 'no relevant history found' in miss_data['markdown'].lower()

    # Validation errors
    assert client.post('/api/recall', json={'q': '   '}).status_code == 400
    assert client.post('/api/recall', json={'q': 'x' * 2001}).status_code == 400
    assert client.post('/api/recall', json={'q': 'ok', 'max_topics': 9}).status_code == 400
    assert client.post('/api/recall', json={'q': 'ok', 'max_tokens': 50}).status_code == 400
    assert client.post('/api/recall', json={}).status_code == 400
