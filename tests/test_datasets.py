"""Dataset selection must isolate every read path and preserve navigation."""
from pathlib import Path
from pa.store import Store
from pa.web import create_app
from test_web import make_store


def test_dataset_reads_and_links_stay_in_selected_store(tmp_path):
    configured=make_store(tmp_path)
    other=tmp_path/'empty'
    with Store(other):pass
    app=create_app(configured)
    app.config['DATASETS']['persona']=other
    client=app.test_client()
    assert b'No conversations yet' in client.get('/?dataset=persona').data
    assert b'No conversations yet' not in client.get('/').data
    assert client.get('/api/query/revisits?dataset=persona').json['rows']==[]
    assert client.get('/api/query/revisits').json['rows']
    assert client.get('/api/graph?dataset=persona').json['rows']==[]
    assert client.get('/conversation/first?dataset=persona').status_code==404
    assert client.get('/conversation/first').status_code==200
    for path in ('/','/wiki','/bench','/ontology','/lineage','/api/wiki','/api/graph','/api/query/retries'):
        assert client.get(path+'?dataset=/etc').status_code==400,path
    for path in ('/','/wiki','/bench','/ontology','/lineage'):
        response=client.get(path+'?dataset=persona')
        assert response.status_code==200,path
        assert 'href="/wiki?dataset=persona"' in response.text
        assert 'href="/?dataset=persona"' in response.text
    assert 'dataset=persona' in client.get('/profile?dataset=persona').location


def test_missing_dataset_fails_without_creating_store(tmp_path):
    app=create_app(make_store(tmp_path));missing=tmp_path/'missing'
    app.config['DATASETS']['persona']=missing
    assert app.test_client().get('/?dataset=persona').status_code==404
    assert not missing.exists()


def test_legacy_demo_alias_is_available_to_graph_controls():
    from html.parser import HTMLParser
    class Options(HTMLParser):
        def __init__(self):super().__init__();self.control=None;self.options={}
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if tag=='select':self.control=attrs.get('id');self.options[self.control]=[]
            if tag=='option' and self.control:self.options[self.control].append(attrs.get('value'))
        def handle_endtag(self,tag):
            if tag=='select':self.control=None
    app=create_app(Path(__file__).resolve().parents[1]/'demo/store')
    for route,control in [('/ontology','ontology-dataset'),('/lineage','lineage-dataset')]:
        parser=Options();parser.feed(app.test_client().get(route+'?dataset=demo').text)
        assert 'demo' in parser.options[control]
