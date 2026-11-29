import hashlib
import json
from pathlib import Path
import runpy
import shutil
from pa.store import Store
from pa.query import run_query

ROOT=Path(__file__).resolve().parents[1]


def test_generator_is_reproducible_and_has_only_synthetic_ids(tmp_path):
    generator=tmp_path/'gen.py'
    shutil.copyfile(ROOT/'demo/gen.py',generator)
    runpy.run_path(str(generator),run_name='__main__')
    expected=(ROOT/'demo/conversations.json').read_bytes()
    actual=(tmp_path/'conversations.json').read_bytes()
    assert hashlib.sha256(actual).digest()==hashlib.sha256(expected).digest()
    rows=json.loads(actual)
    assert len(rows)==72
    assert len({r['uuid'] for r in rows})==72
    assert min(r['created_at'] for r in rows).startswith('2024')
    assert max(r['created_at'] for r in rows).startswith('2026')
    assert all(r.get('model') and r['chat_messages'] for r in rows)


def test_committed_graph_reopens_with_verified_comparisons():
    with Store(ROOT/'demo/store',read_only=True) as db:
        assert db.execute('MATCH(c:Conversation) RETURN count(c) AS n')[0]['n']==72
        tasks=db.execute('MATCH(c:Conversation)-[:ABOUT]->(t:TaskIntent) RETURN t.id AS id,t.verified AS verified,count(c) AS n')
        assert len(tasks)==9 and all(t['verified'] and t['n']==8 for t in tasks)
        assert db.execute('MATCH(:Conversation)-[r:RETRIED_AS]->(:Conversation) RETURN count(r) AS n')[0]['n']==4
        assert db.execute('MATCH()-[r:REVISITED_AS]->() RETURN count(r) AS n')[0]['n']==59
        assert db.execute('MATCH()-[r:EVOLVED_FROM]->() RETURN count(r) AS n')[0]['n']==0
        retries=run_query(db,'retries')
        strongest=min(retries,key=lambda r:r['turns_delta'])
        assert (strongest['earlier_turns'],strongest['earlier_corrections'],strongest['later_turns'],strongest['gap_minutes'])==(19,6,1,25.)
        assert any(r['signal']=='no reduction in back-and-forth' for r in retries)
        assert run_query(db,'revisits') and run_query(db,'corrections')


def test_git_tracked_demo_is_self_contained(tmp_path):
    import subprocess
    paths=subprocess.check_output(['git','ls-files','-z','demo/store'],cwd=ROOT).split(b'\0')
    for raw in paths:
        if raw:
            relative=Path(raw.decode())
            target=tmp_path/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/relative,target)
    with Store(tmp_path/'demo/store',read_only=True) as db:
        assert db.execute('MATCH(c:Conversation) RETURN count(c) AS n')[0]['n']==72


def test_authored_labels_distinguish_refinements_and_worked_examples():
    fixture=runpy.run_path(str(ROOT/'demo/gen.py'))
    annotations=fixture['DEMO_ANALYSIS']
    specs={s['id']:s for s in fixture['ALL_SPECS']}
    for identifier,index in [('trp-01',1),('pap-01',1),('eml-01',2)]:
        a=annotations[fixture['det_uuid']('conv:'+identifier)]
        assert a['labels'][index]=='refinement'
    final=specs['eml-08']['prompt']
    assert 'Example input:' in final and 'Example output:' in final
