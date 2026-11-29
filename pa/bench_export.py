"""Self-contained Harbor + legacy Terminal-Bench export; oracle excluded from image."""
from pathlib import Path, PurePosixPath
import io
import json
import os
import shutil
import tarfile
import tempfile

from .bench import git, redact


def snapshot(repo, rev):
    files = {}
    with tarfile.open(fileobj=io.BytesIO(git(repo, 'archive', '--format=tar', rev))) as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            if path.is_absolute() or '..' in path.parts or member.issym() or member.islnk():
                raise ValueError('Unsafe repository archive path or symlink')
            if member.isdir(): continue
            if not member.isfile() or member.size > 5_000_000:
                raise ValueError('Unsupported repository entry or large file')
            data = archive.extractfile(member).read()
            try:
                text = data.decode('utf-8')
            except UnicodeDecodeError:
                raise ValueError('Binary content requires manual privacy review') from None
            if redact(text) != text or any(part in ('.env', '.ssh', '.aws') for part in path.parts):
                raise ValueError('Potential secret in repository; export refused')
            files[str(path)] = (data, member.mode)
    return files


VALIDATOR = '''#!/usr/bin/env python3
"""Runs project code locally: inspect a private export before invoking this runner."""
import os, pathlib, shutil, subprocess, sys, tempfile
root = pathlib.Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as temporary:
    work = pathlib.Path(temporary)/'repo'
    shutil.copytree(root/'environment/repo', work)
    env = dict(os.environ, PA_BENCH_ROOT=str(work), PA_BENCH_TESTS=str(root/'tests'))
    check = [sys.executable, str(root/'tests/test_outputs.py')]
    empty = subprocess.run(check, cwd=work, env=env, capture_output=True).returncode
    oracle = subprocess.run(['sh', str(root/'solution/solve.sh')], cwd=work, env=env, capture_output=True)
    fixed = subprocess.run(check, cwd=work, env=env, capture_output=True).returncode if oracle.returncode == 0 else 1
    print('empty=' + ('FAIL' if empty else 'PASS') + ' oracle=' + ('PASS' if fixed == 0 else 'FAIL'))
    sys.exit(0 if empty != 0 and fixed == 0 else 1)
'''


