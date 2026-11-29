#!/bin/sh
set -u
mkdir -p /logs/verifier
printf 0 > /logs/verifier/reward.txt
if python3 /tests/test_outputs.py; then
  printf 1 > /logs/verifier/reward.txt
else
  exit 1
fi
