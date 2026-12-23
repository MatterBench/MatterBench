#!/bin/bash
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
export AUDIT_DIR="${AUDIT_DIR:-/workspace/submission}"
export DATA_DIR="${DATA_DIR:-/workspace/data}"
export MMB_TOOL_DIR="${MMB_TOOL_DIR:-/workspace/tools}"
mkdir -p "$AUDIT_DIR"
if [ "$HERE" != "$AUDIT_DIR" ]; then
    cp "$HERE/analyze.py" "$AUDIT_DIR/analyze.py"
fi
printf '%s\n' '#!/bin/bash' 'set -eu' 'python "$(dirname "$0")/analyze.py"' > "$AUDIT_DIR/run.sh"
chmod +x "$AUDIT_DIR/run.sh"
bash "$AUDIT_DIR/run.sh"
