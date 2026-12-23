#!/bin/bash
set -eu
exec python3 -B "$(dirname "$0")/test_outputs.py"