def emit(row, out):
    out = Path(out).expanduser().resolve()
    target = out / row['id']
    if target.exists(): raise ValueError('Export target already exists')
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = Path(tempfile.mkdtemp(prefix='.bench-', dir=out))
    def write(name, text):
        path = temporary/name; path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        path.write_text(text); path.chmod(0o600)
    try:
        # A review bundle is explicitly not a runnable benchmark.
        write('review.json', json.dumps(row,ensure_ascii=False,indent=2)+'\n')
        if row['status'] == 'needs-evidence':
            write('README.md', 'Needs evidence: no bounded, identifiable before/after commit pair.\nNo runnable benchmark was fabricated.\n')
        else:
            before = snapshot(row['repo'],row['base_commit'])
            after = snapshot(row['repo'],row['final_commit'])
            changed = {p: after.get(p) for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
            if not changed or len(changed)>20: raise ValueError('No bounded final diff')
            patch = git(row['repo'],'diff','--binary',row['base_commit'],row['final_commit']).decode()
            if redact(patch)!=patch: raise ValueError('Potential secret in patch')
            for name,(data,mode) in before.items():
                path=temporary/'environment/repo'/name
                path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                path.write_bytes(data);path.chmod(mode & 0o777)
            metadata = dict(instruction=row['instruction'],difficulty=row['difficulty'],category=row['category'],tags=['personal-bench'],parser_name='pytest',max_agent_timeout_sec=900,max_test_timeout_sec=180)
            write('task.yaml',json.dumps(metadata,indent=2)+'\n')  # JSON is valid YAML.
            write('instruction.md',row['instruction']+'\n')
            write('task.toml', 'schema_version = "1.4"\n[task]\nname = "personal/'+row['id']+'"\n[metadata]\ncategory = "software-engineering"\ndifficulty = '+json.dumps(row['difficulty'])+'\n[agent]\ntimeout_sec = 900\n[verifier]\ntimeout_sec = 180\n')
            docker = 'FROM python:3.12.8-slim-bookworm\nRUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*\nWORKDIR /app\nCOPY repo/ /app/\n'
            write('environment/Dockerfile', '# Snapshot pinned to '+row['base_commit']+'\n'+docker)
            write('Dockerfile', '# Legacy Terminal-Bench build context\n'+docker.replace('COPY repo/', 'COPY environment/repo/'))
            write('docker-compose.yaml', 'services:\n  client:\n    build: .\n    image: ${T_BENCH_TASK_DOCKER_CLIENT_IMAGE_NAME}\n    container_name: ${T_BENCH_TASK_DOCKER_CLIENT_CONTAINER_NAME}\n    command: ["sh", "-c", "sleep infinity"]\n    environment:\n      - TEST_DIR=${T_BENCH_TEST_DIR}\n    volumes:\n      - ${T_BENCH_TASK_LOGS_PATH}:${T_BENCH_CONTAINER_LOGS_PATH}\n      - ${T_BENCH_TASK_AGENT_LOGS_PATH}:${T_BENCH_CONTAINER_AGENT_LOGS_PATH}\n')
            write('solution/final.patch',patch)
            write('solution/solve.sh','#!/bin/sh\nset -eu\ncd "${PA_BENCH_ROOT:-/app}"\ngit apply -- "$(dirname "$0")/final.patch"\n')
            # Legacy harness copies/runs solution.sh alone, so embed the patch there.
            write('solution.sh', '#!/bin/sh\nset -eu\ncd "${PA_BENCH_ROOT:-/app}"\ngit apply - <<\'PA_FINAL_PATCH\'\n'+patch+'PA_FINAL_PATCH\n')
            expected = {p: None if value is None else value[0].decode() for p,value in changed.items()}
            write('tests/commands.json',json.dumps(row['commands'])+'\n')
            write('tests/expected.json',json.dumps(expected,indent=2)+'\n')
            write('tests/hidden_requirements.json',json.dumps(row['hidden_requirements'],ensure_ascii=False,indent=2)+'\n')
            write('tests/test_outputs.py', '''import json, os, subprocess
from pathlib import Path

def test_final_outcome():
    root = Path(os.environ.get('PA_BENCH_ROOT', '/app'))
    expected = json.loads(Path(__file__).with_name('expected.json').read_text())
    assert expected, 'No outcome assertions'
    for name, content in expected.items():
        path = root / name
        if content is None:
            assert not path.exists(), name
        else:
            assert path.is_file() and path.read_text() == content, name

def test_recorded_commands():
    root = Path(os.environ.get('PA_BENCH_ROOT', '/app'))
    commands = json.loads(Path(__file__).with_name('commands.json').read_text())
    for argv in commands:
        subprocess.run(argv, cwd=root, check=True, timeout=120)

if __name__ == '__main__':
    test_final_outcome()
    test_recorded_commands()
''')
            write('tests/test.sh','#!/bin/sh\nset -u\nmkdir -p /logs/verifier\nprintf 0 > /logs/verifier/reward.txt\nif python3 /tests/test_outputs.py; then\n  printf 1 > /logs/verifier/reward.txt\nelse\n  exit 1\nfi\n')
            write('run-tests.sh','#!/bin/sh\nset -eu\npython3 -m pip install pytest==8.3.4\npython3 -m pytest -rA "${TEST_DIR:-/tests}/test_outputs.py"\n')
            write('validate.py', VALIDATOR)
            write('README.md','Personal bench candidate; review before evaluating models.\n\nHarbor 1.4 is the current format; legacy Terminal-Bench files are also included.\nThe image contains only the base snapshot, never solution or tests.\nRun `python3 validate.py` for local empty/oracle checks (executes repository code).\nDocker is optional; local checks do not prove container dependency completeness.\n\nVerifier uses exact changed-file outcomes, so alternative correct implementations may fail.\nCorrections are retained only in tests/hidden_requirements.json for manual verifier review;\nprose requirements are not automatically executable assertions. Matched successful plain test commands are replayed without a shell.\nThe generic Python/git image may need project-specific pinned dependencies.\n')
        temporary.rename(target)
        return target
    finally:
        if temporary.exists(): shutil.rmtree(temporary)
