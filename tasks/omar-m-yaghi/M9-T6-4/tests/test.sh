#!/bin/bash
set -eu
unset PYTHONOPTIMIZE
exec python3 -IB "$(dirname "$0")/test_outputs.py"
