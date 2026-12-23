"""Associate both interfaces with their original measurement files."""
from gzip import BadGzipFile
from zipfile import BadZipFile
from zlib import error as ZlibError
import numpy as np
from evidence import checked,object_file,file_id,logged,file
from records import bind,derived,coordinate_tolerance
from verify import OUT,BASE,LOG
from review import STACKS


def parameter_digest(path):
    if not path:
        return None
    try:
        return file_id(path)
    except (ValueError,TypeError):
        return None


def compare_assembly(computed,reported,tol,residuals=None):
    """An in-plane image change cannot move a slab along its normal or split a molecule."""
    tol=coordinate_tolerance(tol)
    ab=computed["ab_A"]
    checked(ab.shape==(2,3) and np.isfinite(ab).all() and np.linalg.matrix_rank(ab)==2
            and reported["ab_A"].shape==ab.shape and
            np.allclose(ab,reported["ab_A"],atol=tol,rtol=0),"Different assembly cell")
    if "atom_ids" in reported:
        checked(reported["atom_ids"].dtype.kind in "iu" and
                np.array_equal(computed["atom_ids"],reported["atom_ids"]),"Assembly ID order changed")
    inverse=np.linalg.pinv(ab)
    counts={}
    for key in ("sam_A","nio_A","pvk_A"):
        a,b=computed[key],reported[key]
        checked(a.shape==b.shape and b.dtype.kind in "fiu" and np.isfinite(b).all(),
                "Invalid assembly coordinates for "+key)
        delta=b.astype(float)-a
        images=np.rint(delta@inverse)
        if key=="sam_A":
            checked(np.all(images==images[:,:1,:]),"Molecule split across periodic images")
        residual=delta-images@ab
        maximum=float(np.max(np.abs(residual)))
        checked(np.isfinite(maximum) and maximum<=tol,
                f"Assembly differs from native coordinates for {key} (max {maximum:.10g} A, limit {tol:.10g} A)")
        if residuals is not None:
            residuals[key]=maximum
        counts[key]=int(np.count_nonzero(np.any(images!=0,axis=-1)))
    return counts


def outer_atoms(row):
    outer=row.get("outer_ids",[])
    checked(type(outer) is list,"Expected outer atom IDs")
    if any(isinstance(v,list) for v in outer):
        checked(len(outer)==2 and all(type(x) is list and x for x in outer),"Expected two outer layers")
        row["_declared_layers"]=outer
        outer=outer[0]+outer[1]
    else:
        row.pop("_declared_layers",None)
    for label,seq in (("outer",outer),("fixed",row["fixed_ids"]),("mobile",row["mobile_ids"])):
        checked(type(seq) is list and all(type(i) is int and i>0 for i in seq)
                and len(seq)==len(set(seq)),"Invalid or duplicate "+label+" atom IDs")
    row["outer_ids"]=outer


