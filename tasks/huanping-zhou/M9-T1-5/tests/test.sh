#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python -I -B test_outputs.py
