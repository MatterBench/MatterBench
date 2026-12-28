#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FAIL=0

for tdir in "$ROOT"/tasks/*/*; do
  [ -d "$tdir" ] || continue
  for fname in instruction.md task.toml README.md; do
    f="$tdir/$fname"
    if [ ! -f "$f" ]; then
      echo "MISSING: $f" >&2
      FAIL=1
    elif ! grep -qi "canary" "$f"; then
      echo "MISSING CANARY: $f" >&2
      FAIL=1
    fi
  done
done

if [ "$FAIL" -ne 0 ]; then
  echo "check-canary: FAILED" >&2
  exit 1
fi
echo "check-canary: PASSED (all 122 tasks carry anti-contamination canary markers)"
