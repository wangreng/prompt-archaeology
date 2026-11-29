#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if ! test -x .venv/bin/pa; then
  if command -v uv >/dev/null 2>&1; then
    uv sync --frozen
  else
    python3 -c 'import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] < (3, 15) else "Install Python 3.11-3.14 or uv to run this demo.")'
    python3 -m venv .venv
    .venv/bin/python -m pip install --disable-pip-version-check -e .
  fi
fi
exec .venv/bin/pa serve --store demo/store "$@"
