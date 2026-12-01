from pa.store import Store
from pa.web import create_app


def seed(path):
    with Store(path) as db:
        db.execute('CREATE(c:Conversation {id:"c1",title:"March evidence",created_at:"2024-03-04"}) CREATE(s:Session {id:"c2",title:"April evidence",created_at:"2024-04-05"}) CREATE(f:Fact {id:"old",statement:"Old claim",active:false}) CREATE(g:Fact {id:"new",statement:"Revised claim",active:true}) CREATE(f)-[:EVIDENCED_BY]->(c) CREATE(g)-[:EVIDENCED_BY]->(s) CREATE(f)-[:SUPERSEDED_BY]->(g) CREATE(b:BenchTask {id:"b1",title:"Replay task"}) CREATE(b)-[:DERIVED_FROM]->(s)')


def test_lineage_api_provenance_and_isolation(tmp_path):
    seed(tmp_path/'store')
    client=create_app(tmp_path/'store').test_client()
    response=client.get('/api/lineage')
    assert response.status_code==200
    assert response.headers['Cache-Control']=='no-store'
    data=response.json
    nodes={n['id']:n for n in data['nodes']}
    assert {n['stage'] for n in nodes.values()}=={0,1,2,3}
    assert nodes['fact:old']['status']=='superseded'
    assert any(e['source']=='fact:old' and e['target']=='fact:new' and e['kind']=='SUPERSEDED_BY' for e in data['edges'])
    assert any(e['source']=='fact:new' and e['target']=='bench:b1' and e['derived'] for e in data['edges'])
    assert not any(e['source']=='fact:old' and e['target']=='bench:b1' for e in data['edges'])
    assert any(e['source']=='source:c2' and e['target']=='bench:b1' and e['kind']=='DERIVED_FROM' and not e['derived'] for e in data['edges'])
    assert all(e['source'] in nodes and e['target'] in nodes for e in data['edges'])
    assert client.get('/api/lineage?dataset=/etc').status_code==400
    assert 'fact:old' not in {n['id'] for n in client.get('/api/lineage?dataset=demo').json['nodes']}
    assert client.get('/lineage').status_code==200


def test_retained_evidence_without_live_source(tmp_path):
    import json
    path=tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(f:Fact {id:"f",statement:"Retained claim"}) CREATE(e:WikiEvidence {id:"v",cid:"gone",payload:$payload}) CREATE(f)-[:EVIDENCE_VERSION]->(e)',{'payload':json.dumps({'conversation':{'title':'Saved source','created_at':'2024-05-01'},'turns':[]})})
    data=create_app(path).test_client().get('/api/lineage').json
    assert any(n['id']=='evidence:v' and n['retained'] for n in data['nodes'])
    assert any(e['source']=='evidence:v' and e['target']=='observation:f' for e in data['edges'])


def test_demo_lineage_history_reaches_bench():
    from pathlib import Path
    path=Path(__file__).resolve().parents[1]/'demo/store'
    data=create_app(path).test_client().get('/api/lineage').json
    edges=data['edges']
    assert any(e['source']=='fact:synthetic-checkout-old' and e['target']=='fact:synthetic-checkout-current' and e['kind']=='SUPERSEDED_BY' for e in edges)
    assert any(e['source']=='fact:synthetic-checkout-current' and e['target'].startswith('bench:') and e['kind']=='SHARED_SOURCE' for e in edges)


def test_versions_keep_their_own_metadata_and_source_link(tmp_path):
    import json
    path=tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(c:Conversation {id:"same",title:"Replacement",created_at:"2024-07-01"})')
        for fid,vid,title,day in [('old','v1','Original','2024-03-01'),('new','v2','Revision','2024-04-01')]:
            payload=json.dumps({'conversation':{'title':title,'created_at':day},'turns':[]})
            db.execute('MATCH(c:Conversation {id:"same"}) CREATE(f:Fact {id:$fid,statement:$title}) CREATE(e:WikiEvidence {id:$vid,cid:"same",payload:$payload}) CREATE(f)-[:EVIDENCE_VERSION]->(e) CREATE(f)-[:EVIDENCED_BY]->(c)',dict(fid=fid,vid=vid,title=title,payload=payload))
    client=create_app(path).test_client();data=client.get('/api/lineage').json
    nodes={n['id']:n for n in data['nodes']}
    for fid,title,day in [('old','Original','2024-03-01'),('new','Revision','2024-04-01')]:
        sources=[nodes[e['source']] for e in data['edges'] if e['target']=='observation:'+fid]
        assert len(sources)==1
        assert (sources[0]['label'],sources[0]['date'])==(title,day)
        assert sources[0]['version_fact']==fid
        response=client.get('/ontology/conversation/same?fact='+fid)
        assert title.encode() in response.data and b'Replacement' not in response.data


