"""Synthetic regressions for legacy online stores; never use private exports."""
import json
import pytest
from pa.branches import fingerprint, active_content
from pa.ingest import ingest, normalize
from pa.enrich import enrich
from pa.store import Store
from test_ingest import fixture, TinyEmbedder, TinyAnalyst


def snapshot(db):
    return (db.execute('MATCH(n) RETURN labels(n) AS labels,properties(n) AS props ORDER BY id(n)'),
            db.execute('MATCH(a)-[r]->(b) RETURN a.id AS a,b.id AS b,type(r) AS type,properties(r) AS props ORDER BY id(r)'))


@pytest.mark.parametrize('version',[1,2,3,4])
@pytest.mark.parametrize('mode',[False,True])
@pytest.mark.parametrize('drop',[(),('platform',),('last_activity_at','activity_source'),('platform','last_activity_at','activity_source')])
def test_legacy_fingerprint_offline_reimport_is_exact_noop(tmp_path,version,mode,drop):
    raw=fixture();path=tmp_path/'export.json';path.write_text(json.dumps([raw]))
    store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    original={k:v for k,v in active_content(normalize(raw)).items() if k not in drop}
    with Store(store) as db:
        db.execute('MATCH(c:Conversation) SET c.active_fingerprint=null,c.branch_metadata=null,c.fingerprint=$fp',{'fp':fingerprint([version,mode,original])})
        for key in drop:db.execute(f'MATCH(c:Conversation) SET c.{key}=null')
        before=snapshot(db)
    assert ingest([path],store,offline=True,embedder=TinyEmbedder())['processed']==0
    with Store(store) as db:assert snapshot(db)==before


def test_offline_changed_content_preserves_unchanged_turn_analysis(tmp_path):
    raw=fixture();path=tmp_path/'export.json';path.write_text(json.dumps([raw]))
    store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:
        before=db.execute('MATCH(t:Turn) RETURN t.id AS id,t.followup_kind AS kind,t.label_source AS source,t.is_correction AS correction ORDER BY id')
        about=db.execute('MATCH(c:Conversation)-[r:ABOUT]->(t:TaskIntent) RETURN t.id AS id,r.intent_verified AS verified')
    raw['chat_messages'].insert(1,{'sender':'human','text':'New context after the original prompt.'})
    raw['chat_messages'].append({'sender':'human','text':'Add installation instructions.'})
    path.write_text(json.dumps([raw]));ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        retained=db.execute('MATCH(t:Turn) WHERE t.followup_kind IS NOT NULL RETURN t.followup_kind AS kind,t.label_source AS source,t.is_correction AS correction ORDER BY t.position')
        assert retained==[{k:v for k,v in t.items() if k!='id'} for t in before]
        assert db.execute('MATCH(c:Conversation)-[r:ABOUT]->(t:TaskIntent) RETURN t.id AS id,r.intent_verified AS verified')==about


