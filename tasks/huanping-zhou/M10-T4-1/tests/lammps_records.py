"""Parse standard LAMMPS full-style data and literal metal/real runtime records."""
import csv
import numpy as np
from records import number,stream,bind,checked,raw,file_hash,derived
from measure import BASE
from verify import read_json

def read_atoms(path):
    rows={}
    in_atoms=False
    n=None
    with stream(path) as lines:
        for line in lines:
            t=line.split("#",1)[0].split()
            if not t:
                continue
            if not in_atoms:
                if t[-1]=="atoms" and len(t)==2:
                    n=int(t[0])
                if t[0]=="Atoms":
                    in_atoms=True
                continue
            if not t[0].isdigit():
                break
            idx=int(t[0])
            checked(idx not in rows and len(t) in (7,10),"Expected unique full-style atom IDs")
            rows[idx]=(int(t[1]),int(t[2]),t[3],list(map(number,t[4:7])))
    checked(n==len(rows) and n>0,"Missing LAMMPS atoms")
    return rows

def force_pair(coarse,thermal,scale):
    """Cross-check the printed intervals, using the more precise native value."""
    from decimal import Decimal
    def interval(token):
        v=Decimal(token.lower().replace("d","e"))
        checked(v.is_finite() and -350<=v.as_tuple().exponent<=310,"Invalid native force")
        return v,Decimal(5).scaleb(v.as_tuple().exponent-1)
    a,ea=interval(coarse)
    b,eb=interval(thermal)
    checked(abs(a-b)<=ea+eb,"Thermo forces contradict the minimization summary")
    return number(thermal if eb<ea else coarse)*scale


def engine(path,mobile="mobile"):
    report={"runs":[],"minimizations":[]}
    units=dt=bath=None
    last={}
    minimizing=False
    columns=None
    samples=[]
    completed=None
    with stream(path) as lines:
        for rawline in lines:
            line=rawline.split("#",1)[0].strip()
            tok=line.split()
            if not tok:
                continue
            if tok[0]=="units":
                units=tok[1]
                checked(units in ("metal","real"),"Expected metal or real units")
                report["units"]=units
            if tok[0]=="read_data" and len(tok)>=2 and tok[1]!="CPU":
                report["data"]=tok[1]
            if tok[0]=="special_bonds":
                report["special_bonds"]=tok[1:]
            if tok[0]=="fix" and len(tok)>3 and tok[3] in ("shake","rattle","rigid","rigid/small"):
                report.setdefault("constraints",[]).append(tok[1:])
            if tok[0]=="timestep" and len(tok)>1 and "$" not in tok[1]:
                checked(units is not None,"Missing unit system")
                dt=number(tok[1])*(1000 if units=="metal" else 1)
            if len(tok)==5 and tok[1:]==["atoms","in","group",mobile]:
                report["free_count"]=int(tok[0])
            if tok[0]=="fix" and len(tok)>=8 and tok[2:5]==[mobile,"nvt","temp"] and "$" not in line:
                bath=(tok[1],number(tok[5]),number(tok[6]))
            if tok[0]=="unfix" and bath and tok[1]==bath[0]:
                bath=None
            if tok[0]=="run" and len(tok)>1 and tok[1].isdigit() and int(tok[1])>0 and bath and dt:
                report["runs"].append(dict(nsteps=int(tok[1]),dt_fs=dt,start_K=bath[1],end_K=bath[2],ensemble="NVT"))
            if tok[0]=="minimize":
                minimizing=True
                columns=None
                samples=[]
                completed=None
                last={}
            elif minimizing and tok[0]=="Step":
                cols=[k.lower() for k in tok]
                columns=(cols.index("fnorm"),cols.index("fmax")) if {"fnorm","fmax"}<=set(cols) else None
            elif minimizing and columns and tok[0].isdigit() and len(tok)>max(columns):
                samples.append((int(tok[0]),tok[columns[0]],tok[columns[1]]))
            elif minimizing and tok[:2]==["Loop","time"]:
                if "steps" in tok:
                    completed=int(tok[tok.index("steps")-1])
                minimizing=False
            if line.startswith("Stopping criterion ="):
                last={"stop":line.split("=",1)[1].strip()}
            for prefix,key in (("Force two-norm initial, final","norm"),("Force max component initial, final","max")):
                if line.startswith(prefix):
                    checked(units is not None,"Missing native force units")
                    factor=1 if units=="metal" else 4.184/96.48533212331002
                    raw=line.split("=",1)[1].split()
                    checked(len(raw)==2,"Expected initial and final force values")
                    last[key]=[number(s)*factor for s in raw]
                    last[key+"_text"]=raw
            if line.startswith("Iterations, force evaluations") and "norm" in last and "max" in last:
                last["iterations"]=int(line.split("=",1)[1].split()[0])
                last["force_source"]="summary"
                if samples and completed==last["iterations"]==samples[-1][0]-samples[0][0]:
                    for col,key in enumerate(("norm","max"),1):
                        last[key]=[force_pair(value,sample[col],factor) for value,sample in
                                   zip(last[key+"_text"],(samples[0],samples[-1]),strict=True)]
                    last["force_source"]="native thermo and summary"
                last["before"],last["after"]=map(list,zip(last.pop("norm"),last.pop("max"),strict=True))
                samples=[]
                completed=None
                report["minimizations"].append(last)
                last={}
    return report

