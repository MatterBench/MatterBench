#!/usr/bin/env bash
set -euo pipefail
export MMB_DATA_DIR=/workspace/data
python3 -I "$(dirname "$0")/analyze.py" /workspace/submission/report.json
