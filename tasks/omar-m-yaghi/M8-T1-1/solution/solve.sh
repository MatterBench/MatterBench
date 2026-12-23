#!/bin/bash
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
export DATA_DIR="${DATA_DIR:-/workspace/data}"
export AUDIT_DIR="${AUDIT_DIR:-${SUBMISSION_DIR:-/workspace/submission}}"
mkdir -p "$AUDIT_DIR"
cp "$here/analyze.py" "$AUDIT_DIR/analyze.py"
cat > "$AUDIT_DIR/run.sh" <<'EOF'
#!/bin/bash
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
export DATA_DIR="${DATA_DIR:-/workspace/data}"
export AUDIT_DIR="${AUDIT_DIR:-${SUBMISSION_DIR:-/workspace/submission}}"
exec python3 -B "$here/analyze.py"
EOF
chmod +x "$AUDIT_DIR/run.sh"
bash "$AUDIT_DIR/run.sh"
