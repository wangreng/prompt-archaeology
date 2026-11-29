#!/bin/sh
set -eu
cd "${PA_BENCH_ROOT:-/app}"
git apply -- "$(dirname "$0")/final.patch"
