"""Tests for Topic Brief recall, confidence thresholds, token bounding, and /api/recall (synthetic fixtures)."""
import numpy as np
import pytest

from pa.ontology import ensure_schema, materialize_lexical
from pa.recall import (
    _build_evolution_arc,
    _display_label,
    _is_substantive_correction,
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
    # Homepage renders recall box and muted MCP footer hint without reflecting ?q= (avoids prompts in access logs)
    home = client.get('/?q=<script>alert(1)</script>')
    assert home.status_code == 200
    assert b'Recall a topic' in home.data
    assert b'Continue this in your AI client via MCP' in home.data
    assert b'Copy starter prompt' in home.data
    assert b'MCP setup' in home.data
    assert b'mcp --store' in home.data
    assert b'<script>alert(1)</script>' not in home.data
    assert b'&lt;script&gt;alert(1)&lt;/script&gt;' not in home.data
    assert b'data-initial-query' not in home.data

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
    assert 'mcp --store' in data['mcp_command']
    assert not data['mcp_command'].startswith('.venv/')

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


def test_recall_long_prompt_matches_terms_beyond_500_chars(tmp_path):
    store_path = tmp_path / 'long_prompt'
    v_queue = _vec(1.0, 0.0, 0.0)
    v_other = _vec(0.0, 1.0, 0.0)
    with Store(store_path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (t1:Topic {id:"topic-workers", label:"background workers"}) '
            'CREATE (i1:TaskIntent {id:"intent-workers", label:"debug worker pool", verified:true, embedding:$vq}) '
            'CREATE (i1)-[:IN_TOPIC]->(t1) '
            'CREATE (c1:Conversation {id:"cw1", title:"Worker retry backlog", prompt:"Investigate billing_dlq_shard backlog", created_at:"2025-07-01T10:00:00Z", turns:3, corrections:0}) '
            'CREATE (c1)-[:CONTAINS]->(:Turn {id:"cw1:0", text:"Investigate billing_dlq_shard backlog in worker pool", position:0, role:"user", embedding:$vq}) '
            'CREATE (c1)-[:ABOUT]->(i1)',
            {'vq': v_queue},
        )
        materialize_lexical(db)

    # 650+ char unrelated prefix followed by the only matching term beyond character 500.
    long_prefix = ('traceback line detail placeholder frame ' * 18)
    assert len(long_prefix) > 600
    prompt_lexical = long_prefix + ' billing_dlq_shard backlog'
    prompt_vector = long_prefix + ' semantic_tail_trigger'

    with Store(store_path, read_only=True) as db:
        # 1) Lexical match past char 500 even with orthogonal vector.
        res_lex = recall_topic(db, prompt_lexical, embedder=FixedEmbedder(default=v_other))
        assert res_lex['matched'] is True
        assert [t['id'] for t in res_lex['topics']] == ['topic-workers']
        assert res_lex['conversations'][0]['id'] == 'cw1'

        # 2) Windowed semantic match past char 500 with no lexical overlap.
        res_vec = recall_topic(
            db,
            prompt_vector,
            embedder=FixedEmbedder(mapping={'semantic_tail_trigger': v_queue}, default=v_other),
        )
        assert res_vec['matched'] is True
        assert [t['id'] for t in res_vec['topics']] == ['topic-workers']


def test_recall_exact_lexical_match_beyond_excerpt_500_chars(tmp_path):
    store_path = tmp_path / 'long_turn'
    v_doc = _vec(1.0, 0.0, 0.0)
    v_orth = _vec(0.0, 1.0, 0.0)
    long_turn = ('status ok routine log output entry ' * 20) + ' fatal deadlock_monitor triggered'
    assert len(long_turn) > 600
    with Store(store_path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (t1:Topic {id:"topic-db", label:"database locking"}) '
            'CREATE (i1:TaskIntent {id:"intent-db", label:"inspect lock contention", verified:true, embedding:$vd}) '
            'CREATE (i1)-[:IN_TOPIC]->(t1) '
            'CREATE (c1:Conversation {id:"cd1", title:"Nightly batch log", prompt:"Check nightly log", created_at:"2025-07-02T10:00:00Z", turns:2, corrections:0}) '
            'CREATE (c1)-[:CONTAINS]->(:Turn {id:"cd1:0", text:$txt, position:0, role:"user", embedding:$vd}) '
            'CREATE (c1)-[:ABOUT]->(i1)',
            {'vd': v_doc, 'txt': long_turn},
        )
        materialize_lexical(db)

    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'deadlock_monitor', embedder=FixedEmbedder(default=v_orth))
    assert res['matched'] is True
    assert [c['id'] for c in res['conversations']] == ['cd1']
    assert 'deadlock_monitor' in (res['conversations'][0]['matched_excerpt'] or '')


