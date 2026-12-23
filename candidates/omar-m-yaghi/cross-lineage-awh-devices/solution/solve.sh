#!/bin/bash
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
export PAPERS_DIR="${PAPERS_DIR:-/app/papers}"
export DATA_DIR="${DATA_DIR:-/app/data}"
export AUDIT_DIR="${AUDIT_DIR:-/app/work}"
python3 "$HERE/analyze.py"
