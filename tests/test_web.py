import json
from pa.ingest import ingest,rebuild_edges
from pa.enrich import enrich
from pa.store import Store
from pa.query import run_query
from pa.web import create_app
from test_ingest import fixture,TinyEmbedder,TinyAnalyst


def make_store(tmp_path):
    first=fixture('first','2024-01-01T00:00:00Z');first['model']='claude-old'
    last=fixture('last','2025-01-01T00:00:00Z');last['model']='claude-new';last['chat_messages']=last['chat_messages'][:2]
    p=tmp_path/'export.json';p.write_text(json.dumps([last,first]));store=tmp_path/'graph'
    ingest([p],store,offline=True,embedder=TinyEmbedder())
    enrich(store,embedder=TinyEmbedder(),analyst=TinyAnalyst())
    return store


def test_revisit_comparison_and_query_api(tmp_path):
    client=create_app(make_store(tmp_path)).test_client();response=client.get('/')
    assert response.status_code==200
    assert b'Dig up your chat history. Put it to work.' in response.data
    assert b'Your AI chat history, as local memory any agent can use.' in response.data
    assert b'Summarize the release.' in response.data and b'Back-and-forth went down' in response.data
    assert b'No verified retry' in response.data
    assert response.headers['Cache-Control']=='no-store'
    assert client.get('/api/query/revisits').json['rows'][0]['turns_delta']==-1
    for name in ('retries','revisits','corrections'):assert client.get('/api/query/'+name).status_code==200
    assert client.get('/api/query/arbitrary').status_code==404
    assert client.get('/?task=absent').status_code==404


def test_empty_singleton_escaping_and_host_guard(tmp_path):
    store=tmp_path/'empty'
    with Store(store):pass
    client=create_app(store).test_client();assert b'No conversations yet' in client.get('/').data
    raw=fixture();raw['chat_messages'][0]['content'][0]['text']='<script>alert(1)</script>'
    p=tmp_path/'export.json';p.write_text(json.dumps([raw]));ingest([p],store,offline=True,embedder=TinyEmbedder())
    html=client.get('/').data
    assert b'<script>alert(1)</script>' not in html and b'&lt;script&gt;' in html
    assert b'No verified retry' in html
    assert client.get('/',headers={'Host':'attacker.example'}).status_code==400


def test_graph_and_queries_exclude_unverified_and_cross_task_edges(tmp_path):
    store=make_store(tmp_path)
    with Store(store) as db:
        task=db.execute('MATCH(t:TaskIntent) RETURN t.id AS id')[0]['id']
        db.execute('CREATE(c:Conversation {id:"outsider"})')
        db.execute('MATCH(a:Conversation {id:"last"}),(b:Conversation {id:"outsider"}) CREATE(a)-[:REVISITED_AS {schema_version:3,intent_verified:true}]->(b)')
    client=create_app(store).test_client();rows=client.get('/api/graph?task='+task).json['rows']
    assert len([r for r in rows if r['kind']=='conversation'])==2
    assert len([r for r in rows if r['kind']=='revisit'])==1
    assert any(r['kind']=='similarity' for r in rows) and any(r['kind']=='pattern' for r in rows)
    assert len(client.get('/api/query/revisits').json['rows'])==1
    with Store(store) as db:db.execute('MATCH()-[r:REVISITED_AS]->() REMOVE r.intent_verified')
    assert client.get('/api/query/revisits').json['rows']==[]
    assert not any(r['kind']=='revisit' for r in client.get('/api/graph?task='+task).json['rows'])
    assert client.get('/api/graph?task=absent').status_code==404


def test_retry_panel_uses_adjacent_pair_not_distant_endpoints(tmp_path):
    a=fixture('first','2024-01-01T00:00:00Z')
    b=fixture('difficult','2025-01-01T00:00:00Z');b['chat_messages'] += [{'sender':'human','text':'No, still wrong.'} for _ in range(6)]
    c=fixture('retry','2025-01-01T12:00:00Z');c['chat_messages']=c['chat_messages'][:2]
    p=tmp_path/'export.json';p.write_text(json.dumps([a,b,c]));store=tmp_path/'graph'
    ingest([p],store,offline=True,embedder=TinyEmbedder());enrich(store,analyst=TinyAnalyst(),embedder=TinyEmbedder())
    html=create_app(store).test_client().get('/').data
    assert b'Before the retry' in html and b'-7 user turns' in html
    assert b'Model got better' not in html and b'(inferred)' in html
    assert b'data-pair-kind="revisit"' in html


def test_legacy_migration_is_local_and_announced(tmp_path,monkeypatch):
    from pa.cli import main
    store=make_store(tmp_path)
    with Store(store) as db:
        db.execute('MATCH()-[r:REVISITED_AS]->() DELETE r')
        db.execute('MATCH(a:Conversation {id:"last"}),(b:Conversation {id:"first"}) CREATE(a)-[:EVOLVED_FROM]->(b)')
    client=create_app(store).test_client();assert b'pa refresh' in client.get('/').data
    monkeypatch.setattr('sys.argv',['pa','refresh','--store',str(store)]);main()
    assert b'pa refresh' not in client.get('/').data
    assert len(client.get('/api/query/revisits').json['rows'])==1


def test_ia_routes_navigation_redirects_and_crosslinks(tmp_path):
    from pathlib import Path
    client=create_app(Path(__file__).resolve().parents[1]/'demo/store').test_client()
    home=client.get('/').text
    assert '/#your-profile' not in home and '/#personal-bench' not in home
    for href in ('href="/"', 'href="/wiki"', 'href="/ontology"', 'href="/lineage"', 'href="/bench"'):
        assert href in home
    # /profile redirects cleanly to the unified Profile overview inside Wiki.
    redir=client.get('/profile')
    assert redir.status_code==302 and redir.headers['Location'].endswith('/wiki?page=profile')
    # Wiki default page unifies visual profile charts + compiled period observations.
    wiki=client.get('/wiki').text
    assert 'id="your-profile"' in wiki and 'Compiled period observations' in wiki
    assert wiki.index('Overview') < wiki.index('City itinerary')
    # Bench is a dedicated first-class page with active nav and lineage cross-link.
    bench=client.get('/bench').text
    assert 'aria-current="page">Bench</a>' in bench
    assert 'Trace provenance in Lineage' in bench
    # Ontology and Lineage cross-link each other; Fact entities expose lineage_url.
    assert '/lineage?dataset=store' in client.get('/ontology').text
    assert '/ontology?dataset=store' in client.get('/lineage').text
    facts=client.get('/api/ontology?level=search&q=checkout').json['nodes']
    assert any(n.get('kind')=='Fact' and n.get('lineage_url','').startswith('/lineage?fact=') for n in facts)
    # Conversation reader adapts its back link to caller context.
    assert '← Personal bench' in client.get('/conversation/synthetic-checkout-a?ref=bench').text
    assert '← Self-wiki' in client.get('/conversation/synthetic-checkout-a?ref=wiki').text
    assert '← Fieldbook' in client.get('/conversation/synthetic-checkout-a').text
