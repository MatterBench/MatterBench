"""Connect a CP2K optimization to its initial configuration, final step and protocol."""
from pathlib import Path
import re
import numpy as np
from cp2k_source import (Input, DFT, SUB, OPT, OFF, ON, basis, output_meta, base,
                         congruent)
from records import stream,number,FLOAT,checked
from evidence import positions,file_id
from measure import equal_array
from intake import cp2k


def normalize(value):
    """Canonicalize equivalent decimal representations and CP2K keyword casing."""
    words=value.split()
    return tuple(number(t) if re.fullmatch(FLOAT,t) else t.upper() for t in words)


def paired_settings(cfg):
    def pack(prefix):
        return tuple((section,parts,tuple(sorted((key,normalize(v)) for key,v in entries)))
                     for section,parts,entries in cfg.signature(tuple(DFT+"/"+s for s in prefix))
                     if "/PRINT" not in section)
    # The project, optimizer, initial electronic guess and restart filenames can differ.
    return dict(
        method=cfg.method[0],charge=cfg.charge,
        spin=(cfg.one(DFT,"UKS UNRESTRICTED_KOHN_SHAM SPIN_POLARIZED","F").upper() in ON,
              int(cfg.one(DFT,"MULTIPLICITY","1")),cfg.one(DFT,"ROKS","F").upper() in ON),
        boundary=cfg.boundary,
        kind=tuple(sorted((label,cfg.element(label),tuple(sorted((key,tuple(map(normalize,values)))
                            for key,values in data.items() if key!="ELEMENT")))
                           for label,data in cfg.kinds.items())),
        assignment=tuple(k for k,v in cfg.fields[SUB+"/COORD"] if k not in ("SCALED","UNIT"))
                   or tuple(s.upper() for s in cfg.geometry()[0]),
        libraries=tuple(sorted((k,Path(v).name) for k,v in cfg.fields[DFT] if k in
                               ("BASIS_SET_FILE_NAME","POTENTIAL_FILE_NAME"))),
        dipole=(cfg.dipole,cfg.axis,normalize(cfg.one(DFT,"SURF_DIP_POS","-1"))) if cfg.dipole else (False,),
        exchange_correlation=pack(("XC",)), mesh=pack(("MGRID","KPOINTS","POISSON","QS")),
        eps_scf=number(cfg.one(DFT+"/SCF","EPS_SCF","1e-5")),
        occupations=pack(("SCF/SMEAR","SCF/MOM","SCCS","DFT_PLUS_U","XC/HF")),
        orbital_controls=tuple(sorted((key,normalize(v)) for key,v in cfg.fields[DFT+"/SCF"]
                                if key in ("ADDED_MOS","LEVEL_SHIFT","ROKS_SCHEME","ROKS_F"))),
        hamiltonian=tuple(sorted((k,normalize(v)) for k,v in cfg.fields[DFT] if k not in
            {"WFN_RESTART_FILE_NAME","BASIS_SET_FILE_NAME","POTENTIAL_FILE_NAME","CHARGE","MULTIPLICITY",
             "UKS","UNRESTRICTED_KOHN_SHAM","SPIN_POLARIZED","ROKS","SURF_DIP_DIR","SURF_DIP_POS",
             "SURFACE_DIPOLE_CORRECTION","SURFACE_DIPOLE","SURF_DIP"})))


def fixed(cfg,n):
    path="MOTION/CONSTRAINT/FIXED_ATOMS"
    result={}
    for group in cfg.fixed_groups:
        axes=[v.upper() for k,v in group if k=="COMPONENTS_TO_FIX"]
        checked(len(axes)<=1,"Ambiguous fixed Cartesian components")
        axes=axes[0] if axes else "XYZ"
        checked(axes and set(axes)<=set("XYZ"),"Unrecognized fixed components")
        indices=set()
        for k,v in group:
            if k!="LIST":
                continue
            for token in v.split():
                r=token.split("..")
                checked(len(r) in (1,2) and 1<=int(r[0])<=int(r[-1])<=n,"Invalid fixed atom range")
                indices.update(range(int(r[0])-1,int(r[-1])))
        checked(indices,"Retain the explicit atom list for each fixed group")
        for i in indices:
            result.setdefault(i,set()).update(axes)
    checked(len(cfg.sections.get(path,[]))==len(cfg.fixed_groups) and
            all(a==set("XYZ") for a in result.values()),"Incomplete Cartesian constraint")
    return sorted(result)


