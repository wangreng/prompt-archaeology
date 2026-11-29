"""Portable authored demo repositories. Never checks out or changes a user's repo."""
from contextlib import contextmanager
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]/'demo/bench'
FILES={'checkout':('checkout.py','test_checkout.py'),'csv':('records.py','test_records.py')}
NAMES=set(FILES)


def fixture_root(reference):
    if reference not in {'synthetic:'+name for name in NAMES}:
        raise ValueError('Unknown synthetic repository fixture')
    root=ROOT/reference.split(':')[1]
    if not root.is_dir():raise ValueError('Synthetic fixtures require the source checkout')
    return root


@contextmanager
def repository(reference):
    if not reference.startswith('synthetic:'):
        yield str(Path(reference).expanduser())
        return
    source=fixture_root(reference)
    with tempfile.TemporaryDirectory(prefix='pa-synthetic-') as directory:
        root=Path(directory)
        env=dict({k:v for k,v in os.environ.items() if not k.startswith('GIT_')},
                 GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
                 GIT_AUTHOR_NAME='Synthetic',GIT_COMMITTER_NAME='Synthetic',
                 GIT_AUTHOR_EMAIL='synthetic@localhost',GIT_COMMITTER_EMAIL='synthetic@localhost',
                 GIT_AUTHOR_DATE='2025-01-01T00:00:00Z',GIT_COMMITTER_DATE='2025-01-01T00:00:00Z')
        def git(*args):
            return subprocess.check_output(['git','-c','core.hooksPath='+os.devnull,'-c','init.templateDir=','-C',str(root),*args],env=env,stderr=subprocess.DEVNULL)
        git('init','-q','--initial-branch=main','--object-format=sha1')
        for stage in ('base','final'):
            for name in FILES[source.name]:
                path=source/stage/name
                if path.is_symlink():raise ValueError('Synthetic fixture must not be a symlink')
                shutil.copyfile(path,root/name)
                (root/name).chmod(0o644)
            git('add','--all');git('-c','commit.gpgsign=false','commit','-qm','Synthetic '+stage)
        yield str(root)


def transcript(reference,sid):
    if not reference.startswith('synthetic:'):return None
    root=fixture_root(reference)
    # These are authored fixture IDs, not arbitrary filesystem paths.
    if sid not in {'synthetic-checkout-a','synthetic-checkout-b','synthetic-csv'}:return None
    path=root/(sid+'.jsonl')
    return path if path.exists() else None
