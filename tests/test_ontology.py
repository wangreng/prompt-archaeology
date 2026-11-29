from pathlib import Path
import pytest
from pa.store import Store
from pa.ontology import ensure_schema, materialize_lexical, migrate
from pa.profile import build_profile


def seed(db, n=3):
    db.execute('CREATE(t:TaskIntent {id:"task",label:"parser tests",embedding:[1.0,0.0]})')
    for i in range(n):
        db.execute('CREATE(c:Conversation {id:$id,created_at:$date,prompt:"parser",turns:2,corrections:1,patterns:["one-liner"]}) WITH c MATCH(t:TaskIntent) CREATE(c)-[:ABOUT]->(t)',{'id':str(i),'date':f'2026-01-0{i+1}T00:00:00Z'})
        for j in range(2):
            db.execute('MATCH(c:Conversation {id:$c}) CREATE(c)-[:CONTAINS]->(:Turn {id:$id,position:$pos,text:"parser",is_correction:$correction})',{'c':str(i),'id':f'{i}:{j}','pos':j,'correction':bool(j)})
    db.execute('MATCH(a:Turn {id:"0:0"}),(b:Turn {id:"1:0"}) CREATE(a)-[:SIMILAR_TO {score:0.95}]->(b)')


def test_uniqueness_is_enforced(tmp_path):
    with Store(tmp_path/'s') as db:
        ensure_schema(db)
        db.execute('CREATE(:Conversation {id:"same"})')
        with pytest.raises(Exception):db.execute('CREATE(:Conversation {id:"same"})')
        assert db.execute('MATCH(:Conversation) RETURN count(*) AS n')[0]['n']==1


def test_lexical_chains_and_deterministic_components(tmp_path):
    with Store(tmp_path/'s') as db:
        seed(db);materialize_lexical(db)
        assert db.execute('MATCH(a:Turn)-[:NEXT]->(b:Turn) RETURN a.id AS a,b.id AS b ORDER BY a.id')==[{'a':'0:0','b':'0:1'},{'a':'1:0','b':'1:1'},{'a':'2:0','b':'2:1'}]
        first=db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.community_id AS community ORDER BY id')
        assert first[0]['community']==first[1]['community']!=first[2]['community']
        materialize_lexical(db)
        assert db.execute('MATCH(c:Conversation) RETURN c.id AS id,c.community_id AS community ORDER BY id')==first
        assert db.execute('MATCH()-[:NEXT]->() RETURN count(*) AS n')[0]['n']==3


def test_taxonomy_habit_gate_and_grounding(tmp_path):
    with Store(tmp_path/'s') as db:
        seed(db,2);p=build_profile(db,'UTC')
        assert db.execute('MATCH(:Habit) RETURN count(*) AS n')[0]['n']==0
        assert db.execute('MATCH(:Conversation)-[:ABOUT]->(:Topic) RETURN count(*) AS n')[0]['n']==0
        assert db.execute('MATCH(:TaskIntent)-[:IN_TOPIC]->(:Topic) RETURN count(*) AS n')[0]['n']==1
        db.execute('CREATE(c:Conversation {id:"third",created_at:"2026-01-03T00:00:00Z",prompt:"parser",turns:2,corrections:0,patterns:["one-liner"]}) WITH c MATCH(t:TaskIntent) CREATE(c)-[:ABOUT]->(t)')
        p=build_profile(db,'UTC')
        assert p['recurring_patterns']==[{'name':'one-liner','evidence_count':3}]
        assert db.execute('MATCH(h:Habit {name:"followup_mix"})-[:EVIDENCED_BY]->(c:Conversation) RETURN count(DISTINCT c.id) AS n')[0]['n']==3
        assert db.execute('MATCH(:Profile)-[r:FOCUSES_ON]->(:Topic) RETURN r.share AS share')[0]['share']==1.
        assert db.execute('MATCH(h:Habit) RETURN min(h.evidence_count) AS n')[0]['n']>=3
        build_profile(db,'UTC')
        assert db.execute('MATCH(:TaskIntent)-[:IN_TOPIC]->(:Topic) RETURN count(*) AS n')[0]['n']==1


def test_ontology_preview_roundtrip(tmp_path,monkeypatch):
    monkeypatch.setenv('RELATE_PREVIEW','ontology')
    doc=(Path(__file__).parents[1]/'docs/ontology.yaml').read_text()
    with Store(tmp_path/'s') as db:
        db.execute('CALL db.ontology.set($doc)',{'doc':doc})
        result=db.execute('CALL db.ontology.get()')[0]['ontology']
        assert 'IN_TOPIC' in result and 'EVIDENCED_BY' in result

def test_existing_plain_index_upgrades_to_constraint(tmp_path):
    with Store(tmp_path/'s') as db:
        db.execute('CREATE INDEX conversation_id FOR (c:Conversation) ON (c.id)')
        db.execute('CREATE(:Conversation {id:"old"})')
        ensure_schema(db)
        ensure_schema(db)
        with pytest.raises(Exception):db.execute('CREATE(:Conversation {id:"old"})')

def test_migration_rebuilds_historical_local_similarity(tmp_path):
    path=tmp_path/'s'
    with Store(path) as db:
        for cid in ('old-local-a','old-local-b'):
            db.execute('CREATE(c:Conversation:Session {id:$id,created_at:"2026-01-01T00:00:00Z",prompt:"parser",turns:1,corrections:0,patterns:[],embedding:$v}) CREATE(c)-[:CONTAINS]->(:Turn {id:$turn,position:0,text:"parser",embedding:$v})',{'id':cid,'turn':cid+':byte:100','v':[1.]+[0.]*383})
    migrate(path)
    with Store(path) as db:
        assert db.execute('MATCH()-[:SIMILAR_TO]->() RETURN count(*) AS n')[0]['n']==2
        assert db.execute('MATCH(c:Conversation) RETURN count(DISTINCT c.community_id) AS n')[0]['n']==1


def test_automatic_rebuilds_preserve_profile_timezone(tmp_path):
    from test_web import make_store
    from test_ingest import TinyEmbedder,TinyAnalyst
    from pa.ingest import ingest
    from pa.enrich import enrich
    from pa.profile import load_profile
    path=make_store(tmp_path)
    with Store(path) as db:build_profile(db,'America/New_York')
    ingest([tmp_path/'export.json'],path,offline=True,embedder=TinyEmbedder())
    with Store(path) as db:assert load_profile(db)['timezone']=='America/New_York'
    enrich(path,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    with Store(path) as db:assert load_profile(db)['timezone']=='America/New_York'


def test_breakdown_highlight_requires_three_breakdowns(tmp_path):
    from pa.profile import profile_view
    with Store(tmp_path/'s') as db:
        seed(db,3)
        db.execute('MATCH(c:Conversation {id:"0"}) SET c.turns=8')
        p=build_profile(db,'UTC')
        assert profile_view(p)['break_topics']==[]
        db.execute('MATCH(c:Conversation) SET c.turns=8')
        p=build_profile(db,'UTC')
        assert profile_view(p)['break_topics'][0]['broken_count']==3
