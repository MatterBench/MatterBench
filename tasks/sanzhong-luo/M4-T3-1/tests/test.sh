#!/usr/bin/env bash
set -euo pipefail
mkdir -p /logs/verifier
chmod 700 /tests
python3 /tests/verify.py /tests/verify_spec.json /workspace/submission /logs/verifier/reward.json
