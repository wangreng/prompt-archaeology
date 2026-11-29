import pytest
from pa.store import Store
from pa.web import create_app
from pa.ontology_view import build_ontology, domain_groups


@pytest.fixture
def store(tmp_path):
    path=tmp_path/'store'
    with Store(path) as db:
        for i,(label,vector) in enumerate([('API reliability',[1.,0.,0.]),('Web development',[.9,.1,0.]),('Lesson planning',[0.,1.,0.]),('Study notes',[.1,.9,0.])]):
            db.execute('CREATE(t:Topic {id:$topic,label:$label}) CREATE(i:TaskIntent {id:$intent,label:$label,embedding:$vector}) CREATE(i)-[:IN_TOPIC]->(t) CREATE(c:Conversation {id:$cid,title:$label,created_at:"2025-01-01",source:"synthetic"}) CREATE(c)-[:ABOUT]->(i)',{'topic':f't{i}','intent':f'i{i}','cid':f'c{i}','label':label,'vector':vector})
        db.execute('MATCH(c:Conversation {id:"c0"}) SET c:Session CREATE(p:Pattern {id:"constraints"}) CREATE(c)-[:USES_PATTERN]->(p) CREATE(h:Habit {name:"revision"}) CREATE(h)-[:EVIDENCED_BY]->(c) CREATE(f:Fact {id:"f0",statement:"Evidence observation",active:true,page:"habits"}) CREATE(f)-[:EVIDENCED_BY]->(c) CREATE(w:WikiPage {slug:"habits"}) CREATE(w)-[:HAS_FACT]->(f)')
    return path


def test_domains_deterministic_and_semantic():
    topics=[{'id':str(i),'label':str(i),'vector':v} for i,v in enumerate([[1,0],[.99,.01],[0,1],[.01,.99]])]
    groups=domain_groups(topics)
    assert groups==domain_groups(list(reversed(topics)))
    assert sorted(sorted(g['topics']) for g in groups)==[['0','1'],['2','3']]


def test_all_levels_counts_and_leaf_provenance(store):
    with Store(store,read_only=True) as db:model=build_ontology(db)
    roots=model.view('domains')
    assert sum(n['count'] for n in roots['nodes'])==4
    domain=next(n for n in roots['nodes'] if 't0' in n['topics'])
    topics=model.view('subdomains',domain['id'])
    assert {n['id'] for n in topics['nodes']}=={'t0','t1'}
    types=model.view('types','t0')
    assert {n['kind'] for n in types['nodes']}=={'TaskIntent','Pattern','Habit'}
    for node in types['nodes']:
        assert node['count']==1
        leaves=model.view('entities',node['id'])['nodes']
        assert {n['kind'] for n in leaves}=={'Session','Fact'}
        assert all(n['count']==1 for n in leaves)


def test_invalid_vectors_are_explicitly_unclustered():
    topics=[{'id':'a','label':'Absent','vector':None},{'id':'b','label':'Invalid','vector':[float('nan'),0]},{'id':'c','label':'Zero','vector':[0,0]}]
    groups=domain_groups(topics)
    assert len(groups)==1 and groups[0]['label']=='Unclustered'
    assert groups[0]['topics']==['a','b','c']


def test_api_dataset_isolation_search_and_bad_ids(store):
    client=create_app(store).test_client()
    response=client.get('/api/ontology?level=domains')
    assert response.status_code==200 and response.headers['Cache-Control']=='no-store'
    assert response.json['dataset']=='store'
    assert client.get('/api/ontology?dataset=/etc&level=domains').status_code==400
    assert client.get('/api/ontology?level=types&id=missing').status_code==404
    assert client.get('/api/ontology?level=bogus').status_code==400
    assert client.get('/api/ontology?level=search&q=API').json['nodes']
    demo=client.get('/api/ontology?dataset=demo&level=search&q=API').json
    assert not any(n.get('source_id')=='c0' for n in demo['nodes'])
    page=client.get('/ontology/conversation/c0?dataset=store')
    assert page.status_code==200 and b'API reliability' in page.data
    assert client.get('/ontology/conversation/c0?dataset=demo').status_code==404


def test_empty_archive_and_unassigned_source(tmp_path):
    path=tmp_path/'empty'
    with Store(path) as db:
        assert build_ontology(db).view('domains')['nodes']==[]
        db.execute('CREATE(c:Session {id:"orphan",title:"Unassigned local task"})')
        model=build_ontology(db)
        assert model.view('domains')['nodes'][0]['label']=='Unclustered'
        assert model.view('search',q='Unassigned local')['nodes'][0]['kind']=='Session'