def test_wiki_trace_links_preserve_dataset():
    from pathlib import Path
    from html.parser import HTMLParser
    from urllib.parse import urlparse, parse_qs
    class Links(HTMLParser):
        def __init__(self):
            super().__init__(); self.hrefs=[]
        def handle_starttag(self, tag, attrs):
            if tag=='a': self.hrefs.append(dict(attrs).get('href',''))
    client=create_app(Path(__file__).resolve().parents[1]/'demo/store').test_client()
    for route,dataset in [('/wiki?page=checkout-lineage','store'),('/ontology/wiki?page=checkout-lineage&dataset=demo','demo')]:
        parser=Links();parser.feed(client.get(route).text)
        links=[parse_qs(urlparse(href).query) for href in parser.hrefs if urlparse(href).path=='/lineage' and 'fact=' in href]
        assert links
        assert all(link['dataset']==[dataset] for link in links)
        assert any(link['fact']==['synthetic-checkout-current'] for link in links)


def test_demo_has_three_distinct_current_traces():
    from pathlib import Path
    data=create_app(Path(__file__).resolve().parents[1]/'demo/store').test_client().get('/api/lineage').json
    facts=[n for n in data['nodes'] if n['stage']==2 and n['status']=='current' and n['id'].startswith('fact:synthetic-')]
    assert len(facts)==3
    for fact in facts:
        assert any(e['target']==fact['id'] and e['kind']=='COMPILED_AS' for e in data['edges'])
        assert any(e['source']==fact['id'] and e['kind']=='SHARED_SOURCE' for e in data['edges'])


def test_default_demo_is_curated_but_private_store_is_not(tmp_path):
    from pathlib import Path
    from html.parser import HTMLParser
    class Shell(HTMLParser):
        demo=None
        def handle_starttag(self, tag, attrs):
            attrs=dict(attrs)
            if attrs.get('class')=='lineage-shell': self.demo=attrs.get('data-demo')
    demo=Path(__file__).resolve().parents[1]/'demo/store'
    seed(tmp_path/'store')
    for store,url,want in [(demo,'/lineage','true'),(tmp_path/'store','/lineage','false'),(tmp_path/'store','/lineage?dataset=demo','true')]:
        parser=Shell();parser.feed(create_app(store).test_client().get(url).text)
        assert parser.demo==want


def test_demo_citations_and_navigation_reach_sources():
    from pathlib import Path
    from html.parser import HTMLParser
    class Links(HTMLParser):
        def __init__(self):
            super().__init__();self.hrefs=[]
        def handle_starttag(self,tag,attrs):
            if tag=='a':self.hrefs.append(dict(attrs).get('href',''))
    client=create_app(Path(__file__).resolve().parents[1]/'demo/store').test_client()
    for route in ('/wiki','/ontology/wiki?dataset=demo'):
        links=Links();links.feed(client.get(route).text)
        page=next((h for h in links.hrefs if 'page=checkout-lineage' in h),None)
        assert page is not None,'authored page must be reachable from wiki navigation'
        links=Links();links.feed(client.get(page).text)
        citations=[h for h in links.hrefs if '/conversation/synthetic-' in h]
        assert len(citations)==5
        for href in citations:
            response=client.get(href)
            assert response.status_code==200
            assert b'Continue the failed checkout' in response.data or b'Checkout returns 502' in response.data or b'The inventory importer' in response.data
            if 'dataset=demo' in route:assert 'dataset=demo' in href


def test_landed_proposal_api_keeps_decision_and_saved_evidence(tmp_path):
    from test_wiki_commitment import populate
    from pa.wiki import compile_wiki
    path=tmp_path/'store'
    with Store(path) as db:
        populate(db);compile_wiki(db)
    data=create_app(path).test_client().get('/api/lineage').json
    nodes={n['id']:n for n in data['nodes']}
    landing=next(e for e in data['edges'] if e['kind']=='LANDED_AS')
    assert nodes[landing['source']]['commitment']=='proposed'
    assert nodes[landing['target']]['commitment']=='decided'
    assert nodes[landing['target']]['evidence_ids']==['land']
    assert nodes[landing['target']]['evidence_node_ids']
    assert not landing['derived']