def test_recall_mixed_archive_preserves_unassigned_best_match(tmp_path):
    store_path = tmp_path / 'mixed'
    v_deploy = _vec(1.0, 0.0, 0.0)
    v_weak = _vec(0.7, 0.714, 0.0)
    with Store(store_path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (t1:Topic {id:"topic-deploy", label:"release rollout"}) '
            'CREATE (i1:TaskIntent {id:"intent-deploy", label:"plan rollout", verified:true, embedding:$vw}) '
            'CREATE (i1)-[:IN_TOPIC]->(t1) '
            'CREATE (c1:Conversation {id:"old-assigned", title:"Old rollout checklist", prompt:"Check canary deploy flags", created_at:"2025-01-10T10:00:00Z", turns:4, corrections:0}) '
            'CREATE (c1)-[:CONTAINS]->(:Turn {id:"old-assigned:0", text:"Check canary deploy flags", position:0, role:"user", embedding:$vw}) '
            'CREATE (c1)-[:ABOUT]->(i1) '
            'CREATE (u1:Conversation {id:"new-unassigned", title:"Canary deploy crash", prompt:"Canary deploy crash on pod startup", created_at:"2025-09-10T10:00:00Z", turns:3, corrections:1}) '
            'CREATE (u1)-[:CONTAINS]->(:Turn {id:"new-unassigned:0", text:"Canary deploy crash on pod startup", position:0, role:"user", embedding:$vd})',
            {'vw': v_weak, 'vd': v_deploy},
        )
        materialize_lexical(db)

    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'Canary deploy crash on pod startup', embedder=FixedEmbedder(default=v_deploy))
        res_single = recall_topic(db, 'Canary deploy crash on pod startup', max_topics=1, embedder=FixedEmbedder(default=v_deploy))

    assert res['matched'] is True
    assert 'new-unassigned' in [c['id'] for c in res['conversations']]
    assert 'new-unassigned' in res['markdown']
    assert any(t['unclustered'] for t in res['topics'])
    assert 'new-unassigned' in [c['id'] for c in res_single['conversations']]


def test_recall_degraded_search_distinguished_from_no_match(tmp_path, monkeypatch, capsys):
    import json as _json
    import pa.search as retrieval
    from pa.cli import main as cli_main

    class BrokenEmbedder:
        def embed(self, texts):
            raise RuntimeError('fastembed model weights missing offline')

    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)

    with Store(store_path, read_only=True) as db:
        # 1) No label or fulltext match while embedder fails -> unavailable (NOT confirmed no-match)
        unavail = recall_topic(db, 'quantum flux capacitor calibration', embedder=BrokenEmbedder())
        assert unavail['matched'] is False
        assert unavail['match_status'] == 'unavailable'
        assert unavail['search_degraded'] is True
        assert 'weights missing offline' in (unavail['search_error'] or '')
        assert 'unavailable' in unavail['markdown'].lower()
        assert 'no relevant history found' not in unavail['markdown'].lower()

        # 2) Fallback match succeeds while embedder fails -> matched with degraded warning
        degraded_hit = recall_topic(db, 'checkout API errors', embedder=BrokenEmbedder())
        assert degraded_hit['matched'] is True
        assert degraded_hit['search_degraded'] is True
        assert 'degraded' in degraded_hit['markdown'].lower()

    # 3) Web /api/recall returns 503 when search is unavailable and no fallback matches
    monkeypatch.setattr(retrieval, 'local_embedder', lambda: BrokenEmbedder())
    client = create_app(store_path).test_client()
    resp = client.post('/api/recall', json={'q': 'quantum flux capacitor calibration'})
    assert resp.status_code == 503
    body = resp.get_json()
    assert body['match_status'] == 'unavailable'
    assert body['search_degraded'] is True

    # 4) CLI `pa query recall` reports degraded status on stderr and exits non-zero when unavailable
    monkeypatch.setattr('sys.argv', ['pa', 'query', 'recall', 'quantum flux capacitor calibration', '--store', str(store_path)])
    with pytest.raises(SystemExit) as exc:
        cli_main()
    assert exc.value.code == 1
    captured = capsys.readouterr()
    cli_payload = _json.loads(captured.out)
    assert cli_payload['match_status'] == 'unavailable'
    assert 'degraded' in captured.err.lower()


