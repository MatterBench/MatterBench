"""Prepare the geometric arrays from captured LAMMPS full-style data and atom maps."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
from records import raw,checked
from verify import read_json
from verify import LOG
from lammps_records import read_atoms
from review import STACKS

def main(path):
    info=read_json(path)
    name=info["stack"]
    checked(name in STACKS,"Unknown interface")
    dest=LOG/"assembly"/name
    checked(not info.get("trajectory_manifest"),"Separate the trajectory from the assembly manifest")
    dest.mkdir(parents=True,exist_ok=False)
    for tag in ("initial","production"):
        if not info.get(tag):
            continue
        meta=info[tag]
        data=read_atoms(meta["data"])
        ids=[*meta["nio_ids"],*meta["pvk_ids"],*sum(meta["sam_ids"],[])]
        checked(len(ids)==len(set(ids)) and set(ids)==set(data),"Assembly ID mismatch")
        ab=np.array(meta["ab_A"],dtype=float)
        checked(ab.shape==(2,3) and np.linalg.matrix_rank(ab)==2,"Cell")
        sam=np.asarray([[data[i][-1] for i in m] for m in meta["sam_ids"]])
        checked(sam.shape==(100,STACKS[name],3),"SDF mapping")
        # The export derives the lattice image offsets from covalent connectivity.
        if "images" in meta:
            images=np.asarray(meta["images"])
            checked(images.dtype.kind in "iu" and images.shape==sam.shape[:2]+(2,),"Image layout")
            sam=sam+images@ab
        else:
            checked(meta.get("molecules_whole") is True,"Unwrap by connectivity before export")
        with (dest/(tag+".npz")).open("xb") as f:
            np.savez(f,ab_A=ab,sam_A=sam,nio_A=[data[i][-1] for i in meta["nio_ids"]],
                     pvk_A=[data[i][-1] for i in meta["pvk_ids"]],atom_ids=ids)

if __name__=="__main__":
    main(raw(sys.argv[1]))
