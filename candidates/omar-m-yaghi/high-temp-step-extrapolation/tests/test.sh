#!/bin/bash
set -eu
exec python3 -E -B "$(dirname "$0")/test_outputs.py"
