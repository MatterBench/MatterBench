#!/bin/bash
set -eu
cd "$(dirname "$0")"
python export.py
test "$(grep -c '^\$\$\$\$' poses.sdf)" = 288
"$GNINA" --score_only --receptor run/protein.pdbqt --ligand poses.sdf --out rescored.sdf --cnn_scoring rescore --seed 1709 --cpu 4 >gnina.log 2>&1
