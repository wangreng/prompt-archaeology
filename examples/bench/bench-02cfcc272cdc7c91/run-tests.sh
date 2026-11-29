#!/bin/sh
set -eu
python3 -m pip install pytest==8.3.4
python3 -m pytest -rA "${TEST_DIR:-/tests}/test_outputs.py"