def test_recall_retired_decision_reopens_proposal_after_recompile(tmp_path):
    from pa.wiki import compile_wiki

    store_path = tmp_path / 'commitment_store'
    v_cache = _vec(1.0, 0.0, 0.0)
    with Store(store_path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (t:Topic {id:"topic-cache", label:"caching strategy"}) '
            'CREATE (i:TaskIntent {id:"intent-cache", label:"caching strategy", verified:true, embedding:$v}) '
            'CREATE (i)-[:IN_TOPIC]->(t) '
            'CREATE (c1:Conversation {id:"p1", title:"Caching proposal", prompt:"Maybe try caching", created_at:"2025-01-01T00:00:00Z", turns:1, corrections:0}) '
            'CREATE (c1)-[:CONTAINS]->(:Turn {id:"p1:0", text:"Maybe try caching", position:0, role:"user", embedding:$v}) '
            'CREATE (c1)-[:ABOUT]->(i) '
            'CREATE (c2:Conversation {id:"d1", title:"Caching decision", prompt:"We decided on caching", created_at:"2025-02-01T00:00:00Z", turns:1, corrections:0}) '
            'CREATE (c2)-[:CONTAINS]->(:Turn {id:"d1:0", text:"We decided on caching", position:0, role:"user", embedding:$v}) '
            'CREATE (c2)-[:ABOUT]->(i)',
            {'v': v_cache},
        )
        materialize_lexical(db)
        compile_wiki(db)
        before = recall_topic(db, 'caching strategy', embedder=FixedEmbedder(default=v_cache))
        assert any(item['state'] == 'landed' for item in before['brief']['superseded'])
        assert not any(item['state'] == 'open_proposal' for item in before['brief']['current_state'])

        # Edit the decision turn so it is no longer a decision and recompile: historical LANDED_AS link remains,
        # but the target decision is now retired, so recall must classify the proposal as open again.
        db.execute('MATCH (t:Turn {id:"d1:0"}) SET t.text="Explain caching"')
        compile_wiki(db)
        after = recall_topic(db, 'caching strategy', embedder=FixedEmbedder(default=v_cache))
        assert any(item['state'] == 'open_proposal' and 'caching' in item['statement'].lower() for item in after['brief']['current_state'])
        assert not any(item['state'] == 'landed' for item in after['brief']['superseded'])

        # Add a newer active decision and recompile: both historical and active landing targets coexist;
        # active target must be chosen for landed_as.
        db.execute(
            'MATCH (i:TaskIntent {id:"intent-cache"}) '
            'CREATE (c3:Conversation {id:"d2", title:"Final caching decision", prompt:"We decided on caching in Redis", created_at:"2025-03-01T00:00:00Z", turns:1, corrections:0}) '
            'CREATE (c3)-[:CONTAINS]->(:Turn {id:"d2:0", text:"We decided on caching in Redis", position:0, role:"user", embedding:$v}) '
            'CREATE (c3)-[:ABOUT]->(i)',
            {'v': v_cache},
        )
        materialize_lexical(db)
        compile_wiki(db)
        relanded = recall_topic(db, 'caching strategy', embedder=FixedEmbedder(default=v_cache))
        landed_items = [item for item in relanded['brief']['superseded'] if item['state'] == 'landed']
        assert len(landed_items) == 1
        active_dec_ids = {item['id'] for item in relanded['brief']['current_state'] if item['state'] == 'decided'}
        assert landed_items[0]['landed_as'] in active_dec_ids


