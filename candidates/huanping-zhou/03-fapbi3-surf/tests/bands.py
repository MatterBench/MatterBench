"""Choose one physical reference from the state-resolved spectrum of each slab."""
from pathlib import Path
import re
import numpy as np
from records import checked,stream,FLOAT,number
from cp2k_source import DFT,ON,base,main_path,congruent,electron_count
from measure import equal_array,near
from intake import HA


def native_mesh(job):
    cfg=job["cfg"]
    path=DFT+"/KPOINTS"
    if not cfg.sections.get(path):
        return 1
    scheme=cfg.one(path,"SCHEME","GAMMA").upper().split()
    if scheme[0]=="GAMMA":
        return 1
    count=job["meta"].get("nkp")
    if count is not None:
        return count
    if scheme[0]=="GENERAL":
        return sum(k=="KPOINT" for k,v in cfg.fields[path])
    if len(scheme)==4 and all(t.isdigit() for t in scheme[1:]):
        return int(np.prod([int(i) for i in scheme[1:]]))
    return None


def kp_dump(path,job,spins):
    cfg=job["cfg"]
    checked(cfg.printed("MO_KP",path),"Unlinked k-point orbital file")
    bands={}
    collecting=None
    mesh=nmo=None
    checked_atoms=False
    checked_cell=False
    with stream(main_path(path)) as f:
        checked("CP2K_KPOINT_MO_DUMP" in next(f),"Unexpected MO_KP header")
        checked("hartree" in next(f).lower(),"Unknown MO_KP energy scale")
        for raw in f:
            line=raw.strip()
            if line.startswith("#"):
                collecting=None
                if line.startswith("# DIMENSIONS"):
                    n,s,_,mesh=map(int,line.split("=")[-1].split())
                    checked(s==spins and mesh>0 and n==len(job["geometry"][0]),"Inconsistent MO_KP dimensions")
                elif line.startswith("# NMO "):
                    nmo=int(line.split("=")[-1])
                elif line.startswith("# CELL_VECTORS"):
                    cell=np.asarray([[number(v) for v in next(f).split()] for _ in range(3)])
                    checked_cell=equal_array(cell,cfg.cell)
                elif line.startswith("# ATOM_LIST"):
                    rows=[next(f).split() for _ in job["geometry"][0]]
                    actual=([r[1].capitalize() for r in rows],
                            np.asarray([[number(v) for v in r[4:7]] for r in rows]))
                    checked_atoms=congruent(actual,job["geometry"],cfg.cell,2e-6)
                elif line.startswith("# BEGIN_KPOINT_SPIN"):
                    key=tuple(map(int,line.split("=")[-1].split()))
                    checked(key not in bands,"Repeated k-point/spin channel")
                    bands[key]=[[],[]]
                elif line.startswith(("# EIGENVALUES","# OCCUPATIONS")):
                    checked(bands,"Missing k-point/spin identifier")
                    collecting=bands[key][int(line.startswith("# OCCUPATIONS"))]
            elif collecting is not None and line:
                collecting.extend(number(v) for v in line.split())
    checked(checked_atoms and checked_cell and mesh and
            set(bands)=={(k,s) for k in range(1,mesh+1) for s in range(1,spins+1)},
            "Incomplete or unrelated MO_KP table")
    if job["meta"].get("nkp"):
        checked(mesh==job["meta"]["nkp"],"K-point mesh differs from log")
    elif native_mesh(job)==1:
        checked(mesh==1,"K-point mesh differs from input")
    result=[]
    for energies,occ in bands.values():
        checked(energies and len(energies)==len(occ)==nmo,"Mismatched level and occupation table")
        result.append([(e*HA,o) for e,o in zip(energies,occ)])
    return result


