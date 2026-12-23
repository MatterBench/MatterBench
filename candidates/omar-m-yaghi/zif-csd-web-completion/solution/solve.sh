#!/bin/bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
export DATA_DIR="${DATA_DIR:-/app/data}"
export AUDIT_DIR="${AUDIT_DIR:-/app/work}"
mkdir -p "$AUDIT_DIR"
if [[ ! "$here/analyze.py" -ef "$AUDIT_DIR/analyze.py" ]]; then
    cp "$here/analyze.py" "$AUDIT_DIR/analyze.py"
fi
if [[ ! "$0" -ef "$AUDIT_DIR/run.sh" ]]; then
    cp "$0" "$AUDIT_DIR/run.sh"
    chmod +x "$AUDIT_DIR/run.sh"
fi
exec "${MMB_PYTHON_EXE:-python3}" "$AUDIT_DIR/analyze.py"
