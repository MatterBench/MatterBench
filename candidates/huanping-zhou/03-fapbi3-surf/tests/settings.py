"""Derive numerical settings from CP2K inputs. An input may serve several roles."""
from itertools import combinations
import math
from cp2k_source import Input,DFT,OPT,compatible,congruent,native_job,same_cell
from records import number,checked
from evidence import positions
from cubes import BOHR
from intake import HA


def property_record(raw,j):
    fields={k:raw["property_"+k] for k in ("input","xyz","position_log") if "property_"+k in raw}
    job=native_job(dict(fields,cp2k_log=raw["property_log"]))
    cfg=job["cfg"]
    checked(same_cell(job,j["cell_in"]) and cfg.charge==j["charge"]
            and congruent(job["geometry"],positions(j["final_xyz"]),cfg.cell),
            "Property source differs from the archived model")
    j.update(single_point=cfg.run not in OPT,property_input=job["inp"],property_log=job["log"],
             property_sha256=j["geometry_sha256"],property_scf=job["parsed"]["scf"],
             electronic_settings=(cfg.method,cfg.boundary,cfg.signature((DFT+"/MGRID",DFT+"/KPOINTS",DFT+"/QS")),
                                  cfg.one(DFT+"/SCF","EPS_SCF","1e-5")))
    return job


def common_basis(properties):
    return all(compatible(x,y) for x,y in combinations(properties,2))


def energy_ry(value):
    args=value.split()
    unit=args.pop(0).upper() if args and args[0].startswith("[") else "[RY]"
    checked(len(args)==1,"Invalid energy grid")
    return number(args[0])*{"[RY]":1.,"[RYDBERG]":1.,"[HA]":2.,"[HARTREE]":2.,"[EV]":2./HA}[unit]


def read_mesh(cfg,row):
    scheme=cfg.one(DFT+"/KPOINTS","SCHEME","GAMMA").upper().split()
    if scheme[0]=="GAMMA":
        k=[1,1,1]
    elif scheme[0] in ("MONKHORST-PACK","MONKHORST_PACK","MACDONALD"):
        k=list(map(int,scheme[1:4]))
    else:
        k=row["k"]
    checked(len(k)==3 and all(type(v) is int and v>0 for v in k),"Unresolved k-point mesh")
    return k


def parameter_audit(study,slab,properties,issues):
    # Use native file roles. A combined calculation providing a final observable
    # is assessed even when the participant calls it an optimization.
    formal={row["input"]:row for row in study.get("formal_slab_jobs",[])}
    portable={r["input"] for r in study["main"].values() if r and r.get("optimizer_log") and r.get("input")}
    paths=set(formal)-portable
    values=set()
    for raw in study["main"].values():
        if not raw:
            continue
        if raw.get("input") and not raw.get("optimizer_log"):
            paths.add(raw["input"])
        if raw.get("property_input"):
            values.add(raw["property_input"])
        for s in (raw.get("density") or {}).get("sources",[]):
            if s.get("input"):
                values.add(s["input"])
    for _,job in properties.values():
        if same_cell(job,slab["cell_A"]) and "Pb" in job["geometry"][0]:
            values.add(job["inp"])
    rows=[]
    for name in sorted(paths|values):
        try:
            checked(name.startswith("main/"),"Main-study input outside the archive")
            cfg=Input(name)
            grid=cfg.run not in OPT or name in values
            row=dict(input=name,k=read_mesh(cfg,formal.get(name,{})),electronic=grid)
            if grid:
                for key,tag in (("cutoff_Ry","CUTOFF"),("rel_Ry","REL_CUTOFF")):
                    val=cfg.one(DFT+"/MGRID",tag)
                    row[key]=energy_ry(val) if val else None
                row["eps_scf"]=number(cfg.one(DFT+"/SCF","EPS_SCF","1e-5"))
                row["precision_ok"]=bool((row["cutoff_Ry"] or 0)>=500 and (row["rel_Ry"] or 0)>=50
                                         and 0<row["eps_scf"]<=1e-5)
            rows.append(row)
        except (ValueError,TypeError,IndexError,KeyError,AttributeError,ArithmeticError) as exc:
            issues[name]=str(exc)[:160]
    return rows


def penalties(rows):
    return (any(j["k"][2]>2 for j in rows),
            any(max(j["k"][:2])>3 or j["electronic"] and
                not (500<=(j["cutoff_Ry"] or 0)<=800 and 50<=(j["rel_Ry"] or 0)<=80
                     and 1e-7<=j["eps_scf"]<=1e-5) for j in rows))


def reconcile_limits(cfg,printed):
    """Recover the entered physical thresholds across CP2K output unit conversions."""
    result=list(printed)
    for i,key in enumerate(("MAX_FORCE","RMS_FORCE","MAX_DR","RMS_DR")):
        text=cfg.one("MOTION/GEO_OPT",key)
        if not text:
            continue
        fields=text.upper().split()
        unit=fields[0] if len(fields)==2 else "AU"
        units=({"[EV/ANGSTROM]":1.,"[EV/ANGSTROMS]":1.,"[EV/A]":1.,"AU":HA/BOHR,
                "[HARTREE/BOHR]":HA/BOHR,"[HA/BOHR]":HA/BOHR,"[BOHR^-1*HARTREE]":HA/BOHR}
               if i<2 else {"[ANGSTROM]":1.,"[ANGSTROMS]":1.,"[BOHR]":BOHR,"AU":BOHR})
        if unit in units:
            value=number(fields[-1])*units[unit]
            checked(math.isclose(value,printed[i],rel_tol=3e-7,abs_tol=3e-9 if i<2 else 3e-11),
                    "Native input and printed convergence limits disagree: "+key)
            result[i]=value
    return result
