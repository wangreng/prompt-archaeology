import json
from pa.ingest import ingest
from pa.store import Store
from pa.query import run_query
from pa.web import create_app
from test_ingest import fixture, TinyEmbedder, TinyAnalyst


def make_store(tmp_path):
    first=fixture('first','2024-01-01T00:00:00Z')
    last=fixture('last','2025-01-01T00:00:00Z')
    first['model']='claude-old'
    last['model']='claude-new'
    last['chat_messages']=last['chat_messages'][:2]
    p=tmp_path/'export.json'
    p.write_text(json.dumps([last,first]))
    store=tmp_path/'graph'
    ingest([p],store,offline=True,embedder=TinyEmbedder())
    from pa.enrich import enrich
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    return store


def test_canned_queries_use_graph_edges(tmp_path):
    with Store(make_store(tmp_path)) as db:
        assert run_query(db,'attribution')==[{'verdict':'model got better','pairs':1}]
        assert run_query(db,'evolution')[0]['turns_delta']==-1
        assert run_query(db,'evolution','does-not-exist')==[]
        assert any(r['pattern']=='one-liner' for r in run_query(db,'patterns'))


def test_task_comparison_and_query_api(tmp_path):
    client=create_app(make_store(tmp_path)).test_client()
    response=client.get('/')
    assert response.status_code==200
    assert b'Summarize the release.' in response.data
    assert b'Model got better' in response.data
    assert b'claude-old' in response.data and b'claude-new' in response.data
    assert response.headers['Cache-Control']=='no-store'
    for name in ('evolution','attribution','patterns'):
        assert client.get('/api/query/'+name).json['rows']
    assert client.get('/api/query/arbitrary').status_code==404
    assert client.get('/?task=absent').status_code==404


def test_empty_store_and_html_escaping(tmp_path):
    store=tmp_path/'empty'
    with Store(store):
        pass
    client=create_app(store).test_client()
    assert b'No conversations yet' in client.get('/').data
    path=tmp_path/'export.json'
    raw=fixture()
    raw['chat_messages'][0]['content'][0]['text']='<script>alert(1)</script>'
    path.write_text(json.dumps([raw]))
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    html=client.get('/').data
    assert b'<script>alert(1)</script>' not in html
    assert b'&lt;script&gt;' in html
    assert b'At least two conversations' in html


def test_rejects_nonlocal_host_headers(tmp_path):
    client=create_app(make_store(tmp_path)).test_client()
    assert client.get('/',headers={'Host':'attacker.example'}).status_code==400
    assert client.get('/api/query/attribution',headers={'Host':'attacker.example'}).status_code==400
    assert client.get('/',headers={'Host':'127.0.0.1:8000'}).status_code==200


def test_inferred_explanation_and_unverified_elapsed_time(tmp_path):
    store=make_store(tmp_path)
    with Store(store) as db:
        db.execute('MATCH(c:Conversation) SET c.model="unknown"')
    client=create_app(store).test_client()
    html=client.get('/').data
    assert b'Dates fall in different inferred release eras' in html
    assert b'Model changed,' not in html
    with Store(store) as db:
        db.execute('MATCH(t:TaskIntent) SET t.verified=false')
    html=client.get('/').data
    assert b'366 days apart' in html
    assert b'needs LLM intent verification' in html


def test_legacy_unverified_edges_are_excluded_read_only(tmp_path):
    store=make_store(tmp_path)
    with Store(store) as db:
        db.execute('MATCH()-[e:EVOLVED_FROM]->() REMOVE e.intent_verified')
    with Store(store,read_only=True) as db:
        assert run_query(db,'evolution')==[]
        assert run_query(db,'attribution')==[]
    assert create_app(store).test_client().get('/api/query/attribution').json['rows']==[]