def test_explicit_enrichment_clears_offline_stale_marker(tmp_path):
    raw=fixture();path=tmp_path/'export.json';path.write_text(json.dumps([raw]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder());enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    raw['chat_messages'].append({'sender':'human','text':'Add examples.'});path.write_text(json.dumps([raw]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:assert db.execute('MATCH(c:Conversation) RETURN c.analysis_stale AS stale')==[{'stale':True}]
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:assert db.execute('MATCH(c:Conversation) RETURN coalesce(c.analysis_stale,false) AS stale')==[{'stale':False}]


def test_append_preserves_repeated_legacy_turn_labels(tmp_path):
    raw=fixture();raw['chat_messages'].append(dict(raw['chat_messages'][-1]));path=tmp_path/'export.json';path.write_text(json.dumps([raw]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder());enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    raw['chat_messages'].append({'sender':'human','text':'Another followup.'});path.write_text(json.dumps([raw]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:assert db.execute('MATCH(t:Turn) WHERE t.followup_kind IS NOT NULL RETURN count(t) AS n')==[{'n':3}]


def test_initial_prompt_change_keeps_provenance_not_current_verification(tmp_path):
    raw=fixture();path=tmp_path/'export.json';path.write_text(json.dumps([raw]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder());enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    raw['chat_messages'][0]={'sender':'human','text':'Plan a travel itinerary.'};path.write_text(json.dumps([raw]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        assert db.execute('MATCH(c:Conversation)-[r:ABOUT]->() RETURN c.intent_stale AS stale,r.intent_verified AS verified,r.previously_verified AS previous')==[{'stale':True,'verified':False,'previous':True}]
    # Enriching an unrelated selection must not cluster this stale intent.
    enrich(store,selected_ids=set(),embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:
        assert db.execute('MATCH(c:Conversation)-[r:ABOUT]->() WHERE r.intent_verified=true RETURN count(r) AS n')==[{'n':0}]
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:
        assert db.execute('MATCH(c:Conversation)-[r:ABOUT]->() RETURN c.intent_stale AS stale,r.intent_verified AS verified')==[{'stale':False,'verified':True}]


def test_interrupted_rebuild_resumes_on_identical_import(tmp_path,monkeypatch):
    import pa.ingest as module
    raw=fixture();path=tmp_path/'export.json';path.write_text(json.dumps([raw]));store=tmp_path/'store'
    original=module.rebuild_similarity
    def stop(db):raise RuntimeError('interrupted')
    monkeypatch.setattr(module,'rebuild_similarity',stop)
    with pytest.raises(RuntimeError,match='interrupted'):ingest([path],store,offline=True,embedder=TinyEmbedder())
    monkeypatch.setattr(module,'rebuild_similarity',original)
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        assert db.execute('MATCH(t:SearchTurn) RETURN count(t) AS n')==[{'n':2}]
        assert db.execute('MATCH()-[r:NEXT]->() RETURN count(r) AS n')==[{'n':1}]
        assert db.execute('MATCH(c:Conversation) WHERE c.rebuild_pending=true RETURN count(c) AS n')==[{'n':0}]


def test_removed_corrections_remove_correction_loop(tmp_path):
    raw=fixture();path=tmp_path/'export.json';path.write_text(json.dumps([raw]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder());enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    raw['chat_messages']=raw['chat_messages'][:2];path.write_text(json.dumps([raw]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        row=db.execute('MATCH(c:Conversation) RETURN c.corrections AS n,c.patterns AS patterns')[0]
        assert row['n']==0 and 'correction-loop' not in row['patterns']
        assert db.execute('MATCH(:Conversation)-[r:USES_PATTERN]->(:Pattern {id:"correction-loop"}) RETURN count(r) AS n')==[{'n':0}]


def test_selective_enrichment_and_later_import_preserve_historical_task(tmp_path):
    class IntentAnalyst(TinyAnalyst):
        def analyze(self,c):
            result=super().analyze(c)
            result['analysis']['intent']='plan travel itineraries' if 'travel' in c['prompt'] else 'optimize PostgreSQL query performance'
            return result
    raw=[fixture('early'),fixture('late','2025-01-01T00:00:00Z')]
    path=tmp_path/'export.json';path.write_text(json.dumps(raw));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    enrich(store,embedder=TinyEmbedder(),analyst=IntentAnalyst())
    with Store(store) as db:
        historical=db.execute('MATCH(c:Conversation {id:"late"})-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id,t.label AS label')[0]
    for c in raw:c['chat_messages'][0]={'sender':'human','text':'Plan travel.'}
    path.write_text(json.dumps(raw));ingest([path],store,offline=True,embedder=TinyEmbedder())
    enrich(store,selected_ids={'early'},embedder=TinyEmbedder(),analyst=IntentAnalyst())
    with Store(store) as db:
        assert db.execute('MATCH(c:Conversation {id:"late"})-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id,t.label AS label')==[historical]
    path.write_text(json.dumps([fixture('unrelated','2026-01-01T00:00:00Z')]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:
        assert db.execute('MATCH(c:Conversation {id:"late"})-[r:ABOUT]->(t:TaskIntent) RETURN t.id AS id,t.label AS label,r.previously_verified AS previous')==[{**historical,'previous':True}]


def test_empty_selection_preserves_profile_with_only_stale_intents(tmp_path,monkeypatch):
    raw=fixture();path=tmp_path/'export.json';path.write_text(json.dumps([raw]));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder());enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    raw['chat_messages'][0]={'sender':'human','text':'Plan travel.'}
    path.write_text(json.dumps([raw]));ingest([path],store,offline=True,embedder=TinyEmbedder())
    with Store(store) as db:before=snapshot(db)
    monkeypatch.setattr('pa.ingest.provider_key',lambda offline:None)
    result=ingest([path],store,since='2030-01-01',offline=False,embedder=TinyEmbedder())
    assert result['processed']==0
    with Store(store) as db:assert snapshot(db)==before


def test_unchanged_retry_pair_keeps_task_id_after_sibling_becomes_stale(tmp_path):
    raw=[fixture('a'),fixture('b','2025-01-01T00:00:00Z'),fixture('c','2026-01-01T00:00:00Z')]
    path=tmp_path/'export.json';path.write_text(json.dumps(raw));store=tmp_path/'store'
    ingest([path],store,offline=True,embedder=TinyEmbedder());enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:
        before=db.execute('MATCH(c:Conversation {id:"a"})-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id')
    raw[-1]['chat_messages'][0]={'sender':'human','text':'Plan travel.'}
    path.write_text(json.dumps(raw));ingest([path],store,offline=True,embedder=TinyEmbedder())
    enrich(store,selected_ids={'a','b'},embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(store) as db:
        assert db.execute('MATCH(c:Conversation {id:"a"})-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id')==before
        assert db.execute('MATCH(c:Conversation {id:"b"})-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id')==before
