#!/usr/bin/env bash
set -eu
umask 077
exec python3 -IB "$(dirname "$0")/test_outputs.py"
