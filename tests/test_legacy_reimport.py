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
    raw['chat_messages'].insert(0,{'sender':'human','text':'New context before the original prompt.'})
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
