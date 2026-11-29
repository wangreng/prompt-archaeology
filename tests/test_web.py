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
