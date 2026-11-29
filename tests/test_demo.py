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
        tasks=db.execute('MATCH(t:TaskIntent) RETURN t.verified AS verified')
        assert len(tasks)==60 and all(t['verified'] for t in tasks)
        split={r['verdict']:r['pairs'] for r in run_query(db,'attribution')}
        assert split=={'model got better':1,'inconclusive':11}
        rows=run_query(db,'evolution')
        assert len(rows)==12
        assert all(row['intent_verified'] for row in rows)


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
