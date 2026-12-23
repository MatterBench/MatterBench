#!/bin/bash
set -eu
exec python3 -I "$(dirname "$0")/test_outputs.py"
