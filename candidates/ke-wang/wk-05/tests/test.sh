#!/bin/bash
set -euo pipefail
exec python3 -I -B "$(dirname "$0")/test_outputs.py"