def test_fact_leaf_uses_versioned_evidence_and_wiki(store):
    import json
    with Store(store) as db:
        payload=json.dumps({'conversation':{'title':'Historical title','created_at':'2024-01-01'},'turns':[{'id':'old','text':'Retained old evidence','position':0}]})
        db.execute('MATCH(f:Fact {id:"f0"}) CREATE(e:WikiEvidence {id:"version",cid:"c0",payload:$payload}) CREATE(f)-[:EVIDENCE_VERSION]->(e)',{'payload':payload})
    client=create_app(store).test_client()
    fact=next(n for n in client.get('/api/ontology?level=search&q=Evidence').json['nodes'] if n['kind']=='Fact')
    assert 'fact=f0' in fact['conversation_url']
    page=client.get(fact['conversation_url'])
    assert b'Retained old evidence' in page.data and b'Historical title' in page.data
    assert fact['wiki_url']=='/wiki?page=habits#fact-f0'


def test_pagination_covers_all_entities(store):
    with Store(store) as db:
        for i in range(30):
            db.execute('MATCH(t:TaskIntent {id:"i0"}) CREATE(c:Conversation {id:$id,title:$id}) CREATE(c)-[:ABOUT]->(t)',{'id':f'extra-{i}'})
        model=build_ontology(db)
    kind=next(n for n in model.view('types','t0')['nodes'] if n['kind']=='TaskIntent')
    first=model.view('entities',kind['id']);second=model.view('entities',kind['id'],offset=24)
    assert first['total']==32 and len(first['nodes'])==24 and len(second['nodes'])==8
    assert not ({n['id'] for n in first['nodes']}&{n['id'] for n in second['nodes']})


def test_fact_counts_stay_within_selected_type_evidence(store):
    with Store(store) as db:
        db.execute('MATCH(f:Fact {id:"f0"}),(c:Conversation {id:"c1"}) CREATE(f)-[:EVIDENCED_BY]->(c)')
        model=build_ontology(db)
    kind=next(n for n in model.view('types','t0')['nodes'] if n['kind']=='TaskIntent')
    fact=next(n for n in model.view('entities',kind['id'])['nodes'] if n['kind']=='Fact')
    assert fact['count']==1 and fact['total_evidence_count']==2
    assert fact['evidence_ids']==['c0']


def test_graph_preserves_evidence_edge_direction(store):
    with Store(store,read_only=True) as db:model=build_ontology(db)
    source=next(n for n in model.entities.values() if n.get('source_id')=='c0')
    graph=model.view('graph',source['id'])
    habit=next(n for n in graph['nodes'] if n['kind']=='Habit')
    assert {'source':habit['id'],'target':source['id'],'label':'EVIDENCED_BY'} in graph['links']


def test_demo_wiki_link_keeps_demo_dataset(store):
    client=create_app(store).test_client()
    facts=client.get('/api/ontology?dataset=demo&level=search&q=Fact').json['nodes']
    assert facts and all(n['wiki_url'] for n in facts)
    page=client.get(facts[0]['wiki_url'])
    assert page.status_code==200 and b'dataset=demo' in page.data
    assert b'API reliability' not in page.data


def test_search_leaf_locates_its_actual_page(store):
    with Store(store) as db:
        for i in range(30):db.execute('MATCH(t:TaskIntent {id:"i0"}) CREATE(c:Conversation {id:$id,title:$id}) CREATE(c)-[:ABOUT]->(t)',{'id':f'extra-{i}'})
        model=build_ontology(db)
    found=model.view('search',q='extra-9')['nodes'][0]
    location=found['location']
    assert location['offset']==24
    page=model.view(location['level'],location['id'],offset=location['offset'])
    assert found['id'] in {n['id'] for n in page['nodes']}


def test_shared_graph_type_unions_sources_across_topics(store):
    with Store(store) as db:
        db.execute('MATCH(c:Conversation {id:"c1"}),(p:Pattern {id:"constraints"}),(f:Fact {id:"f0"}) CREATE(c)-[:USES_PATTERN]->(p) CREATE(f)-[:EVIDENCED_BY]->(c)')
        model=build_ontology(db)
    fact=next(n for n in model.entities.values() if n['kind']=='Fact')
    graph=model.view('graph',fact['id'])
    pattern=next(n for n in graph['nodes'] if n['kind']=='Pattern')
    sources={n['id'] for n in graph['nodes'] if n['kind'] in ('Conversation','Session')}
    assert {e['source'] for e in graph['links'] if e['target']==pattern['id']}==sources
