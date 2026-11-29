"""Rebuild the synthetic benchmark without a model or personal data."""
from pathlib import Path
import json
import os
import subprocess
import tempfile

from pa.bench import mine, export_task
from pa.store import Store


def build(out, store=None):
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory); repo=root/'repo'; repo.mkdir()
        env=dict(os.environ,GIT_AUTHOR_NAME='Synthetic',GIT_COMMITTER_NAME='Synthetic',GIT_AUTHOR_EMAIL='synthetic@localhost',GIT_COMMITTER_EMAIL='synthetic@localhost',GIT_AUTHOR_DATE='2025-01-01T00:00:00Z',GIT_COMMITTER_DATE='2025-01-01T00:00:00Z')
        def git(*args):
            return subprocess.check_output(['git','-C',str(repo),*args],env=env,text=True).strip()
        git('init','-q')
        (repo/'answer.py').write_text('def answer():\n    return 0\n')
        (repo/'test_answer.py').write_text('from answer import answer\n\ndef test_answer():\n    assert answer() == 42\n')
        git('add','answer.py','test_answer.py');git('commit','-qm','Synthetic base')
        base=git('rev-parse','HEAD')
        (repo/'answer.py').write_text('def answer():\n    return 42\n')
        git('commit','-qam','Synthetic fix'); final=git('rev-parse','HEAD')
        store=Path(store) if store else root/'store'
        with Store(store) as db:
            db.execute('MERGE(s:Session:Conversation {id:"synthetic-bench-session"}) SET s.source="codex",s.prompt="Fix answer() so it returns the expected answer of 42.",s.title="Fix the answer function",s.created_at="2025-01-01",s.corrections=3,s.base_commit=$base,s.final_commit=$final MERGE(p:Project {id:"synthetic-bench-project"}) SET p.path=$repo MERGE(s)-[:IN_PROJECT]->(p) MERGE(t:Turn {id:"synthetic-bench-ask"}) SET t.role="user",t.position=0,t.text=s.prompt MERGE(s)-[:CONTAINS]->(t)',{'base':base,'final':final,'repo':str(repo)})
        row=next(row for row in mine(store,sources=[]) if row['session']=='synthetic-bench-session')
        task=export_task(store,row['id'],out)
        # Public provenance is synthetic; the temporary checkout path is not useful.
        review=json.loads((task/'review.json').read_text());review['repo']='synthetic-repo'
        (task/'review.json').write_text(json.dumps(review,indent=2)+'\n')
        return task


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True);parser.add_argument('--store')
    args=parser.parse_args();print(build(args.out,args.store))
