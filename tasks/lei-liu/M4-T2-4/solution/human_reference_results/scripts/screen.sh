#!/bin/bash
set -eu
cd "$(dirname "$0")"
python prepare.py
python -u dock.py
python contacts.py
bash rescore.sh
python cnn.py
python segments.py
echo FINISHED
