#!/bin/bash
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
out="${AUDIT_DIR:-/app/work}"
mkdir -p "$out"
cp "$here/analyze.py" "$here/run.sh" "$out/"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) ;;
  *) chmod +x "$out/run.sh" ;;
esac
export AUDIT_DIR="$out"
exec "${MMB_BASH:-bash}" "$out/run.sh"