def test_recall_evolution_arc_does_not_merge_separate_or_branching_revisit_chains():
    def _conv(cid, title, date, turns, corr):
        return {
            'id': cid,
            'title': title,
            'created_at': f'{date}T10:00:00Z',
            'date': date,
            'turns': turns,
            'corrections': corr,
            'model_era': 'Claude 4 era',
        }

    # 1) Single contiguous 3-revisit chain collapses cleanly from c1 -> c4.
    convs_single = [
        _conv('c1', 'Checkout debug 1', '2025-01-01', 10, 3),
        _conv('c2', 'Checkout debug 2', '2025-02-01', 7, 2),
        _conv('c3', 'Checkout debug 3', '2025-03-01', 5, 1),
        _conv('c4', 'Checkout debug 4', '2025-04-01', 2, 0),
    ]
    evo_single = [
        {'source': 'c1', 'target': 'c2', 'relation': 'REVISITED_AS', 'verified': True, 'turns_delta': -3, 'corrections_delta': -1},
        {'source': 'c2', 'target': 'c3', 'relation': 'REVISITED_AS', 'verified': True, 'turns_delta': -2, 'corrections_delta': -1},
        {'source': 'c3', 'target': 'c4', 'relation': 'REVISITED_AS', 'verified': True, 'turns_delta': -3, 'corrections_delta': -1},
    ]
    arc_single = _build_evolution_arc(convs_single, evo_single, [], [])
    revisit_bullets = [b for b in arc_single if b['kind'] == 'revisit']
    assert len(revisit_bullets) == 1
    assert 'Revisited 3 times' in revisit_bullets[0]['summary']
    assert '-8 turns' in revisit_bullets[0]['summary']
    assert revisit_bullets[0]['conversation_ids'] == ['c1', 'c4']

    # 2) Two separate chains (c1 -> c2 -> c3 and c4 -> c5, 3 revisits total, no retries) must NOT merge c1 -> c5.
    convs_sep = [
        _conv('c1', 'Checkout debug 1', '2025-01-01', 12, 4),
        _conv('c2', 'Checkout debug 2', '2025-02-01', 8, 2),
        _conv('c3', 'Checkout debug 3', '2025-03-01', 4, 1),
        _conv('c4', 'Timeout config 1', '2025-04-01', 2, 0),
        _conv('c5', 'Timeout config 2', '2025-05-01', 3, 0),
    ]
    evo_sep = [
        {'source': 'c1', 'target': 'c2', 'relation': 'REVISITED_AS', 'verified': True, 'turns_delta': -4, 'corrections_delta': -2},
        {'source': 'c2', 'target': 'c3', 'relation': 'REVISITED_AS', 'verified': True, 'turns_delta': -4, 'corrections_delta': -1},
        {'source': 'c4', 'target': 'c5', 'relation': 'REVISITED_AS', 'verified': True, 'turns_delta': 1, 'corrections_delta': 0},
    ]
    arc_sep = _build_evolution_arc(convs_sep, evo_sep, [], [])
    for b in arc_sep:
        assert not (set(b['conversation_ids']) == {'c1', 'c5'}), f'Merged separate chains: {b}'
    assert any(b['conversation_ids'] == ['c1', 'c3'] and '-8 turns' in b['summary'] for b in arc_sep)
    assert any(b['conversation_ids'] == ['c4', 'c5'] and '+1 turn' in b['summary'] for b in arc_sep)

    # 3) Branching revisits (c1 -> c2, c1 -> c3, c1 -> c4) must NOT collapse across sibling leaves.
    convs_branch = [
        _conv('c1', 'Root task', '2025-01-01', 6, 1),
        _conv('c2', 'Branch A', '2025-02-01', 4, 0),
        _conv('c3', 'Branch B', '2025-03-01', 5, 1),
        _conv('c4', 'Branch C', '2025-04-01', 2, 0),
    ]
    evo_branch = [
        {'source': 'c1', 'target': 'c2', 'relation': 'REVISITED_AS', 'verified': False, 'turns_delta': -2, 'corrections_delta': -1},
        {'source': 'c1', 'target': 'c3', 'relation': 'REVISITED_AS', 'verified': False, 'turns_delta': -1, 'corrections_delta': 0},
        {'source': 'c1', 'target': 'c4', 'relation': 'REVISITED_AS', 'verified': False, 'turns_delta': -4, 'corrections_delta': -1},
    ]
    arc_branch = _build_evolution_arc(convs_branch, evo_branch, [], [])
    assert all('Revisited 3 times' not in b['summary'] for b in arc_branch)
    assert all(b['conversation_ids'][0] == 'c1' for b in arc_branch if b['kind'] == 'revisit')


