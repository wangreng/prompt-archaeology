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
    html=client.get('/').data.decode()
    assert html.count('class="bench-card"')==3
    for text in ('Recover checkout','quoted CSV','Review-only','Runnable','Baseline model','DERIVED_FROM','checkpoint','pa bench export'):
        assert text in html
    for sid in ('synthetic-checkout-a','synthetic-checkout-b','synthetic-csv'):
        response=client.get('/conversation/'+sid)
        assert response.status_code==200
        assert b'Untitled conversation' not in response.data


def test_committed_bench_is_portable():
    with Store(ROOT/'demo/store',read_only=True) as db:
        rows=cards(db)
    assert len(rows)==3
    assert sorted(r['availability'] for r in rows)==['review-only','runnable','runnable']