def orbital_tables(job,files,spins):
    cfg=job["cfg"]
    tables=[]
    mu=[]
    nk=native_mesh(job)
    # Each separate spin file must be identifiable independently of its list position.
    checked(nk and nk>0,"Cannot resolve the k-point mesh")
    if spins==2 and len(files)>1:
        labels=[re.findall(r"(?:^|[-_.])(ALPHA|BETA)(?=[-_.]|$)",base(p).upper()) for p in files]
        checked(all(labels) and sorted(label[-1] for label in labels)==sorted(["ALPHA","BETA"]*nk),
                "Use one native alpha and one beta file per k point")
    for path in files:
        if path!=job["log"]:
            checked(cfg.printed("PDOS",path),"Unlinked electronic level output")
        blocks=[]
        reading=False
        fermi=None
        with stream(main_path(path)) as f:
            for line in f:
                m=re.search(r"E\s*\(\s*Fermi\s*\)\s*=\s*("+FLOAT+r")\s*(a\.u\.|eV|Ha)",line,re.I)
                if m:
                    fermi=number(m[1])*(1 if m[2].lower()=="ev" else HA)
                if re.search(r"\b(?:MO|Band)\b.*(?:Eigenvalue|Energy).*Occup",line,re.I):
                    checked(re.search(r"a\.u\.|Hartree|\beV\b|\bHa\b",line,re.I),"Unknown MO units")
                    factor=1. if re.search(r"\beV\b",line,re.I) else HA
                    last=0
                    table=[]
                    blocks.append(table)
                    reading=True
                    continue
                if reading:
                    row=re.sub(r"^\s*MO\|\s*","",line,flags=re.I).split()
                    if len(row)>=3 and row[0].isdigit():
                        checked(int(row[0])==last+1,"Non-consecutive band numbers")
                        last=int(row[0])
                        table.append((number(row[1])*factor,number(row[2])))
                    elif table:
                        reading=False
        checked(blocks and all(blocks),"No native level/occupation table")
        if fermi is not None:
            mu.append(fermi)
        if nk==1 and len(files)==spins:
            tables.append(blocks[-1])
        else:
            tables.extend(blocks)
    checked(nk and len(tables)==nk*spins,"Retain all sampled k points and spin channels")
    return tables,mu


def levels(job,w):
    cfg=job["cfg"]
    files=w.get("level_files") or [job["log"]]
    checked(isinstance(files,list) and len(set(files))==len(files) and "weights" not in w,
            "Identify each orbital source once and omit orbital weights")
    spins=2 if cfg.one(DFT,"UKS UNRESTRICTED_KOHN_SHAM SPIN_POLARIZED","F").upper() in ON else 1
    if len(files)==1 and Path(base(files[0])).suffix.lower()==".mokp":
        tables=kp_dump(files[0],job,spins)
        mu=[]
    else:
        tables,mu=orbital_tables(job,files,spins)
    capacity=2/spins
    levels=np.array([e for block in tables for e,o in block])
    occ=np.array([o for block in tables for e,o in block])
    checked(equal_array(w["levels"],levels) and equal_array(w["occupation"],occ) and
            np.all((0<=occ)&(occ<=capacity)) and np.any(occ>0),
            "Occupation or energy table differs from CP2K")
    if np.any((occ>0)&(occ<capacity)):
        value=job["meta"].get("fermi")
        if value is None:
            checked(len(mu)==len(files) and all(near(x,mu[-1]) for x in mu),
                    "No single native Fermi energy for the final electronic state")
            value=mu[-1]
        checked(w["reference"]=="fermi" and near(w.get("fermi_eV"),value),
                "Fractional occupation requires the native Fermi energy")
        kind="fermi"
    else:
        if len(tables)==spins:
            checked(int(occ.sum())==electron_count(job),"Incomplete set of occupied levels")
        checked(all(any(o==0 for _,o in block) for block in tables),
                "Include unoccupied bands at every sampled k point and spin")
        vbm=float(levels[occ==capacity].max())
        cbm=float(levels[occ==0].min())
        checked(w["reference"]=="midgap" and cbm>vbm,
                "A midgap reference requires a resolved positive global gap")
        value=(vbm+cbm)/2
        w.update(vbm_native_eV=vbm,cbm_native_eV=cbm)
        kind="midgap"
    w.update(reference=kind,reference_eV_native=float(value),level_blocks=len(tables),
             reference_rule="native_occupations",levels=levels.tolist(),occupation=occ.tolist())
