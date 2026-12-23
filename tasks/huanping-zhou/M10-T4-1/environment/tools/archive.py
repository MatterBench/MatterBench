"""Prepare a portable file inventory. This does not attest elapsed time or external activity."""
import argparse
import json
import hashlib
from pathlib import Path


def checksum(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def collect(root):
    h = hashlib.sha256()
    for p in sorted(root.rglob("*"),key=lambda f:f.relative_to(root).as_posix()):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise ValueError("Use regular files and directories only")
        if p.is_file():
            h.update(json.dumps([p.relative_to(root).as_posix(),checksum(p)],separators=(",",":")).encode("ascii")+b"\n")
    return h.hexdigest()


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    parser.add_argument("--save",type=Path,help="Write the digest to a NEW text file outside the tree")
    a=parser.parse_args()
    if not a.path.exists() or a.path.is_symlink():
        parser.error("Invalid path")
    result=collect(a.path) if a.path.is_dir() else checksum(a.path)
    if a.save:
        if a.save.resolve().is_relative_to(a.path.resolve()):
            parser.error("Store the digest outside the hashed tree")
        with a.save.open("x",encoding="ascii") as f:
            f.write(result+"\n")
    print(result)
