#!/bin/bash
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
export AUDIT_DIR=/workspace/submission
exec python3 -E -s -B "$HERE/test_outputs.py"
