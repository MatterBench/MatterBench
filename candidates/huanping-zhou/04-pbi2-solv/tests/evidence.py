"""Read untrusted, normalized measurements and their original, inert artifacts."""
from verify import checked, digest, OUT, read_json
from records import raw,file_hash
import numpy as np


def file(name):
    p=raw(name)
    checked(p.stat().st_size>0, "Empty artifact: "+str(name))
    return p


def object_file(name):
    obj=read_json(file(name))
    checked(type(obj) is dict,"Expected a JSON object: "+str(name))
    return obj


def file_id(name):
    return file_hash(file(name).relative_to(OUT).as_posix())


def verify_tree(folder, expected):
    path=(OUT/folder)
    checked(path.is_dir() and digest(path)==expected,"Inconsistent inventory: "+folder)


def original(values):
    if isinstance(values,dict):
        forbidden={"platform_errors","violations","reward","points","passed","checks","score","eligible",
                   "process","total","run_state","efficiency_eligible","elapsed_sec","T10","timing_events"}
        checked(not forbidden.intersection(values),"Submit measurements, not status or scores")
        for v in values.values():
            original(v)
    elif isinstance(values,list):
        for v in values:
            original(v)
    elif isinstance(values,str):
        checked(not values.startswith("@derived/"),"Reserved path")
    elif isinstance(values,float):
        checked(bool(np.isfinite(values)),"Nonfinite measurement")


def positions(name):
    with file(name).open(encoding="utf-8-sig") as f:
        n=int(next(f))
        next(f)
        rows=[next(f).split() for _ in range(n)]
        checked(n>0 and all(len(r)>=4 for r in rows) and not f.read().strip(),"Expected a single XYZ geometry")
    symbols=[r[0] for r in rows]
    xyz=np.asarray([r[1:4] for r in rows],dtype=float)
    checked(np.isfinite(xyz).all(),"Nonfinite geometry")
    return symbols,xyz


def logged(name):
    """Ensure that a raw calculation record is present and nonempty."""
    p=file(name)
    with p.open("rb") as fp:
        checked(bool(fp.read(8192).strip()), "Missing calculation output")
    return file_id(name)


def csvrows(name):
    import csv
    with file(name).open(encoding="utf-8-sig",newline="") as fp:
        rows=list(csv.DictReader(fp,strict=True))
    checked(bool(rows),"Empty table")
    return rows

def source_values(sources, logs, hartree=2625.4996394799):
    """Resolve line and column references against the original engine output."""
    import re
    from records import stream,FLOAT,number
    required={}
    for field,refs in sources.items():
        for j,(label,line,k,unit) in enumerate(refs):
            checked(type(line) is int and line>=1 and type(k) is int and k>=0,"Invalid measurement address")
            required.setdefault(logs[label],{}).setdefault(line,[]).append((field,j,k,unit))
    found={k:[None]*len(v) for k,v in sources.items()}
    factor={"kJ/mol":1.0,"Eh":hartree,"kcal/mol":4.184,"cm-1":1.0,"K":1.0}
    for log,rows in required.items():
        with stream(log) as f:
            for i,line in enumerate(f,1):
                if i not in rows:
                    continue
                values=re.findall(FLOAT,line)
                for key,j,col,unit in rows[i]:
                    checked(unit in (("cm-1",) if key=="frequencies_cm" else ("K",) if key=="temperature_K"
                                     else ("kJ/mol","Eh","kcal/mol")),"Incompatible native units")
                    found[key][j]=number(values[col])*factor[unit]
    checked(all(v and None not in v for v in found.values()),"Missing original measurement")
    return {k:v if k=="frequencies_cm" else v[0] for k,v in found.items()}
