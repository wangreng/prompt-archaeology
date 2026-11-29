import json
import subprocess
from pathlib import Path

import pytest

from pa.store import Store
from pa.bench import mine, export_task


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


@pytest.fixture
def case(tmp_path):
    repo = tmp_path / 'repo'; repo.mkdir()
    git(repo, 'init', '-q'); git(repo, 'config', 'user.name', 'Synthetic')
    git(repo, 'config', 'user.email', 'synthetic@localhost')
    (repo / 'answer.txt').write_text('wrong\n')
    git(repo, 'add', 'answer.txt'); git(repo, 'commit', '-qm', 'base')
    base = git(repo, 'rev-parse', 'HEAD')
    (repo / 'answer.txt').write_text('42\n')
    git(repo, 'commit', '-qam', 'fix')
    final = git(repo, 'rev-parse', 'HEAD')
    store = tmp_path / 'store'
    with Store(store) as db:
        db.execute('CREATE(s:Session:Conversation {id:"s",source:"codex",prompt:"Fix answer.txt. token=example-secret",corrections:4,base_commit:$base,final_commit:$final}) CREATE(p:Project {id:"p",path:$repo}) CREATE(s)-[:IN_PROJECT]->(p) CREATE(m:Model {id:"synthetic"}) CREATE(s)-[:USED_MODEL]->(m) CREATE(t:Turn {id:"t",text:"No, the answer must be 42",is_correction:true}) CREATE(s)-[:CONTAINS]->(t)', {'base':base,'final':final,'repo':str(repo)})
    return store, repo


def test_mine_dry_run_and_provenance(case):
    store, _ = case
    rows = mine(store, dry_run=True, sources=[])
    assert len(rows) == 1 and rows[0]['score'] > 0
    with Store(store) as db:
        assert db.execute('MATCH(b:BenchTask) RETURN count(b) AS n')[0]['n'] == 0
    assert mine(store, sources=[])[0]['id'] == rows[0]['id']
    mine(store, sources=[])
    with Store(store) as db:
        assert db.execute('MATCH(b:BenchTask)-[:DERIVED_FROM]->(:Session) RETURN count(b) AS n')[0]['n'] == 1
        assert db.execute('MATCH(:BenchTask)-[:BASELINE_MODEL]->(m:Model) RETURN m.id AS id') == [{'id':'synthetic'}]


def test_export_runs_oracle_and_empty(case, tmp_path):
    store, _ = case
    row = mine(store, sources=[])[0]
    task = export_task(store, row['id'], tmp_path/'out')
    assert json.loads((task/'task.yaml').read_text())['instruction'] == 'Fix answer.txt. [REDACTED]'
    assert '42' not in (task/'instruction.md').read_text()
    assert not (task/'environment/repo/answer.txt').read_text().startswith('42')
    result = subprocess.run(['python3', str(task/'validate.py')], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'empty=FAIL oracle=PASS' in result.stdout
    with pytest.raises(ValueError, match='exists'):
        export_task(store, row['id'], tmp_path/'out')


def test_missing_evidence_never_fabricates_task(case, tmp_path):
    store, _ = case
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.base_commit=null,s.final_commit=null')
    row = mine(store, sources=[])[0]
    assert row['status'] == 'needs-evidence'
    task = export_task(store, row['id'], tmp_path/'out')
    assert (task/'review.json').exists()
    assert not (task/'task.toml').exists()


def test_secret_in_snapshot_refused(case, tmp_path):
    store, repo = case
    (repo/'secret.env').write_text('password=do-not-export\n')
    git(repo,'add','secret.env');git(repo,'commit','-qm','secret')
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.final_commit=$commit', {'commit':git(repo,'rev-parse','HEAD')})
    row = mine(store,sources=[])[0]
    with pytest.raises(ValueError, match='secret'):
        export_task(store,row['id'],tmp_path/'out')
    assert not (tmp_path/'out'/row['id']).exists()


def test_trajectory_only_replays_matched_success(tmp_path):
    from pa.bench import trajectory
    path = tmp_path/'log.jsonl'
    def call(identifier, cmd):
        return {'payload':{'type':'function_call','call_id':identifier,'arguments':json.dumps({'cmd':cmd})}}
    def output(identifier, text):
        return {'payload':{'type':'function_call_output','call_id':identifier,'output':text}}
    records = [call('a','pytest'),output('b','50 passed'),output('a','1 failed'),call('c','npm test; touch /tmp/bad'),output('c','10 passed'),call('d','npm test'),output('d','Tests: 12 passed')]
    path.write_text('\n'.join(json.dumps(r) for r in records))
    assert trajectory(path)[1] == [['npm','test']]


def test_retry_ranking_and_no_success_claim(case):
    store,_=case
    with Store(store) as db:
        db.execute('CREATE(a:Session {id:"old"}) WITH a MATCH(b:Session {id:"s"}) CREATE(a)-[:RETRIED_AS]->(b)')
    row=mine(store,sources=[])[0]
    assert row['score'] == 97
    assert any('recovery candidate' in reason for reason in row['reasons'])


def test_symlink_export_refused(case,tmp_path):
    store,repo=case
    (repo/'escape').symlink_to('/etc/passwd')
    git(repo,'add','escape');git(repo,'commit','-qm','unsafe link')
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.final_commit=$commit', {'commit':git(repo,'rev-parse','HEAD')})
    row=mine(store,sources=[])[0]
    with pytest.raises(ValueError,match='symlink'):
        export_task(store,row['id'],tmp_path/'out')


def test_committed_synthetic_example():
    task=Path(__file__).resolve().parents[1]/'examples/bench/bench-02cfcc272cdc7c91'
    result=subprocess.run(['python3',str(task/'validate.py')],capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'empty=FAIL oracle=PASS' in result.stdout


def test_page_card_links_to_session(case):
    from pa.web import create_app
    store,_=case
    mine(store,sources=[])
    client=create_app(store).test_client()
    response=client.get('/')
    assert response.status_code==200
    assert b'Personal bench' in response.data and b'/conversation/s' in response.data
    assert client.get('/conversation/s').status_code==200
