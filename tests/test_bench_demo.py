import json
import subprocess
from pathlib import Path

from pa.store import Store
from pa.bench import mine, export_task, cards

ROOT=Path(__file__).resolve().parents[1]


def test_portable_demo_candidates_and_exports(tmp_path):
    import runpy
    build=runpy.run_path(str(ROOT/'demo/build_bench.py'))['build']
    store=tmp_path/'store'
    build(store)
    rows=mine(store,sources=[])
    assert len(rows)==3
    assert sorted(r['status'] for r in rows)==['candidate','candidate','needs-evidence']
    assert all(r['repo'].startswith('synthetic:') for r in rows)
    with Store(store,read_only=True) as db:
        found=cards(db)
        recovered=next(b for b in found if b['title'].startswith('Recover checkout'))
        assert len(recovered['sessions'])==2 and recovered['models']
        assert recovered['availability']=='runnable'
        assert all(b['reason'] for b in found)
    for row in rows:
        task=export_task(store,row['id'],tmp_path/'out')
        if row['status']=='candidate':
            result=subprocess.run(['python3',str(task/'validate.py')],capture_output=True,text=True)
            assert result.returncode==0,result.stdout+result.stderr
            assert 'empty=FAIL oracle=PASS' in result.stdout
            # Actual domain tests are present, replayed and fail on the broken base.
            assert row['commands']==[['python3','-m','pytest']]
            result=subprocess.run(['python3','-m','pytest','-q'],cwd=task/'environment/repo',capture_output=True)
            assert result.returncode==1
        else:
            assert (task/'review.json').exists() and not (task/'task.toml').exists()


def test_demo_cards_and_session_links(tmp_path):
    import runpy
    from pa.web import create_app
    build=runpy.run_path(str(ROOT/'demo/build_bench.py'))['build']
    store=tmp_path/'store';build(store)
    client=create_app(store).test_client()
    assert b'/bench' in client.get('/').data
    html=client.get('/bench').data.decode()
    assert html.count('class="bench-card"')==3
    for text in ('Recover checkout','quoted CSV','Review-only','Runnable','Baseline model','DERIVED_FROM','checkpoint','pa bench export'):
        assert text in html
    for sid in ('synthetic-checkout-a','synthetic-checkout-b','synthetic-csv'):
        response=client.get('/conversation/'+sid+'?ref=bench')
        assert response.status_code==200
        assert b'Untitled conversation' not in response.data
        assert b'Personal bench' in response.data


def test_committed_bench_is_portable():
    with Store(ROOT/'demo/store',read_only=True) as db:
        rows=cards(db)
    assert len(rows)==3
    assert sorted(r['availability'] for r in rows)==['review-only','runnable','runnable']


def test_fixture_ignores_stray_files_and_git_configuration(tmp_path,monkeypatch):
    import shutil
    from pa import bench_fixtures
    from pa.bench import git
    reference='synthetic:checkout'
    with bench_fixtures.repository(reference) as repo:
        expected=git(repo,'rev-parse','HEAD')
    fixtures=tmp_path/'fixtures'
    shutil.copytree(ROOT/'demo/bench',fixtures)
    (fixtures/'checkout/base/__pycache__').mkdir()
    (fixtures/'checkout/base/notes.txt').write_text('unrelated local notes')
    config=tmp_path/'gitconfig'
    config.write_text('[i18n]\n commitEncoding = ISO-8859-1\n')
    monkeypatch.setattr(bench_fixtures,'ROOT',fixtures)
    monkeypatch.setenv('GIT_CONFIG_GLOBAL',str(config))
    with bench_fixtures.repository(reference) as repo:
        assert git(repo,'rev-parse','HEAD')==expected
        assert not (Path(repo)/'notes.txt').exists()


def test_demo_builder_refuses_mixed_store_before_writes(tmp_path):
    import runpy,pytest
    build=runpy.run_path(str(ROOT/'demo/build_bench.py'))['build']
    store=tmp_path/'store'
    with Store(store) as db:
        db.execute('CREATE(:Session {id:"real-session",prompt:"Real retained task"})')
    with pytest.raises(ValueError,match='synthetic'):
        build(store)
    with Store(store,read_only=True) as db:
        assert db.execute('MATCH(s:Session) RETURN count(s) AS n')==[{'n':1}]
        assert db.execute('MATCH(b:BenchTask) RETURN count(b) AS n')==[{'n':0}]


def test_remine_removes_stale_retry_provenance(tmp_path):
    import runpy
    build=runpy.run_path(str(ROOT/'demo/build_bench.py'))['build']
    store=tmp_path/'store';build(store)
    with Store(store) as db:
        db.execute('MATCH(:Session {id:"synthetic-checkout-a"})-[r:RETRIED_AS]->(:Session {id:"synthetic-checkout-b"}) DELETE r')
    mine(store,sources=[])
    with Store(store,read_only=True) as db:
        recovered=next(b for b in cards(db) if b['title'].startswith('Recover checkout'))
        assert [s['id'] for s in recovered['sessions']]==['synthetic-checkout-b']


def test_fixture_cannot_write_to_inherited_git_repository(tmp_path,monkeypatch):
    from pa.bench_fixtures import repository
    outside=tmp_path/'outside';outside.mkdir()
    subprocess.run(['git','init','-q',str(outside)],check=True)
    marker=outside/'keep.txt';marker.write_text('unchanged')
    monkeypatch.setenv('GIT_DIR',str(outside/'.git'))
    monkeypatch.setenv('GIT_WORK_TREE',str(outside))
    monkeypatch.setenv('GIT_INDEX_FILE',str(outside/'custom-index'))
    with repository('synthetic:checkout') as repo:
        assert (Path(repo)/'.git/HEAD').exists()
    assert not (outside/'custom-index').exists()
    assert marker.read_text()=='unchanged'
    result=subprocess.run(['git','--git-dir='+str(outside/'.git'),'rev-parse','--verify','HEAD'],capture_output=True)
    assert result.returncode!=0