def charges(stack,row,paths,loaded):
    rec=row.setdefault("charge",{})
    molecules=row["molecules"]
    ids=[m["ids"] for m in molecules]
    if loaded:
        checked(all(i in loaded for arr in ids for i in arr),"Missing mapped data-file ID")
        # Use data-file charges only if no subsequent override is recorded.
        if paths.get("charges_at_load")=="data_file":
            bind(rec,"loaded",[[number(loaded[i][2]) for i in arr] for arr in ids])
        elif paths.get("charges_at_load")=="overridden":
            checked("loaded" in rec,"Supply actual post-override charges")
    if not paths.get("charges_csv"):
        return {}
    with stream(paths["charges_csv"]) as f:
        rows=list(csv.DictReader(f,strict=True))
    seen={}
    try:
        for q in rows:
            key=int(q["molecule"])-1,int(q["sdf_index"])-1
            if key in seen:
                return dict(error="duplicate assignment")
            seen[key]=q
        if len(seen)!=sum(map(len,ids)):
            return dict(error="incomplete assignment")
        assigned=[]
        mapped=[]
        for j,m in enumerate(molecules):
            entries=[seen[j,r] for r in range(len(m["ids"]))]
            if [q["symbol"] for q in entries]!=m["symbols"]:
                return dict(error="SDF element mismatch")
            assigned.append([number(q["assigned_e"]) for q in entries])
            mapped.append([int(q["atom_id"]) for q in entries])
    except (KeyError,TypeError,ValueError,OverflowError):
        return dict(error="malformed assignment")
    bind(rec,"assigned",assigned)
    bind(rec,"atom_ids",mapped)
    if paths.get("mmff_derivation"):
        info=read_json(raw(paths["mmff_derivation"]))
        source=BASE/"charge_inputs"/(stack+".sdf")
        import hashlib
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        if info.get("sdf_sha256")==digest and "MMFF94" in str(info.get("method","")).upper():
            from rdkit import Chem
            from rdkit.Chem import AllChem
            mol=Chem.MolFromMolBlock(source.read_text(encoding="utf-8-sig").split("$$$$")[0],removeHs=False)
            props=AllChem.MMFFGetMoleculeProperties(mol,mmffVariant="MMFF94")
            checked(props is not None and [a.GetSymbol() for a in mol.GetAtoms()]==molecules[0]["symbols"],
                    "Check RDKit version and SDF atom order")
            charge=[props.GetMMFFPartialCharge(i) for i in range(mol.GetNumAtoms())]
            bind(rec,"regenerated",[charge[:] for m in molecules])
            bind(rec,"source_sha256",file_hash(paths["mmff_derivation"]))
    return dict(assignment_count=len(seen),source=rec.get("source_sha256"),
                mapped_ids_equal=mapped==ids,loaded_count=sum(map(len,rec.get("loaded",[]))) if isinstance(rec.get("loaded"),list) else 0,
                max_net_e=max(abs(sum(q)) for q in assigned),load_basis=paths.get("charges_at_load"))

def thermal(path):
    columns=("time_ps","mobile_K","energy_eV","atoms","fixed_max_A")
    with stream(path) as f:
        rows=list(csv.DictReader(f))
    return derived(**{k:np.asarray([number(q[k]) for q in rows]) for k in columns})
