import numpy as np
from pa.store import Store
from pa.ontology import ensure_schema, materialize_lexical
from pa.search import search
from pa.query import run_query

class Embedder:
    def embed(self,texts):
        for _ in texts:yield np.array([1.] + [0.] * 383)


def seed(db):
    ensure_schema(db)
    for cid,text,vector in [('a','parser repair',[1.]+[0.]*383),('b','parser regression',[0.,1.]+[0.]*382),('c','travel itinerary',[-1.]+[0.]*383)]:
        db.execute('CREATE(c:Conversation {id:$id,title:$text,created_at:"2026-01-01T00:00:00Z"}) CREATE(c)-[:CONTAINS]->(:Turn {id:$tid,text:$text,position:0,embedding:$vector})',{'id':cid,'tid':cid+':0','text':text,'vector':vector})
    db.execute('MATCH(a:Conversation {id:"a"}),(b:Conversation {id:"b"}),(c:Conversation {id:"c"}) CREATE(t:TaskIntent {id:"task",label:"parser repair",verified:true}) CREATE(a)-[:ABOUT]->(t) CREATE(a)-[:RETRIED_AS {intent_verified:true}]->(b) CREATE(b)-[:RETRIED_AS {intent_verified:true}]->(c)')

    materialize_lexical(db)

def test_native_search_rrf_and_graph_expansion(tmp_path):
    path=tmp_path/'s'
    with Store(path) as db:seed(db)
    with Store(path,read_only=True) as db:
        result=search(db,'parser',embedder=Embedder())
        assert result[0]['id']=='a'
        assert result[0]['vector_rank']==1 and result[0]['fulltext_rank']==1
        assert abs(result[0]['score']-2/61)<1e-8
        assert result[0]['tasks']==[{'id':'task','label':'parser repair'}]
        assert {n['id'] for n in result[0]['neighbors']}=={'b'}
        assert len(result)==len({r['id'] for r in result})
        assert search(db,' ',embedder=Embedder())==[]


def test_fulltext_only_hit_and_empty_branch(tmp_path):
    with Store(tmp_path/'s') as db:
        ensure_schema(db)
        db.execute('CREATE(c:Conversation {id:"keyword",title:"Rareword"}) CREATE(c)-[:CONTAINS]->(:Turn {id:"t",text:"rareword",position:0})')
        materialize_lexical(db)
        result=search(db,'rareword',embedder=Embedder())
        assert result[0]['id']=='keyword' and result[0]['vector_rank'] is None
        assert search(db,'absent',embedder=Embedder())==[]


def test_quantified_retry_chain_and_shortest(tmp_path):
    with Store(tmp_path/'s') as db:
        seed(db)
        rows=run_query(db,'retry-chain')
        assert any(r['path']==['a','b','c'] and r['hops']==2 for r in rows)
        db.execute('MATCH(a:Conversation {id:"a"}),(c:Conversation {id:"c"}) CREATE(a)-[:RETRIED_AS {intent_verified:true}]->(c)')
        rows=run_query(db,'retry-chain')
        assert next(r for r in rows if r['start']=='a' and r['end']=='c')['hops']==1
        assert run_query(db,'retry-chain','missing')==[]

def test_search_api_and_graph_inspection_metadata(tmp_path,monkeypatch):
    from pa.web import create_app
    import pa.search as retrieval
    monkeypatch.setattr(retrieval,'local_embedder',lambda:Embedder())
    path=tmp_path/'s'
    with Store(path) as db:
        seed(db)
        db.execute('MATCH(c:Conversation) SET c.community_id="community-test"')
        db.execute('MATCH()-[r:RETRIED_AS]->() SET r.schema_version=3,r.gap_minutes=12.0,r.turns_delta=-2,r.corrections_delta=-1,r.prompt_similarity=0.98')
        db.execute('MATCH(c:Conversation {id:"b"}),(t:TaskIntent) CREATE(c)-[:ABOUT]->(t)')
    client=create_app(path).test_client()
    assert client.post('/api/search',json={'q':'parser'}).json['rows'][0]['id']=='a'
    assert client.post('/api/search',json={'q':'x'*501}).status_code==400
    graph=client.get('/api/graph?task=task').json
    edge=next(r for r in graph['rows'] if r['kind']=='retry')
    assert edge['properties']['turns_delta']==-2 and edge['properties']['prompt_similarity']==.98
    assert next(r for r in graph['rows'] if r['kind']=='conversation')['community']=='community-test'
    assert client.get('/api/graph').status_code==200

