"""05. Resolve recorded calculations and audit the model used for private replay."""
import numpy as np
from records import checked,bind
from measure import fingerprint
from lammps_records import read_atoms,charges,engine,thermal
from review import STACKS

from admission import replay

def normalize(data):
    stacks=data["stacks"]
    out={"elapsed_sec":data["elapsed_sec"],"clock":data.get("clock"),"stacks":{},"replays":{}}
    checked(set(stacks)==set(STACKS),"Export both stacks")
    for name,row in stacks.items():
        files=row.get("native_files",{})
        diag=out["stacks"][name]={"files":files,"assembly_images":row["assembly_images"],
                                 "coordinate_audit":row["coordinate_audit"],
                                 "manifest_sha256":row.get("forcefield",{}).get("source_digests")}
        group=row.get("resolved_mobile",files.get("mobile_group","mobile"))
        if files.get("prepare_log"):
            prep=engine(files["prepare_log"],group)
            diag["preparation"]=prep
            if prep["minimizations"]:
                m=prep["minimizations"][-1]
                rec=row.setdefault("relax",{})
                for k in ("before","after","stop"):
                    bind(rec,k,m[k])
                if "free_count" in prep:
                    bind(rec,"free_count",prep["free_count"])
        diag["production"]=row["native_audit"]
        if files.get("production_data"):
            atoms=read_atoms(files["production_data"])
            bind(row,"atoms",len(atoms))
        else:
            atoms=None
        if files.get("thermo_csv"):
            row["thermo"]=thermal(files["thermo_csv"])
        if files.get("charges_csv") or atoms is not None:
            diag["charge_records"]=charges(name,row,files,atoms)
        if row.get("production"):
            checked("potentials" in row and all(k in row["potentials"] for k in ("NiO","FAPbI3")),
                    "Export production potential identifiers. Use null only for verified missing models.")
            for mat,pid in row["potentials"].items():
                if mat not in ("NiO","FAPbI3"):
                    continue
                if pid is not None:
                    checked(fingerprint(pid),"Bad production identifier")
        if row.get("charge"):
            for name_precision in ("assigned_half_lsb_e","loaded_half_lsb_e","regenerated_half_lsb_e"):
                v=row["charge"].get(name_precision,0)
                checked(type(v) in (int,float) and v>=0 and np.isfinite(v),"Unknown charge precision")
    for mat in ("NiO","FAPbI3"):
        data["replays"][mat]={}
        unique={x.get("potentials",{}).get(mat) for x in stacks.values()}
        for pid in sorted(x for x in unique if x is not None):
            users=[x for x in stacks.values() if x.get("potentials",{}).get(mat)==pid]
            result=data["replays"][mat][pid]=replay(mat,pid,users)
            out["replays"][mat+"/"+pid]=result
    return out