def prepare(name,row):
    files=row["native_files"]
    row.pop("resolved_mobile",None)
    row.pop("production_sources",None)
    outer_atoms(row)
    row["assembly_images"]={}
    row["coordinate_audit"]={"declared_A":row["precision_A"],
                             "effective_A":coordinate_tolerance(row["precision_A"]),
                             "residual_max_A":{}}
    if files.get("assembly_manifest"):
        from assembly_export import main
        path=file(files["assembly_manifest"])
        data=object_file(files["assembly_manifest"])
        checked(data["stack"]==name and not data.get("trajectory_manifest"),"Separate the trajectory from the mapping")
        for tag in ("initial","production"):
            checked(data[tag]["sam_ids"]==(row["initial_ids"] if tag=="initial" else [m["ids"] for m in row["molecules"]]),
                    "Molecule order changed")
        main(path)
        for tag in ("initial","production"):
            with np.load(LOG/"assembly"/name/(tag+".npz"),allow_pickle=False) as computed, np.load(
                    file(name+"/"+tag+".npz"),allow_pickle=False) as reported:
                residuals={}
                row["assembly_images"][tag]=compare_assembly(computed,reported,row["precision_A"],residuals)
                row["coordinate_audit"]["residual_max_A"][tag]=residuals
    for tag in ("initial","production"):
        path=name+"/"+tag+".npz"
        row[tag]=file_id(path) if (OUT/path).is_file() else None
        if row[tag]:
            with np.load(file(path),allow_pickle=False) as z:
                if tag=="production":
                    bind(row,"ab_A",z["ab_A"].tolist())
                    bind(row,"atoms",len(z["nio_A"])+len(z["pvk_A"])+z["sam_A"].size//3)
                if "atom_ids" in z:
                    ids=z["atom_ids"][-100*STACKS[name]:].reshape(100,-1).tolist()
                    expected=row["initial_ids"] if tag=="initial" else [m["ids"] for m in row["molecules"]]
                    checked(expected==ids,"Bad molecule mapping")
    # Normalized coordinates are never admitted as production evidence.
    row["trajectory"]=None
    row["run_records_verified"]=False
    row["native_audit"]={"status":"missing"}
    row["generator_sha256"]=file_id(row["generator"]) if row.get("generator") else None
    for s in row["stages"]:
        for k in ("log","input","trajectory","start_state","end_state"):
            field=k+"_sha256" if k in ("log","input","trajectory") else k
            if s.get(k+"_file"):
                s[field]=parameter_digest(s[k+"_file"])
            else:
                s.pop(field,None)
    ff=row.get("forcefield",{})
    for k in ("sam_source","cross_source","configured","loaded"):
        ff[k]=parameter_digest(ff.get(k+"_file"))
    # Keep original fingerprints for audit. Normalize only inert JSON values for equality.
    ff["source_digests"]={field:ff[field] for field in ("configured","loaded")}
    from manifest import manifest_digest
    for field in ("configured","loaded"):
        if ff[field]:
            ff[field]=manifest_digest(ff[field+"_file"])
    if row.get("relax"):
        m=row["relax"]
        m["loaded"]=parameter_digest(m.get("loaded_file"))
        if m["loaded"]:
            m["loaded"]=manifest_digest(m["loaded_file"])
    if row.get("charge"):
        q=row["charge"]
        q.pop("source_sha256",None)
        if q.get("source"):
            q["source_sha256"]=file_id(q["source"])
    row["potentials"]={}
    for material in ("NiO","FAPbI3"):
        entry=row.get("bulk",{}).get(material)
        try:
            path=entry["parameter_file"]
            h=file_id(path)
            manifest=object_file(ff["loaded_file"])
            checked(manifest["bulk"][material]==h,"Interaction not in the frozen production manifest")
            row["potentials"][material]=h
        except (TypeError,ValueError,KeyError):
            row["potentials"][material]=None

    if files.get("trajectory_manifest"):
        import native_md
        try:
            row["native_audit"]=native_md.main(name,row)
        except (TypeError,KeyError,ValueError,IndexError,AttributeError,StopIteration,EOFError,
                ArithmeticError,np.linalg.LinAlgError) as exc:
            row["trajectory"]=None
            row["native_audit"]=dict(status="inconsistent",reason=str(exc)[:320] or type(exc).__name__)


def replay(material,pid,users):
    from backend import evaluate,public_check
    with np.load(BASE/"bulk"/material/"labels.npz",allow_pickle=False) as z:
        s,x,cell,steps=(z[k] for k in ("s","x","cell","steps"))
    try:
        audits=[]
        for stack in users:
            entry=stack["bulk"][material]
            checked(file_id(entry["parameter_file"])==pid,"Wrong material model")
            logged(entry["native_log"])
            with np.load(file(entry["same_frame"]),allow_pickle=False) as trial:
                checked(set(trial["s"])==set(s),"Wrong audit material")
            cfg,diff=public_check(entry)
            audits.append(diff)
        e,f,_=evaluate(cfg,s,x,cell,comparison=True)
        checked(e is not None and f is not None,"Energy and all forces required")
    except (TypeError,KeyError,ValueError,ArithmeticError,IndexError,AttributeError,StopIteration,
            EOFError,BadZipFile,BadGzipFile,ZlibError,np.linalg.LinAlgError) as ex:
        # Malformed participant evidence invalidates this potential slot. Missing runtime
        # dependencies and failures of the evaluator must still propagate to verify.py.
        return dict(state="invalid_submission",invalid_reason=(str(ex) or type(ex).__name__)[:200])
    return dict(state="complete",file=derived(E=e,F=f,steps=steps),loaded_sha256=pid,common_frame_errors=audits)


def assemble(record):
    stacks=record["stacks"]
    checked(set(stacks)==set(STACKS),"Both interface inventories are required")
    shared=record.get("bulk",{})
    checked(type(shared) is dict,"Invalid shared bulk inventory")
    for name,row in stacks.items():
        own=row.get("bulk",{})
        checked(type(own) is dict and all(shared[k]==own[k] for k in shared.keys() & own.keys()),
                "Contradictory shared and local bulk records for "+name)
        row["bulk"]={**shared,**own}
        prepare(name,row)
    return dict(stacks=stacks,replays={})
