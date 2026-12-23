#!/bin/bash
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
exec python3 -B "$here/run_tests.py"
