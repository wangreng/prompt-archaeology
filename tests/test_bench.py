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
    assert b'/bench' in client.get('/').data
    response=client.get('/bench')
    assert response.status_code==200
    assert b'Personal bench' in response.data and b'/conversation/s' in response.data
    assert client.get('/conversation/s?ref=bench').status_code==200


def test_empty_clean_prompt_is_skipped(case):
    store,_=case
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.prompt="<environment_context>only context</environment_context>"')
    assert mine(store,sources=[]) == []


def test_mining_does_not_use_pasted_hashes(case,tmp_path):
    from pa.bench import source_map
    store,repo=case
    log=tmp_path/'session.jsonl'
    base=git(repo,'rev-parse','HEAD~1');final=git(repo,'rev-parse','HEAD')
    log.write_text(json.dumps({'payload':{'type':'message','role':'user','content':f'Compare unrelated commits {base} and {final}'}})+'\n')
    sources=[('codex',log)];sid=next(iter(source_map(sources)))
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.id=$sid,s.base_commit=null,s.final_commit=null',{'sid':sid})
    assert mine(store,sources=sources)[0]['status']=='needs-evidence'


def test_nonzero_test_result_is_not_success(tmp_path):
    from pa.bench import trajectory
    log=tmp_path/'log.jsonl'
    log.write_text('\n'.join(json.dumps(r) for r in [
        {'payload':{'type':'function_call','call_id':'a','arguments':json.dumps({'cmd':'pytest'})}},
        {'payload':{'type':'function_call_output','call_id':'a','output':'Process exited with code 1\n2 passed, 1 error'}}]))
    assert trajectory(log)[1]==[]


@pytest.mark.parametrize('name,text',[('.netrc','machine host login user password hidden'),('log.jsonl','{"type":"response_item","payload":{"role":"user","content":"private chat"}}\n'),('config.txt','https://user:password'+'@'+'host.invalid/private')])
def test_sensitive_snapshots_refused(case,tmp_path,name,text):
    store,repo=case
    (repo/name).write_text(text);git(repo,'add',name);git(repo,'commit','-qm','sensitive fixture')
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.final_commit=$commit',{'commit':git(repo,'rev-parse','HEAD')})
    row=mine(store,sources=[])[0]
    with pytest.raises(ValueError,match='secret|private'):
        export_task(store,row['id'],tmp_path/'out')


def test_mode_only_oracle(case,tmp_path):
    store,repo=case
    base=git(repo,'rev-parse','HEAD');(repo/'answer.txt').chmod(0o755)
    git(repo,'add','answer.txt');git(repo,'commit','-qm','make executable')
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.base_commit=$base,s.final_commit=$final',{'base':base,'final':git(repo,'rev-parse','HEAD')})
    task=export_task(store,mine(store,sources=[])[0]['id'],tmp_path/'out')
    assert subprocess.run(['python3',str(task/'validate.py')],capture_output=True).returncode==0


def test_recorded_final_diff(case,tmp_path):
    store,repo=case
    base=git(repo,'rev-parse','HEAD~1')
    patch=git(repo,'diff','HEAD~1','HEAD')+'\n'
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.base_commit=$base,s.final_commit=null,s.final_diff=$patch',{'base':base,'patch':patch})
    row=mine(store,sources=[])[0]
    assert row['status']=='candidate'
    task=export_task(store,row['id'],tmp_path/'out')
    assert subprocess.run(['python3',str(task/'validate.py')],capture_output=True).returncode==0


def test_export_ignored_diff_is_not_leaked(case,tmp_path):
    store,repo=case
    (repo/'.gitattributes').write_text('private.txt export-ignore\n')
    (repo/'private.txt').write_text('personal transcript without credentials\n')
    git(repo,'add','.gitattributes','private.txt');git(repo,'commit','-qm','excluded')
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.final_commit=$final',{'final':git(repo,'rev-parse','HEAD')})
    row=mine(store,sources=[])[0]
    with pytest.raises(ValueError,match='export-ignore'):
        export_task(store,row['id'],tmp_path/'out')


def test_example_cannot_select_personal_task(case,tmp_path):
    import runpy
    store,repo=case
    build=runpy.run_path(str(Path(__file__).resolve().parents[1]/'examples/bench/build.py'))['build']
    with Store(store) as db:
        db.execute('CREATE(a:Session {id:"old"}) WITH a MATCH(b:Session {id:"s"}) CREATE(a)-[:RETRIED_AS]->(b)')
    task=build(tmp_path/'example',store)
    assert json.loads((task/'review.json').read_text())['session']=='synthetic-bench-session'


def test_crlf_oracle(case,tmp_path):
    store,repo=case
    (repo/'answer.txt').write_bytes(b'42\r\n')
    git(repo,'commit','-qam','crlf')
    with Store(store) as db:
        db.execute('MATCH(s:Session) SET s.final_commit=$final',{'final':git(repo,'rev-parse','HEAD')})
    task=export_task(store,mine(store,sources=[])[0]['id'],tmp_path/'out')
    assert subprocess.run(['python3',str(task/'validate.py')],capture_output=True).returncode==0


def test_matched_checkpoints_ignore_unrelated_prose():
    from pa.bench import checkpoints
    records=[{'payload':{'type':'function_call','call_id':'a','arguments':json.dumps({'cmd':'git rev-parse HEAD'})}},
             {'payload':{'type':'function_call_output','call_id':'a','output':'Process exited with code 0\n'+'a'*40+'\n'}},
             {'payload':{'type':'message','content':'b'*40}},
             {'payload':{'type':'function_call','call_id':'c','arguments':json.dumps({'cmd':'git commit -am fix'})}},
             {'payload':{'type':'function_call_output','call_id':'c','output':'[main ccccccc] fix\n'}}]
    assert checkpoints('\n'.join(json.dumps(r) for r in records))[0]==['a'*40,'ccccccc']


def test_one_candidate_per_session_with_multiple_projects(case):
    store,repo=case
    with Store(store) as db:
        db.execute('MATCH(s:Session) CREATE(p:Project {id:"second",path:$repo}) CREATE(s)-[:IN_PROJECT]->(p)',{'repo':str(repo)})
    rows=mine(store,sources=[])
    assert len(rows)==1


@pytest.mark.parametrize('mask',[0o022,0o002])
def test_oracle_independent_of_host_umask(case,tmp_path,mask):
    import os
    store,_=case
    task=export_task(store,mine(store,sources=[])[0]['id'],tmp_path/'out')
    result=subprocess.run(['python3',str(task/'validate.py')],capture_output=True,preexec_fn=lambda:os.umask(mask))
    assert result.returncode==0,result.stdout+result.stderr


def test_malformed_log_records_do_not_abort_mining(tmp_path):
    from pa.bench import trajectory,checkpoints
    path=tmp_path/'log.jsonl'
    path.write_text('[]\n'+json.dumps({'payload':{'type':'function_call','arguments':None}})+'\n')
    raw,commands=trajectory(path)
    assert commands==[]
    assert checkpoints(raw)==([], '')