def test_relationship_graph_reads_selected_task_and_filters_legacy_edges(tmp_path):
    store=make_store(tmp_path)
    with Store(store) as db:
        task=db.execute('MATCH(t:TaskIntent) RETURN t.id AS id')[0]['id']
    client=create_app(store).test_client()
    response=client.get('/api/graph?task='+task)
    assert response.status_code==200
    rows=response.json['rows']
    assert len([r for r in rows if r['kind']=='conversation'])==2
    assert len([r for r in rows if r['kind']=='evolution'])==1
    assert any(r['kind']=='similarity' for r in rows)
    assert any(r['kind']=='pattern' for r in rows)
    assert any(r['kind']=='uses_pattern' for r in rows)
    assert client.get('/api/graph?task=absent').status_code==404
    with Store(store) as db:
        db.execute('MATCH()-[e:EVOLVED_FROM]->() REMOVE e.intent_verified')
    assert not any(r['kind']=='evolution' for r in client.get('/api/graph?task='+task).json['rows'])


def test_default_prefers_changed_verified_chain_and_collapses_singletons(tmp_path):
    store=make_store(tmp_path)
    with Store(store) as db:
        db.execute('CREATE(t:TaskIntent {id:"unmatched",label:"A lone task"})')
        db.execute('CREATE(c:Conversation {id:"lone",prompt:"Unrelated",created_at:"2026-01-01",model:"unknown",turns:1,corrections:0,patterns:[],embedding:[1.0,0.0]})')
        db.execute('MATCH(c:Conversation {id:"lone"}),(t:TaskIntent {id:"unmatched"}) CREATE(c)-[:ABOUT]->(t)')
    client=create_app(store).test_client()
    html=client.get('/').data
    assert b'Model got better' in html
    assert b'<details class="unmatched" >' in html
    assert b'A lone task' in html
    assert b'Unrelated' not in html
    selected=client.get('/?task=unmatched')
    assert b'<details class="unmatched" open>' in selected.data
    assert b'Unrelated' in selected.data
    with Store(store) as db:
        task=db.execute('MATCH(t:TaskIntent) WHERE t.id<>"unmatched" RETURN t.id AS id')[0]['id']
        db.execute('MATCH(c:Conversation {id:"first"}),(o:Conversation {id:"lone"}) CREATE(c)-[:EVOLVED_FROM {intent_verified:true}]->(o)')
    graph=client.get('/api/graph?task='+task).json['rows']
    assert not any(r['id']=='lone' or r['target']=='lone' for r in graph)
    assert len(client.get('/api/query/evolution?task='+task).json['rows'])==1
    assert client.get('/api/query/attribution').json['rows']==[{'verdict':'model got better','pairs':1}]


def test_latest_restart_overrides_long_range_endpoint_improvement(tmp_path):
    from pa.enrich import enrich
    from test_ingest import TinyAnalyst
    a=fixture('first','2024-01-01T00:00:00Z');a['model']='old'
    b=fixture('difficult','2025-01-01T00:00:00Z');b['model']='old'
    b['chat_messages'] += [{'sender':'human','text':'No, still wrong.'} for _ in range(6)]
    c=fixture('restart','2025-01-01T12:00:00Z');c['model']='new';c['chat_messages']=c['chat_messages'][:2]
    path=tmp_path/'input.json';path.write_text(json.dumps([a,b,c]));store=tmp_path/'graph'
    ingest([path],store,offline=True,embedder=TinyEmbedder())
    enrich(store,analyst=TinyAnalyst(),embedder=TinyEmbedder())
    html=create_app(store).test_client().get('/').data
    assert b'Restarted chat' in html
    assert b'Model got better' not in html


def test_stale_verdicts_are_hidden_until_keyless_refresh(tmp_path,monkeypatch):
    from pa.cli import main
    store=make_store(tmp_path)
    with Store(store) as db:
        db.execute('MATCH()-[e:EVOLVED_FROM]->() REMOVE e.verdict_version')
    client=create_app(store).test_client()
    assert client.get('/api/query/attribution').json['rows']==[]
    assert b'pa refresh' in client.get('/').data
    monkeypatch.setenv('PA_LLM_KEY_FILE','/nonexistent')
    monkeypatch.delenv('PA_LLM_API_KEY',raising=False)
    monkeypatch.setattr('sys.argv',['pa','refresh','--store',str(store)])
    main()
    assert client.get('/api/query/attribution').json['rows']==[{'verdict':'model got better','pairs':1}]
    assert b'pa refresh' not in client.get('/').data
