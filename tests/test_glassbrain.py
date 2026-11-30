import json
import runpy
import pytest
from pathlib import Path
from pa.store import Store


def seed(path):
    with Store(path) as db:
        db.execute('CREATE(c:Conversation {id:"c1",title:"March evidence",created_at:"2024-03-04"}) CREATE(s:Session {id:"c2",title:"April evidence",created_at:"2024-04-05"}) CREATE(f:Fact {id:"old",statement:"Old claim",active:false}) CREATE(g:Fact {id:"new",statement:"Revised claim",active:true}) CREATE(f)-[:EVIDENCED_BY]->(c) CREATE(g)-[:EVIDENCED_BY]->(s) CREATE(f)-[:SUPERSEDED_BY]->(g) CREATE(b:BenchTask {id:"b1",title:"Replay task"}) CREATE(b)-[:DERIVED_FROM]->(s)')



def test_monthly_export_no_future_or_dangling_evidence(tmp_path):
    export=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']
    path=tmp_path/'store';seed(path)
    with Store(path) as db:
        db.execute('CREATE(:Conversation {id:"undated",title:"No date"})')
    out=tmp_path/'snapshots'
    result=export(path,out)
    assert result['months']==['2024-03','2024-04']
    assert result['undated_sources']==['undated']
    files=sorted(out.glob('*/graph.json'))
    first,last=[json.loads(p.read_text()) for p in files]
    assert 'fact:old' in {n['id'] for n in first['nodes']}
    assert 'fact:new' not in {n['id'] for n in first['nodes']}
    assert 'bench:b1' not in {n['id'] for n in first['nodes']}
    assert not any(e['kind']=='SUPERSEDED_BY' for e in first['edges'])
    assert any(e['kind']=='SUPERSEDED_BY' for e in last['edges'])
    for graph in (first,last):
        ids={n['id'] for n in graph['nodes']}
        assert len(ids)==len(graph['nodes'])
        assert all(n.get('parent') in ids for n in graph['nodes'] if n.get('parent'))
        assert all(e['source'] in ids and e['target'] in ids for e in graph['edges'])
        assert not any(n['id']=='source:undated' for n in graph['nodes'])
    before=[p.read_bytes() for p in files]
    export(path,out)
    assert before==[p.read_bytes() for p in files]


def test_quiet_months_and_stale_output(tmp_path):
    import pytest
    export=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']
    path=tmp_path/'store';seed(path)
    with Store(path) as db:
        db.execute('MATCH(s:Session {id:"c2"}) SET s.created_at="2024-05-05"')
    out=tmp_path/'snapshots'
    assert export(path,out)['months']==['2024-03','2024-04','2024-05']
    with Store(path) as db:
        db.execute('MATCH(s:Session {id:"c2"}) SET s.created_at="2024-04-05"')
    with pytest.raises(ValueError,match='stale'):
        export(path,out)


def test_export_preserves_all_memberships_and_typed_ids(tmp_path):
    export=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']
    path=tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(c:Session {id:"shared",title:"Source",created_at:"2024-03-01"}) CREATE(p:Project {id:"shared"}) CREATE(b:BenchTask {id:"bench",title:"Task"}) CREATE(b)-[:DERIVED_FROM]->(c) CREATE(b)-[:IN_PROJECT]->(p) CREATE(t:Topic {id:"topic",label:"Topic"}) CREATE(i:TaskIntent {id:"intent",label:"Intent"}) CREATE(i)-[:IN_TOPIC]->(t) CREATE(c)-[:ABOUT]->(i) CREATE(pat:Pattern {id:"pattern"}) CREATE(c)-[:USES_PATTERN]->(pat) CREATE(h:Habit {name:"habit"}) CREATE(h)-[:EVIDENCED_BY]->(c)')
    out=tmp_path/'snapshots';export(path,out)
    graph=json.loads(next(out.glob('*/graph.json')).read_text())
    assert {n['description'] for n in graph['nodes'] if n['kind']=='Type'}=={'TaskIntent','Pattern','Habit'}
    assert any(e['kind']=='USES_PATTERN' for e in graph['edges'])
    assert any(e['kind']=='EVIDENCED_BY' for e in graph['edges'])
    assert not any(e['kind']=='IN_PROJECT' and e['target']=='source:shared' for e in graph['edges'])


