#!/usr/bin/env bash
set -euo pipefail
exec python -IB "$(dirname "$0")/test_outputs.py"
