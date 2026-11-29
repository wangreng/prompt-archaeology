from pa.store import Store
from pa.ingest import rebuild_edges


def seed(db):
    db.execute('CREATE(t:TaskIntent {id:"task",label:"repeat task",verified:true})')
    for identifier,date,turns,corrections in [('a','2025-05-01T00:00:00Z',19,6),('b','2025-05-01T00:25:00Z',1,0),('c','2025-06-01T00:00:00Z',2,1)]:
        props={'id':identifier,'prompt':'Same request','created_at':date,'model':'unknown','turns':turns,'corrections':corrections,'patterns':[], 'embedding':[1.,0.],'intent_embedding':[1.,0.]}
        db.execute('CREATE(c:Conversation) SET c += $props',{'props':props})
        db.execute('MATCH(c:Conversation {id:$id}),(t:TaskIntent) CREATE(c)-[:ABOUT {intent_verified:true}]->(t)',{'id':identifier})
        db.execute('MATCH(c:Conversation {id:$id}) CREATE(c)-[:CONTAINS]->(:Turn {id:$tid,text:"That answer contradicts itself",position:1,followup_kind:"correction"})',{'id':identifier,'tid':identifier+':1'})
    db.execute('MATCH(a:Conversation {id:"b"}),(b:Conversation {id:"a"}) CREATE(a)-[:EVOLVED_FROM]->(b)')


def test_refresh_splits_relations_and_uses_inferred_era_nodes(tmp_path):
    with Store(tmp_path/'graph') as db:
        seed(db);assert rebuild_edges(db)==2
        assert db.execute('MATCH()-[r:EVOLVED_FROM]->() RETURN count(r) AS n')[0]['n']==0
        retry=db.execute('MATCH(a)-[r:RETRIED_AS]->(b) RETURN a.id AS a,b.id AS b,r.gap_minutes AS gap,r.turns_delta AS turns,r.corrections_delta AS corrections')[0]
        assert retry=={'a':'a','b':'b','gap':25.,'turns':-18,'corrections':-6}
        revisit=db.execute('MATCH(a)-[r:REVISITED_AS]->(b) RETURN a.id AS a,b.id AS b,r.inferred_era_from AS older,r.inferred_era_to AS newer')[0]
        assert revisit['a']=='b' and revisit['b']=='c'
        assert revisit['older']!=revisit['newer']
        assert db.execute('MATCH(c:Conversation)-[:DURING_ERA]->(e:ModelEra) WHERE e.inferred=true RETURN count(c) AS n')[0]['n']==3
        assert db.execute('MATCH(t:Turn) WHERE t.is_correction=true RETURN count(t) AS n')[0]['n']==3
        assert rebuild_edges(db)==2


def test_multi_hop_queries_follow_verified_intents_and_corrections(tmp_path):
    from pa.query import run_query
    with Store(tmp_path/'graph') as db:
        seed(db);rebuild_edges(db)
        assert run_query(db,'retries')[0]['turns_delta']==-18
        assert run_query(db,'revisits')[0]['eras_inferred'] is True
        assert run_query(db,'corrections')[0]['correction_phrase']=='That answer contradicts itself'
        assert run_query(db,'retries','absent')==[]
        db.execute('MATCH()-[r:RETRIED_AS]->() SET r.intent_verified=false')
        assert run_query(db,'retries')==[] and run_query(db,'corrections')==[]


def test_retry_boundary_overlap_and_activity_basis(tmp_path):
    with Store(tmp_path/'graph') as db:
        seed(db)
        db.execute('MATCH(c:Conversation {id:"b"}) SET c.last_activity_at="2025-05-31T00:00:00Z"')
        rebuild_edges(db)
        rows=db.execute('MATCH(a:Conversation {id:"b"})-[r:RETRIED_AS]->() RETURN r.gap_minutes AS gap,r.gap_basis AS basis')
        assert rows==[{'gap':1440.,'basis':'last activity'}]
        db.execute('MATCH(c:Conversation {id:"b"}) SET c.last_activity_at="2025-05-30T23:59:59Z"')
        rebuild_edges(db)
        assert db.execute('MATCH(:Conversation {id:"b"})-[:REVISITED_AS]->() RETURN count(*) AS n')[0]['n']==1
        db.execute('MATCH(c:Conversation {id:"b"}) SET c.last_activity_at="2025-06-02T00:00:00Z"')
        assert rebuild_edges(db)==1
        assert db.execute('MATCH(:Conversation {id:"b"})-[:RETRIED_AS|REVISITED_AS]->() RETURN count(*) AS n')[0]['n']==0
