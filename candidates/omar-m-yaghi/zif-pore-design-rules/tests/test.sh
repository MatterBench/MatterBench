#!/bin/bash
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "${PYTHON_BIN:-python3}" "$HERE/test_outputs.py"