@pytest.mark.parametrize('text', [
    'No, use Go.',
    'No, SQL only.',
    'Actually, use Rust',
    'Actually, use C instead.',
    'No, use R.',
    'No, use C++.',
    'Use C instead.',
    'No, make it read-only.',
    'No, make it read only.',
    'Make it read-only.',
    'No, make it write-only.',
    'Wrong, port 8080',
    'Instead, return 404',
    'Not quite, use UTC',
    "No, don't mock DB",
    'Use Go instead.',
    'No, the app is not crashing; check upstream keepalive ordering.',
    '不是，用 Go',
    '不是，用 C',
    '不对，用Go',
    '不对，改用 SQL',
    '不要用正则',
    '别用 mock',
    '错了，是 8080',
    '不行，必须本地运行',
    '我还是需要本地数据库的例子',
    '不是，主要还是用 SQLite 做本地存储',
])
def test_is_substantive_correction_keeps_directives_en_and_zh(text):
    assert _is_substantive_correction(text) is True


@pytest.mark.parametrize('text', [
    '',
    'no',
    'No.',
    'nope',
    'wrong',
    'try again',
    'No, fix it.',
    'No, try again.',
    'No, not that.',
    'No, thanks.',
    'No, use a.',
    'No, use it.',
    'R u sure?',
    'No, so-so.',
    'No, re-try.',
    'Really?',
    'Are you sure?',
    'oops wrong file',
    'found it, clicked the wrong file',
    'nvm found it',
    'just kidding',
    '不是',
    '不是吧',
    '不对',
    '不对吧',
    '错了',
    '算了吧',
    '重来',
    '真的上过么',
    '真的吗？',
    '确定吗',
    '是吗？',
    '找到了 刚才传文件点错了😂',
    '发错了',
    '不好意思传错了',
    '开玩笑的',
])
def test_is_substantive_correction_drops_noise_en_and_zh(text):
    assert _is_substantive_correction(text) is False


def test_recall_short_correction_retained_and_noise_dropped_end_to_end(tmp_path):
    store_path = tmp_path / 'corr_e2e'
    v_lang = _vec(1.0, 0.0, 0.0)
    with Store(store_path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (t:Topic {id:"topic-cli", label:"cli service"}) '
            'CREATE (i:TaskIntent {id:"intent-cli", label:"build cli service", verified:true, embedding:$v}) '
            'CREATE (i)-[:IN_TOPIC]->(t) '
            'CREATE (c:Conversation {id:"cc1", title:"CLI language choice", prompt:"Build a small CLI service", created_at:"2025-08-01T10:00:00Z", turns:10, corrections:9}) '
            'CREATE (c)-[:ABOUT]->(i) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:0", text:"Build a small CLI service", position:0, role:"user", embedding:$v}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:1", text:"No, use Go.", position:1, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:2", text:"Actually, use C instead.", position:2, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:3", text:"No, make it read-only.", position:3, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:4", text:"不是，用 Go", position:4, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:5", text:"不是，改用 SQLite", position:5, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:6", text:"no", position:6, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:7", text:"真的上过么", position:7, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:8", text:"找到了 刚才传文件点错了😂", position:8, role:"user", is_correction:true}) '
            'CREATE (c)-[:CONTAINS]->(:Turn {id:"cc1:9", text:"不是", position:9, role:"user", is_correction:true})',
            {'v': v_lang},
        )
        materialize_lexical(db)

    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'Build a small CLI service', embedder=FixedEmbedder(default=v_lang))
    corr_texts = [c['text'] for c in res['brief']['corrections']]
    assert 'No, use Go.' in corr_texts
    assert 'Actually, use C instead.' in corr_texts
    assert 'No, make it read-only.' in corr_texts
    assert '不是，用 Go' in corr_texts
    assert '不是，改用 SQLite' in corr_texts
    assert 'no' not in corr_texts
    assert '真的上过么' not in corr_texts
    assert '找到了 刚才传文件点错了😂' not in corr_texts
    assert '不是' not in corr_texts


