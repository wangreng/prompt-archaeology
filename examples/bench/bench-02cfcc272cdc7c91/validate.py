#!/usr/bin/env python3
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