def trajectory(cfg,path):
    name=base(path)
    stem=cfg.one("MOTION/PRINT/TRAJECTORY","FILENAME","").strip("'\"")
    ok=(name==Path(stem[1:]).name if stem.startswith("=") else
        name.startswith(Path(stem).name) if stem.startswith("./") else
        name.startswith(cfg.project+"-") and (Path(stem).name in name if stem else "-pos" in name))
    checked(ok,"Trajectory filename differs from the production input")
    checked(cfg.one("MOTION/PRINT/TRAJECTORY","FORMAT","XYZ").upper() in ("XYZ","XMOL"),
            "Supply native CP2K XYZ positions")
    with stream(path) as fh:
        for line in fh:
            if not line.strip():
                continue
            n=int(line)
            header=next(fh)
            idx=re.search(r"\bi\s*=\s*(\d+)",header,re.I)
            energy=re.search(r"\bE\s*=\s*("+FLOAT+")",header,re.I)
            checked(n>0 and idx and energy,"Missing native step or energy")
            rows=[next(fh).split() for _ in range(n)]
            xyz=np.asarray([[number(t) for t in row[1:4]] for row in rows])
            checked(xyz.shape==(n,3),"Invalid position table")
            yield int(idx[1]),number(energy[1]),([cfg.element(row[0]) for row in rows],xyz)


def inspect(j,slab,control=False,checkpoint=False):
    if j.get("optimizer_log"):
        from portable import inspect_portable
        trace=inspect_portable(j,slab,control,checkpoint)
        trace["driver_input"]=j["input"]
        return trace
    cfg=Input(j["input"])
    checked(cfg.run in OPT and cfg.charge==j["charge"] and cfg.method[0]=="QS",
            "Different calculation, charge or electronic method")
    if cfg.sections.get("EXT_RESTART"):
        checked(all(cfg.one("EXT_RESTART",k,"T").upper() in OFF for k in
                ("RESTART_POS","RESTART_CELL")),"Expand the positions and cell overridden by restart")
    checked(equal_array(cfg.cell,slab["cell_A"]) and equal_array(cfg.cell,j["cell_in"])
            and equal_array(cfg.cell,j["cell_out"]),"Optimization uses a different cell")
    inp=cfg.geometry()
    checked(set(inp[0])<=set(basis(cfg)) and congruent(inp,positions(j["start_xyz"]),cfg.cell),
            "Actual optimization input differs from the designated start")
    fixed_ids=sorted(slab["fixed_atoms"] if control else
                     [slab["retained_substrate"].index(i) for i in slab["fixed_atoms"]])
    checked(fixed(cfg,len(inp[0]))==fixed_ids,"Fixed atom mapping does not match the input")
    checked(cfg.one("MOTION/PRINT/TRAJECTORY","UNIT","ANGSTROM").upper() in ("ANGSTROM","ANGSTROMS"),
            "Supply the native XYZ trajectory in angstroms")
    output_meta(j["cp2k_log"],cfg)
    parsed=cp2k(j["cp2k_log"])
    checked(checkpoint or (parsed.get("exit_code")==0 and parsed.get("opt")==parsed.get("scf")=="converged"),
            "No converged optimization endpoint")
    seq=trajectory(cfg,j["position_log"])
    first=last=next(seq)
    checked(congruent(first[2],inp,cfg.cell),"First native frame differs from the input")
    target=positions(j["final_xyz"])
    matched=None
    for frame in seq:
        if fixed_ids:
            checked(congruent(([],frame[2][1][fixed_ids]),([],inp[1][fixed_ids]),cfg.cell),
                    "A frozen atom moved")
        duplicate=(frame[0]==last[0] and abs(frame[1]-last[1])<=1e-7 and
                   congruent(frame[2],last[2],cfg.cell))
        checked((frame[0]>last[0] or duplicate) and frame[2][0]==inp[0],
                "Trajectory order or atom mapping changed")
        last=frame
        if checkpoint and frame[0]>first[0] and congruent(frame[2],target,cfg.cell):
            matched=frame
    if checkpoint:
        checked(matched is not None,"Checkpoint absent from the original CP2K trajectory")
        last=matched
    else:
        checked(last[0]>first[0] and congruent(last[2],target,cfg.cell),
                "Missing update or last native frame differs from final XYZ")
    energies=[]
    with stream(j["cp2k_log"]) as fh:
        for line in fh:
            if "ENERGY|" in line and "Total FORCE_EVAL" in line:
                energies.append(number(line.split()[-1]))
    checked(energies and abs(first[1]-energies[0])<=1e-7 and
            (any(abs(last[1]-v)<=1e-7 for v in energies[1:]) if checkpoint
             else abs(last[1]-parsed["energy_Ha"])<=1e-7),
            "Trajectory header energies do not identify the initial and terminal evaluations")
    j["xc_dispersion"]=("CP2K",cfg.xc)
    return dict(start=inp,end=last[2],cell=cfg.cell,settings=paired_settings(cfg),
                input_id=file_id(j["input"]),log_id=parsed["output_sha256"],
                trajectory_id=file_id(j["position_log"]),first_step=first[0],last_step=last[0],
                initial_energy=first[1],energy=last[1] if checkpoint else parsed["energy_Ha"])