def test_recall_multi_topic_attributes_linked_topics_and_facts_accurately(tmp_path):
    store_path = tmp_path / 'multi_attr'
    v_shared = _vec(1.0, 0.0, 0.0)
    v_obs = _vec(0.0, 0.0, 1.0)
    with Store(store_path) as db:
        ensure_schema(db)
        db.execute(
            'CREATE (t1:Topic {id:"topic-checkout", label:"checkout service"}) '
            'CREATE (t2:Topic {id:"topic-gw", label:"gateway proxy"}) '
            'CREATE (t3:Topic {id:"topic-obs", label:"observability metrics"}) '
            'CREATE (i1:TaskIntent {id:"intent-checkout", label:"checkout service", verified:true, embedding:$vs}) '
            'CREATE (i2:TaskIntent {id:"intent-gw", label:"gateway proxy", verified:true, embedding:$vs}) '
            'CREATE (i3:TaskIntent {id:"intent-obs", label:"observability metrics", verified:true, embedding:$vo}) '
            'CREATE (i1)-[:IN_TOPIC]->(t1) '
            'CREATE (i2)-[:IN_TOPIC]->(t2) '
            'CREATE (i3)-[:IN_TOPIC]->(t3) '
            'CREATE (p:Project {id:"proj-gw"}) '
            'CREATE (c1:Conversation {id:"mc1", title:"Checkout gateway error", prompt:"Checkout gateway error 502", created_at:"2025-05-01T10:00:00Z", turns:3, corrections:0}) '
            'CREATE (c1)-[:CONTAINS]->(:Turn {id:"mc1:0", text:"Checkout gateway error 502", position:0, role:"user", embedding:$vs}) '
            'CREATE (c1)-[:ABOUT]->(i1) '
            'CREATE (c2:Conversation {id:"mc2", title:"Gateway proxy rules", prompt:"Checkout gateway proxy rules", created_at:"2025-05-02T10:00:00Z", turns:3, corrections:0}) '
            'CREATE (c2)-[:CONTAINS]->(:Turn {id:"mc2:0", text:"Checkout gateway proxy rules", position:0, role:"user", embedding:$vs}) '
            'CREATE (c2)-[:ABOUT]->(i2) '
            'CREATE (c2)-[:IN_PROJECT]->(p) '
            'CREATE (c3:Conversation {id:"mc3", title:"Observability dashboard", prompt:"Prometheus alerts", created_at:"2025-05-03T10:00:00Z", turns:2, corrections:0}) '
            'CREATE (c3)-[:CONTAINS]->(:Turn {id:"mc3:0", text:"Prometheus alerts", position:0, role:"user", embedding:$vo}) '
            'CREATE (c3)-[:ABOUT]->(i3) '
            'CREATE (c3)-[:IN_PROJECT]->(p) '
            'CREATE (:Fact {id:"fact-gw-page", page:"topic-topic-gw", metric:"topic:gw", statement:"Gateway proxy: 12 chats", commitment:"unknown", status:"current", active:true, period_start:"2025-05-01", period_end:"2025-05-31", source:"all", evidence_count:1}) '
            'CREATE (:Fact {id:"fact-unattached", page:"profile", metric:"commitment:gw", statement:"We decided on strict gateway TLS", commitment:"decided", subject:"intent-gw-hidden", subject_label:"hidden", status:"current", active:true, period_start:"2025-05-02", period_end:"2025-05-02", source:"all", evidence_count:0})',
            {'vs': v_shared, 'vo': v_obs},
        )
        # Attach a hidden intent under topic-gw so fact-unattached is NOT directly displayed as an intent node,
        # and also add a fact whose subject is not in any displayed topic page/node.
        db.execute(
            'MATCH (t2:Topic {id:"topic-gw"}) '
            'CREATE (ih:TaskIntent {id:"intent-gw-hidden", label:"gw tls", verified:true}) '
            'CREATE (ih)-[:IN_TOPIC]->(t2)'
        )
        materialize_lexical(db)

    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'Checkout gateway error', max_topics=2, embedder=FixedEmbedder(default=v_shared))

    located_ids = [t['id'] for t in res['topics']]
    assert set(located_ids) == {'topic-checkout', 'topic-gw'}
    edges = res['subgraph']['edges']
    # Linked topic `topic-obs` is supported ONLY by `topic-gw` (shared project), NOT `topic-checkout`.
    obs_edges = [e for e in edges if e['relation'] == 'LINKED_TOPIC' and e['target'] == 'topic-obs']
    assert obs_edges
    assert all(e['source'] == 'topic-gw' for e in obs_edges)
    assert not any(e['source'] == 'topic-checkout' for e in obs_edges)
    # Fact on topic-gw (via subject's topic) must attach to topic-gw, NOT topic-checkout.
    fact_edges = [e for e in edges if e['source'] == 'fact-unattached']
    assert fact_edges == [{'source': 'fact-unattached', 'target': 'topic-gw', 'relation': 'ABOUT'}]