def test_export_fact_date_uses_retained_version(tmp_path):
    export=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']
    path=tmp_path/'store'
    with Store(path) as db:
        payload=json.dumps({'conversation':{'title':'Original','created_at':'2024-03-01'},'turns':[]})
        db.execute('CREATE(c:Conversation {id:"same",created_at:"2024-07-01"}) CREATE(f:Fact {id:"old",statement:"Old fact"}) CREATE(e:WikiEvidence {id:"v1",cid:"same",payload:$payload}) CREATE(f)-[:EVIDENCED_BY]->(c) CREATE(f)-[:EVIDENCE_VERSION]->(e)',{'payload':payload})
    out=tmp_path/'snapshots'
    assert export(path,out)['months'][0]=='2024-03'
    first=json.loads(sorted(out.glob('*/graph.json'))[0].read_text())
    assert 'fact:old' in {n['id'] for n in first['nodes']}
    assert 'source:same' not in {n['id'] for n in first['nodes']}


def test_aggregate_waits_for_comparison_population(tmp_path):
    export=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']
    path=tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(a:Conversation {id:"positive",created_at:"2024-03-01",source:"demo"}) CREATE(b:Conversation {id:"other",created_at:"2024-05-01",source:"demo"}) CREATE(f:Fact {id:"share",statement:"Topic: 1 of 2 chats",metric:"topic_share",period_start:"2024-01-01",period_end:"2024-06-30",source:"all"}) CREATE(f)-[:EVIDENCED_BY]->(a)')
    out=tmp_path/'snapshots';export(path,out)
    graphs=[json.loads(p.read_text()) for p in sorted(out.glob('*/graph.json'))]
    assert not any(n['id']=='fact:share' for n in graphs[0]['nodes'])
    assert any(n['id']=='fact:share' for n in graphs[-1]['nodes'])


def test_topic_scoped_types_keep_matching_membership(tmp_path):
    export=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']
    path=tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(i:TaskIntent {id:"shared",label:"Shared intent"}) CREATE(a:Topic {id:"a",label:"A"}) CREATE(b:Topic {id:"b",label:"B"}) CREATE(i)-[:IN_TOPIC]->(a) CREATE(i)-[:IN_TOPIC]->(b) CREATE(c:Conversation {id:"c",created_at:"2024-03-01"}) CREATE(c)-[:ABOUT]->(i)')
    out=tmp_path/'snapshots';export(path,out)
    graph=json.loads(next(out.glob('*/graph.json')).read_text());nodes={n['id']:n for n in graph['nodes']}
    membership=[e for e in graph['edges'] if e['kind']=='IN_TOPIC']
    assert len(membership)==2
    assert all(nodes[e['source']]['parent']==e['target'] for e in membership)


@pytest.mark.parametrize("retained", [False, True])
def test_platform_scoped_aggregate_waits_for_population(tmp_path, retained):
    export=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']
    path=tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(a:Conversation {id:"positive",created_at:"2024-03-01",platform:"chatgpt"}) CREATE(b:Conversation {id:"other",created_at:"2024-05-01",platform:"chatgpt"}) CREATE(f:Fact {id:"share",statement:"Topic: 1 of 2 chats",metric:"topic_share",period_start:"2024-01-01",period_end:"2024-06-30",source:"source: chatgpt"}) CREATE(f)-[:EVIDENCED_BY]->(a)')
    if retained:
        with Store(path) as db:
            db.execute('MATCH(b:Conversation {id:"other"}) DETACH DELETE b')
            payload=json.dumps({'conversation':{'title':'Other','created_at':'2024-05-01','platform':'chatgpt'}})
            db.execute('CREATE(f:Fact {id:"retained"}) CREATE(e:WikiEvidence {id:"version",cid:"other",payload:$payload}) CREATE(f)-[:EVIDENCE_VERSION]->(e)', {'payload':payload})
    out=tmp_path/'snapshots';export(path,out)
    graphs=[json.loads(p.read_text()) for p in sorted(out.glob('*/graph.json'))]
    assert not any(n['id']=='fact:share' for n in graphs[0]['nodes'])
    assert any(n['id']=='fact:share' for n in graphs[-1]['nodes'])


def exporter():
    return runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/export_glassbrain.py'))['export']


@pytest.mark.parametrize('force', [False, True])
def test_export_refuses_unowned_nonempty_directory(tmp_path, force):
    path=tmp_path/'store';seed(path)
    out=tmp_path/'project';out.mkdir()
    (out/'README.md').write_text('Keep my project')
    with pytest.raises(ValueError, match='non-empty'):
        exporter()(path,out,**({'force':True} if force else {}))
    assert {p.name:p.read_text() for p in out.iterdir()}=={'README.md':'Keep my project'}


