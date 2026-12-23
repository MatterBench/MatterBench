#!/bin/sh
set -eu
exec bash "$(dirname "$0")/run_all.sh" "$@"