def test_web_mcp_command_is_portable_for_demo_and_external_stores(tmp_path, monkeypatch):
    import html
    import shlex
    from pathlib import Path
    import pa.search as retrieval
    import pa.web as web_mod

    embedder = FixedEmbedder(mapping={'checkout': _vec(1.0, 0.0, 0.0)}, default=_vec(0.0, 1.0, 0.0))
    monkeypatch.setattr(retrieval, 'local_embedder', lambda: embedder)
    monkeypatch.setattr(web_mod.shutil, 'which', lambda name: '/usr/bin/uv' if name == 'uv' else None)

    # 1) External store with a space in the path
    ext_store = tmp_path / 'my external store' / 'store'
    seed_rich_graph(ext_store)
    ext_client = create_app(ext_store).test_client()
    resp = ext_client.post('/api/recall', json={'q': 'checkout API'})
    assert resp.status_code == 200
    cmd = resp.get_json()['mcp_command']
    assert 'pa mcp --store' in cmd
    assert '.venv/bin/pa' not in cmd
    assert shlex.quote(str(ext_store.resolve())) in cmd
    tokens = shlex.split(cmd)
    assert tokens[-2:] == ['--store', str(ext_store.resolve())]

    home = html.unescape(ext_client.get('/').text)
    assert cmd in home

    # 2) Demo store inside the checkout still uses absolute paths (no relative demo/store or .venv/bin/pa)
    demo_store = Path(__file__).resolve().parents[1] / 'demo' / 'store'
    if (demo_store / 'manifest.json').exists():
        demo_client = create_app(demo_store).test_client()
        demo_home = html.unescape(demo_client.get('/').text)
        assert 'uv run --directory' in demo_home
        assert '.venv/bin/pa' not in demo_home
        assert str(demo_store.resolve()) in demo_home


def test_web_mcp_command_falls_back_when_uv_is_absent(tmp_path, monkeypatch):
    import html
    import shlex
    import sys
    from pathlib import Path
    import pa.search as retrieval
    import pa.web as web_mod

    embedder = FixedEmbedder(mapping={'checkout': _vec(1.0, 0.0, 0.0)}, default=_vec(0.0, 1.0, 0.0))
    monkeypatch.setattr(retrieval, 'local_embedder', lambda: embedder)
    monkeypatch.setattr(web_mod.shutil, 'which', lambda name: None)

    ext_store = tmp_path / 'pip store' / 'store'
    seed_rich_graph(ext_store)
    client = create_app(ext_store).test_client()
    expected = f'{shlex.quote(sys.executable)} -m pa.cli mcp --store {shlex.quote(str(ext_store.resolve()))}'

    home = html.unescape(client.get('/').text)
    assert expected in home
    assert 'uv run --directory' not in home

    resp = client.post('/api/recall', json={'q': 'checkout API'})
    assert resp.status_code == 200
    assert resp.get_json()['mcp_command'] == expected

    demo_store = Path(__file__).resolve().parents[1] / 'demo' / 'store'
    if (demo_store / 'manifest.json').exists():
        demo_expected = f'{shlex.quote(sys.executable)} -m pa.cli mcp --store {shlex.quote(str(demo_store.resolve()))}'
        demo_home = html.unescape(create_app(demo_store).test_client().get('/').text)
        assert demo_expected in demo_home
        assert 'uv run --directory' not in demo_home