def test_export_force_only_replaces_owned_files(tmp_path):
    path=tmp_path/'store';seed(path)
    out=tmp_path/'snapshots';exporter()(path,out)
    (out/'notes.txt').write_text('Mine')
    # A new snapshot filename may already belong to someone else.
    collision=out/'03-2024-05';collision.mkdir()
    (collision/'graph.json').write_text('Unrelated graph')
    with Store(path) as db:
        db.execute('CREATE(:Conversation {id:"later",created_at:"2024-05-01"})')
    before={p.relative_to(out):p.read_bytes() for p in out.rglob('*') if p.is_file()}
    with pytest.raises(ValueError,match='unowned'):
        exporter()(path,out,force=True)
    assert before=={p.relative_to(out):p.read_bytes() for p in out.rglob('*') if p.is_file()}
    (collision/'graph.json').unlink();collision.rmdir()
    exporter()(path,out,force=True)
    assert (out/'notes.txt').read_text()=='Mine'


def test_export_edited_owned_file_needs_force(tmp_path):
    path=tmp_path/'store';seed(path)
    out=tmp_path/'snapshots';exporter()(path,out)
    (out/'README.md').write_text('My edited summary')
    with pytest.raises(ValueError,match='modified'):
        exporter()(path,out)
    exporter()(path,out,force=True)
    assert (out/'README.md').read_text().startswith('# Snapshot semantics')


def test_export_uses_saved_calendar_and_fact_calendar(tmp_path):
    path=tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(:Profile {id:"local",payload:$p})',{'p':json.dumps({'timezone':'UTC'})})
        db.execute('CREATE(a:Conversation {id:"positive",created_at:"2024-03-01T12:00:00Z"}) CREATE(:Conversation {id:"denominator",created_at:"2025-01-01T01:00:00Z"}) CREATE(f:Fact {id:"share",metric:"topic_share",timezone:"America/Los_Angeles",period_start:"2024-01-01",period_end:"2024-12-31"}) CREATE(f)-[:EVIDENCED_BY]->(a)')
    out=tmp_path/'snapshots';exporter()(path,out)
    graphs=[json.loads(p.read_text()) for p in sorted(out.glob('*/graph.json'))]
    assert all('fact:share' not in {n['id'] for n in g['nodes']} for g in graphs[:-1])
    assert 'fact:share' in {n['id'] for n in graphs[-1]['nodes']}
    with Store(path) as db:
        db.execute('MATCH(p:Profile) SET p.payload=$p',{'p':json.dumps({'timezone':'America/Los_Angeles'})})
    assert exporter()(path,tmp_path/'local')['months'][-1]=='2024-12'


def test_revised_chat_does_not_replace_retained_proof(tmp_path):
    path=tmp_path/'store'
    with Store(path) as db:
        payload=json.dumps({'conversation':{'title':'Original','created_at':'2024-03-01'},'turns':[]})
        db.execute('CREATE(c:Conversation {id:"same",created_at:"2024-03-01",updated_at:"2024-07-01",title:"Revised"}) CREATE(f:Fact {id:"old"}) CREATE(g:Fact {id:"fallback"}) CREATE(e:WikiEvidence {id:"original",cid:"same",payload:$p}) CREATE(f)-[:EVIDENCE_VERSION]->(e) CREATE(f)-[:EVIDENCED_BY]->(c) CREATE(g)-[:EVIDENCED_BY]->(c)',{'p':payload})
    out=tmp_path/'snapshots';assert exporter()(path,out)['months']==['2024-03']
    graph=json.loads(next(out.glob('*/graph.json')).read_text())
    assert not any(e['source']=='fact:old' and e['target']=='source:same' and e['kind']=='EVIDENCED_BY' for e in graph['edges'])
    assert any(e['source']=='fact:old' and e['target']=='evidence:original' for e in graph['edges'])
    assert any(e['source']=='fact:fallback' and e['target']=='source:same' for e in graph['edges'])


def test_force_removes_only_stale_owned_snapshots(tmp_path):
    path=tmp_path/'store';seed(path)
    out=tmp_path/'snapshots';exporter()(path,out)
    stale=out/'02-2024-04';(stale/'notes.txt').write_text('Keep')
    with Store(path) as db:
        db.execute('MATCH(s:Session {id:"c2"}) SET s.created_at="2024-03-05"')
    exporter()(path,out,force=True)
    assert not (stale/'graph.json').exists()
    assert (stale/'notes.txt').read_text()=='Keep'


@pytest.mark.parametrize('target', ['README.md','01-2024-03'])
def test_export_refuses_symlink_destinations(tmp_path,target):
    path=tmp_path/'store';seed(path)
    out=tmp_path/'snapshots';exporter()(path,out)
    owned=out/target
    external=tmp_path/'external'
    owned.rename(external);owned.symlink_to(external,target_is_directory=external.is_dir())
    before=(external/'graph.json').read_bytes() if external.is_dir() else external.read_bytes()
    with pytest.raises(ValueError,match='symlink'):
        exporter()(path,out,force=True)
    assert before==((external/'graph.json').read_bytes() if external.is_dir() else external.read_bytes())
