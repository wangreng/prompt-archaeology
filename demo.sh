#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if ! test -x .venv/bin/pa; then
  if command -v uv >/dev/null 2>&1; then
    uv sync --frozen
  else
    python3 -m venv .venv
    .venv/bin/python -m pip install --disable-pip-version-check -e .
  fi
fi
exec .venv/bin/pa serve --store demo/store "$@"