def archived_relative(owner,value):
    import posixpath
    checked(isinstance(value,str) and value.strip() and "\\" not in value and ":" not in value,
            "Invalid native file reference")
    name=value.strip().strip("'\"")
    checked(name and not name.startswith("/"),"Expected a relative archive reference")
    path=posixpath.normpath(posixpath.join(posixpath.dirname(owner),name))
    checked(path.startswith(("main/","robustness/")),"Native reference outside archived runs")
    return path


def seed_settings(trace):
    """Resolve a named wavefunction separately from the Hamiltonian and optimizer."""
    cfg=trace["settings"]
    params=dict(cfg["parameters"])
    seed=params.pop("electronic_guess_source")
    checked(isinstance(seed,str) and seed and params,"Incomplete electronic guess or model")
    seed_hash=file_id(seed)
    audit=dict(path=seed,sha256=seed_hash)
    if "CP2K" in cfg["engine"].upper() and "native_input" in params:
        path=archived_relative(trace["driver_input"],params.pop("native_input"))
        native=Input(path)
        checked(native.run in OPT and native.charge==cfg["charge"] and
                equal_array(native.cell,trace["cell"],1e-8) and
                congruent(native.geometry(),trace["start"],native.cell) and
                fixed(native,len(trace["start"][0]))==sorted(cfg["fixed_atoms"]),
                "Native optimization differs from driver")
        wfn=native.one(DFT,"WFN_RESTART_FILE_NAME")
        checked(archived_relative(path,wfn)==seed,"Wrong recorded wavefunction source")
        audit.update(input=path,input_sha256=file_id(path))
        # Compare the actual parameter files, even if the two inputs use different names.
        libs=[]
        for section,items in native.fields.items():
            for key,value in items:
                if key in ("BASIS_SET_FILE_NAME","POTENTIAL_FILE_NAME","PARAMETER_FILE_NAME"):
                    libs.append((section,key,file_id(archived_relative(path,value))))
        settings=paired_settings(native)
        settings.update(libraries=tuple(sorted(libs)),optimizer=native.signature(("MOTION/GEO_OPT",)),
                        constraints=native.signature(("MOTION/CONSTRAINT",)),
                        scf=native.signature((DFT+"/SCF",)))
        audit["parameter_files"]=sorted(libs)
    else:
        settings=None
    return dict(cfg,parameters=params),settings,audit


def compare_pair(sub,test):
    a,b=sub["settings"],test["settings"]
    seeds=None
    if (isinstance(a.get("parameters"),dict) and isinstance(b.get("parameters"),dict)
            and a["parameters"].get("electronic_guess_source")!=b["parameters"].get("electronic_guess_source")):
        a,first,sa=seed_settings(sub)
        b,second,sb=seed_settings(test)
        checked(first==second,"Native production settings differ")
        seeds={"main":sa,"test":sb}
    different=sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k]!=b[k])
    checked(not different,"Production settings differ in "+", ".join(different))
    return seeds


def link_followup(tag,sub,test,pea,*,origin=None):
    checked(sub and test and pea,"Missing source optimization")
    seeds=compare_pair(sub,test)
    checked(all(sub[k]!=test[k] for k in ("log_id","trajectory_id")),
            "Sensitivity test reuses its main log or trajectory")
    symbols,xyz=pea["end"]
    drop=len(symbols)-21+16
    checked(symbols[drop]=="H","Unresolved PEA para hydrogen")
    parent=(symbols[:drop]+symbols[drop+1:],np.delete(xyz,drop,axis=0))
    names,initial=(test if origin is None else origin)["start"]
    extra={"CF3":["C","F","F","F"],"OH":["O","H"]}[tag]
    checked(names==parent[0]+extra and congruent(parent,(names[:-len(extra)],initial[:-len(extra)]),pea["cell"]),
            "Retained atoms in the first optimization input differ from the relaxed PEA parent")
    return dict(matched=True,electronic_guesses=seeds,retained_atoms=len(parent[0]),replaced_atom=drop,
                parent_trajectory=pea["trajectory_id"],primary_trajectory=sub["trajectory_id"],
                test_trajectory=test["trajectory_id"],test_input=test["input_id"],test_log=test["log_id"],
                first_step=test["first_step"],last_step=test["last_step"],
                primary_energy_Ha=sub["energy"],test_energy_Ha=test["energy"])
