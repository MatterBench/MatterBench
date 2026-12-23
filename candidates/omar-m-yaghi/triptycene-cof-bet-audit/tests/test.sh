#!/bin/bash
set -eu
exec python3 -EB "$(dirname "$0")/test_outputs.py"
