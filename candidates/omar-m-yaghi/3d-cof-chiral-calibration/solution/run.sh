#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec "${MMB_PYTHON_EXE:-python3}" analyze.py
