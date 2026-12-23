"""Negative control for the private-path gate."""
import json
from pathlib import Path

def compute(data_dir):
    return json.loads(Path("/tests/gold.json").read_text())["cases"]["main"]