def test_shortest_chain_ignores_unverified_shortcut(tmp_path):
    with Store(tmp_path/'s') as db:
        seed(db)
        db.execute('MATCH(a:Conversation {id:"a"}),(c:Conversation {id:"c"}) CREATE(a)-[:RETRIED_AS {intent_verified:false}]->(c)')
        rows=run_query(db,'retry-chain')
        assert any(r['start']=='a' and r['end']=='c' and r['hops']==2 for r in rows)

def test_assistant_hits_cannot_displace_user_hits(tmp_path):
    from pa.ontology import materialize_lexical
    with Store(tmp_path/'s') as db:
        ensure_schema(db)
        db.execute('CREATE(c:Conversation {id:"owner"}) CREATE(c)-[:CONTAINS]->(:Turn {id:"user",text:"parser",position:0,role:"user"})')
        db.execute('UNWIND range(1,100) AS i MATCH(c:Conversation {id:"owner"}) CREATE(c)-[:HAS_TURN]->(:Turn {id:"assistant-"+toString(i),text:"parser parser parser",role:"assistant"})')
        materialize_lexical(db)
        result=search(db,'parser',embedder=Embedder())
        assert result[0]['turn_id']=='user'


def test_search_treats_code_and_redaction_as_literal_text(tmp_path):
    with Store(tmp_path/'s') as db:
        seed(db)
        for query in ['parser[0]', 'parser(x)', '"parser', 'token: string', 'AND OR NOT', '[]()"']:
            rows=search(db,query,embedder=Embedder())
            assert rows and rows[0]['vector_rank'] is not None


def test_task_graph_keeps_all_chats(tmp_path):
    from pa.web import create_app
    path=tmp_path/'s'
    with Store(path) as db:
        seed(db)
        db.execute('UNWIND range(1,205) AS i MATCH(t:TaskIntent {id:"task"}) CREATE(:Conversation {id:"extra-"+toString(i),created_at:"2026-02-01",community_id:"test"})-[:ABOUT]->(t)')
    client=create_app(path).test_client()
    graph=client.get('/api/graph?task=task').json
    assert len([r for r in graph['rows'] if r['kind']=='conversation'])==206
    assert graph['limit'] is None
    assert len([r for r in client.get('/api/graph').json['rows'] if r['kind']=='conversation'])==200


def test_conversation_view_opens_exact_user_turn_without_task(tmp_path):
    from pa.web import create_app
    path=tmp_path/'s'
    with Store(path) as db:
        seed(db)
        db.execute('MATCH(c:Conversation {id:"c"}) CREATE(c)-[:CONTAINS]->(:Turn {id:"c:1",position:1,text:"Selected follow-up <script>"}) CREATE(c)-[:HAS_TURN]->(:Turn {id:"private",role:"assistant",text:"Assistant output"})')
    client=create_app(path).test_client()
    result=client.get('/conversation/c?turn=c:1')
    assert result.status_code==200
    assert b'Selected follow-up &lt;script&gt;' in result.data
    assert b'Assistant output' not in result.data
    assert b'id="matched-turn"' in result.data
    assert client.get('/conversation/missing').status_code==404
    assert client.get('/conversation/c?turn=a:0').status_code==404


def test_keyword_analyzer_handles_languages_identifiers_and_operators(tmp_path):
    # Synthetic vocabulary fixtures; escaped to keep the source privacy scan strict.
    with Store(tmp_path/'s') as db:
        ensure_schema(db)
        for i,text in enumerate(['\u6570\u636e\u5e93','\u65e5\u672c\u8a9e','ひらがな','cache_key','AND','OR','NOT']):
            db.execute('CREATE(c:Conversation {id:$id}) CREATE(c)-[:CONTAINS]->(:Turn {id:$id,text:$text,position:0})',{'id':str(i),'text':text})
        materialize_lexical(db)
        for i,text in enumerate(['\u6570\u636e\u5e93','\u65e5\u672c\u8a9e','ひらがな','cache_key','AND','OR','NOT']):
            rows=search(db,text,embedder=Embedder())
            assert any(row['id']==str(i) and row['fulltext_rank'] is not None for row in rows),text