def test_bare_hyphenated_retry_is_not_a_constraint():
    from pa.recall import _is_substantive_correction
    assert not _is_substantive_correction("No, re-run it.")
    assert not _is_substantive_correction("No, re-write it.")
    assert _is_substantive_correction("No, use SQLite instead.")
    assert _is_substantive_correction("No, make it read-only.")


def test_hyphenated_option_is_a_constraint():
    from pa.recall import _is_substantive_correction
    assert _is_substantive_correction("No, use no-store.")
    assert _is_substantive_correction("No, render it server-side.")
    assert not _is_substantive_correction("No, uh-oh.")
    assert not _is_substantive_correction("No, please fix-it.")
    assert _is_substantive_correction("No, do it server-side.")
    assert not _is_substantive_correction("No, re-run it.")


def test_multi_part_hyphenated_policy_is_a_constraint():
    # Devin Review PR #49: copy-on-write / pass-by-copy are made only of
    # directive/filler parts but name a concrete policy.
    assert _is_substantive_correction("No, use copy-on-write.")
    assert _is_substantive_correction("No, pass-by-copy.")
    assert _is_substantive_correction("No, read-write.")
    # Known noise shapes stay dropped.
    assert not _is_substantive_correction("No, re-run it.")
    # Devin Review PR #49 (b226fca): hyphenated pronoun/politeness tails are still bare retries.
    for retry in ("No, re-run-it.", "No, fix-it-please.", "No, re-do-it.", "No, re-try-it."):
        assert not _is_substantive_correction(retry), retry
    assert _is_substantive_correction("No, use read-write.")
    # Devin Review PR #49 (7bbc5d3): real compounds around one directive stay concrete.
    # Devin Review PR #49 (2e00f79): modifier/politeness tails are still bare retries.
    for retry in ("No, just-fix-it.", "No, re-run-it-thanks.", "No, fix-it-thank-you.", "No, sorry-re-run-it."):
        assert not _is_substantive_correction(retry), retry
    assert _is_substantive_correction("No, keep it OK-only.")
    assert _is_substantive_correction("No, use copy-on-write.")
    assert _is_substantive_correction("No, add-on.")
    assert _is_substantive_correction("No, use stop-and-wait.")
    assert not _is_substantive_correction("No, re-write it.")
    assert not _is_substantive_correction("No, please fix-it.")
    assert not _is_substantive_correction("No, uh-oh.")
    assert not _is_substantive_correction("No, so-so.")
    assert not _is_substantive_correction("No, re-try.")


def test_hyphenated_policy_corrections_survive_into_topic_brief(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    with Store(store_path) as db:
        db.execute(
            'MATCH (c2:Conversation {id:"c2"}), (c3:Conversation {id:"c3"}) '
            'CREATE (c3)-[:CONTAINS]->(:Turn {id:"c3:3", text:"No, use copy-on-write.", position:3, role:"user", is_correction:true}) '
            'CREATE (c2)-[:CONTAINS]->(:Turn {id:"c2:1", text:"No, pass-by-copy.", position:1, role:"user", is_correction:true}) '
            'CREATE (c2)-[:CONTAINS]->(:Turn {id:"c2:2", text:"No, re-run it.", position:2, role:"user", is_correction:true}) '
            'CREATE (c2)-[:CONTAINS]->(:Turn {id:"c2:4", text:"No, re-run-it.", position:4, role:"user", is_correction:true})'
        )
    embedder = FixedEmbedder(mapping={'checkout': _vec(1.0, 0.0, 0.0)}, default=_vec(0.0, 1.0, 0.0))
    with Store(store_path, read_only=True) as db:
        res = recall_topic(db, 'Our checkout API is throwing 502 errors', embedder=embedder)
    corr_texts = [c['text'] for c in res['brief']['corrections']]
    assert any('copy-on-write' in t for t in corr_texts)
    assert any('pass-by-copy' in t for t in corr_texts)
    assert not any('re-run' in t for t in corr_texts)
