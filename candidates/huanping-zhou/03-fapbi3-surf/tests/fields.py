"""Reconstruct the signed 3-D field and both vacuum branches from the linked CP2K data."""
import re
from bands import levels
import numpy as np
from evidence import checked,positions,object_file,original,file_id
from records import stream,number
from measure import native,equal_array
from intake import HA
from cubes import cube,BOHR
from cp2k_source import (DFT,Z,main_path,native_job,compatible,congruent,
                         same_cell,electron_count,lengths)


def precision(path):
    """Resolution of the printed density, distinguished from any user-declared bound."""
    with stream(path) as f:
        next(f)
        next(f)
        n=int(next(f).split()[0])
        for _ in range(n+3):
            next(f)
        for row in f:
            for token in row.split():
                if not number(token):
                    continue
                mantissa,sep,_=token.upper().replace("D","E").partition("E")
                places=len(mantissa.partition(".")[2])
                sig=len(mantissa.lstrip("+-").replace(".","").lstrip("0"))
                return sig if sep else 0,places
    raise ValueError("Identically zero scalar field")


def round_bound(path,a):
    digits,places=precision(path)
    if digits:
        # Half a unit in the last printed place, separately at each voxel.
        exponent=np.floor(np.log10(np.maximum(np.abs(a),1e-300)))
        return np.where(a==0.,0.,.5*np.power(10.,exponent+1-digits))
    return .5*10.**(-places)


def field(path,job,key):
    cfg=job["cfg"]
    checked(cfg.printed(key,path),"Unlinked CP2K field output")
    (origin,step,shape),atoms,a=cube(main_path(path))
    g=job["geometry"]
    checked([r[0] for r in atoms]==[Z[s] for s in g[0]],"CUBE element map mismatch")
    h=(g[0],np.array([r[1:] for r in atoms])*BOHR)
    checked(congruent(g,h,cfg.cell,2e-6),"CUBE coordinates differ from the source")
    # Standard CUBE headers contain six decimal places in atomic units.
    checked(all(equal_array(ds*n*BOHR,vec,n*BOHR*.5e-6+1e-6)
                for ds,n,vec in zip(step,shape,cfg.cell)),"Grid does not span the calculated cell")
    return (origin,step,shape),a


def grid_equal(a,b):
    return a[2]==b[2] and all(equal_array(x,y,1e-9) for x,y in zip(a[:2],b[:2]))


def protocol_value(value):
    """Compare JSON objects by content, keeping Boolean flags distinct from numbers."""
    if isinstance(value,dict):
        return {key:protocol_value(item) for key,item in value.items()}
    if isinstance(value,list):
        return [protocol_value(item) for item in value]
    if type(value) is bool:
        return ("bool",value)
    if type(value) is float:
        checked(np.isfinite(value),"Nonfinite density protocol value")
    return value


def compatible_summary(summary,linked):
    """Compare an optional synopsis only when EVERY source links the same file."""
    shared=summary.keys() & linked.keys()
    if not shared:
        return False
    # A synopsis may describe the quantity, while the file describes its units.
    # Permit only the same positive electron number density, never spin/charge.
    def kind(value):
        if not isinstance(value,str):
            return None
        text=" ".join(value.lower().split())
        match=re.fullmatch(r"(?:positive )?((?:valence )?electron (?:number )?density)"
                           r"(?: from e_density_cube| in electrons? per (?:bohr|angstrom) cubed)?",text)
        return match and match[1].replace("number ","")
    for key in shared:
        a,b=summary[key],linked[key]
        if a!=b and not (key=="density" and kind(a) and kind(a)==kind(b)):
            return False
    # Require all additional structured settings in the authoritative record.
    return all(k in shared or (k in ("method","description","notes","atomic_and_electronic_balance")
               and type(v) is str and v.strip()) for k,v in summary.items())


def density_protocol(d):
    """Check the common declaration. The native CP2K method checks still run separately."""
    sources=d["sources"]
    shared="protocol" in d
    entries=[("density.protocol",d["protocol"])] if shared else []
    for i,source in enumerate(sources):
        label=f"density.sources[{i}].protocol"
        checked(isinstance(source,dict),f"Invalid density.sources[{i}]")
        if "protocol" in source:
            entries.append((label,source["protocol"]))
        else:
            checked(shared,"Missing "+label)

    settings=None
    digest=None
    paths=[]
    for label,value in entries:
        if isinstance(value,dict):
            checked(bool(value),"Empty "+label)
            key=protocol_value(value)
            checked(settings is None or key==settings,"Conflicting "+label)
            settings=key
        else:
            checked(type(value) is str and value,"Expected an object or a main/ file for "+label)
            try:
                fingerprint=file_id(main_path(value))
            except (ValueError,OSError) as exc:
                raise ValueError(f"{label} ({value}): {exc}") from exc
            checked(digest is None or digest==fingerprint,"Different protocol file at "+label)
            digest=fingerprint
            paths.append((label,value))

    # Compare mixed representations when the path names a JSON object.
    # Legacy text protocols remain valid if all sources point to identical files.
    if paths and settings is not None:
        label,path=paths[0]
        try:
            linked=object_file(path)
        except (ValueError,OSError) as exc:
            if all(isinstance(row.get("protocol"),str) for row in sources) and not path.lower().endswith(".json"):
                return
            raise ValueError(f"Cannot match {label} ({path}) to the inline protocol") from exc
        linked=protocol_value(linked)
        file_backed=all(isinstance(row.get("protocol"),str) for row in sources)
        checked(linked==settings or (file_backed and isinstance(d.get("protocol"),dict)
                and compatible_summary(settings,linked)),"Conflicting density protocol at "+label)


def grid_origin(record,sources,archive):
    """The NPZ and its enclosing record describe one common grid."""
    entries=[]
    if "origin_A" in archive:
        entries.append(("NPZ",archive["origin_A"]))
    if "origin_A" in record:
        entries.append(("density",record["origin_A"]))
    local=[(f"source {i}",s["origin_A"]) for i,s in enumerate(sources) if "origin_A" in s]
    checked(entries or len(local)==len(sources),"Missing common origin_A in NPZ or density record")
    entries.extend(local)
    ref=None
    for label,raw in entries:
        a=np.asarray(raw)
        checked(a.shape==(3,) and a.dtype.kind in "fiu" and np.isfinite(a).all()
                and (not isinstance(raw,list) or all(type(v) in (int,float) for v in raw)),
                "Invalid origin_A in "+label)
        value=a.astype(float)/BOHR
        checked(ref is None or equal_array(value,ref,1e-9),"Conflicting origin_A in "+label)
        if ref is None:
            ref=value
    return ref


def density(j,d):
    syms,x=positions(j["final_xyz"])
    cell=j["cell_in"]
    sources=d["sources"]
    count=len(sources)
    mask=np.asarray(d["atom_mask"])
    checked(count>=3 and mask.shape==(count,len(x)) and np.isin(mask,[0,1]).all()
            and np.all(mask[0]==1) and np.all(mask[1:].sum(axis=0)==1)
            and all(0<row.sum()<len(x) for row in mask[1:]),"Incomplete or overlapping fragment partition")
    density_protocol(d)
    cfg=d.get("cube_files")
    if cfg:
        files=cfg["sources"]
        coef=np.asarray(cfg["coeff"])
        report_path=main_path(cfg["reported"])
        report_scale={"e/bohr3":1/BOHR**3,"e/A3":1.}[cfg["units"]]
        h0,reported=cube_report(report_path)
        report_error=round_bound(report_path,reported)*report_scale
        reported*=report_scale
        archive=None
    else:
        files=[s["cube"] for s in sources]
        with np.load(native(main_path(d["grids"])),allow_pickle=False) as z:
            coef,reported,archive=z["coeff"],z["reported"],z["source"]
            checked(reported.dtype.kind=="f" and archive.dtype.kind=="f" and reported.ndim==3
                    and archive.shape==(count,*reported.shape),"Invalid NPZ field shape")
            origin=grid_origin(d,sources,z)
            step=z["step_A"]
            checked(step.shape==(3,3) and step.dtype.kind in "fiu" and np.isfinite(step).all(),
                    "Invalid step_A in NPZ")
            h0=(origin,step/BOHR,reported.shape)
            report_error=np.abs(np.spacing(reported))
    checked(len(files)==len(set(files))==count and coef.shape==(count,) and coef.dtype.kind in "fiu" and abs(coef[0])==1 and
            np.all(coef[1:]==-coef[0]) and np.isfinite(reported).all(),"Invalid signed density sum")
    dv=float(abs(np.linalg.det(h0[1]*BOHR)))
    diff=np.zeros_like(reported,dtype=float)
    err=np.zeros_like(diff)
    target=[]
    deviations=[]
    hashes=set()
    for i,s in enumerate(sources):
        job=native_job(dict(s,cp2k_log=s["log"]))
        h=job["parsed"]["output_sha256"]
        checked(h not in hashes and same_cell(job,cell),"Duplicate density job or cell mismatch")
        hashes.add(h)
        ids=np.flatnonzero(mask[i])
        expected=([syms[k] for k in ids],x[ids])
        checked(congruent(job["geometry"],expected,cell),"Fragment atom identity or frozen coordinates differ")
        if i==0:
            parent=job
            checked(job["cfg"].charge==j["charge"],"Incorrect compound charge")
        checked(compatible(job,parent) and job["cfg"].boundary==parent["cfg"].boundary and
                number(job["cfg"].one(DFT+"/SCF","EPS_SCF","1e-5"))==
                number(parent["cfg"].one(DFT+"/SCF","EPS_SCF","1e-5")) and
                job["cfg"].signature((DFT+"/MGRID",DFT+"/KPOINTS",DFT+"/QS"))==
                parent["cfg"].signature((DFT+"/MGRID",DFT+"/KPOINTS",DFT+"/QS")),
                "Inconsistent density methods")
        target.append(electron_count(job))
        header,a=field(files[i],job,"E_DENSITY_CUBE")
        checked(grid_equal(header,h0),"Different density grids")
        err+=round_bound(files[i],a)/BOHR**3
        a/=BOHR**3
        if archive is not None:
            checked(np.all(np.abs(a-archive[i])<=np.abs(np.spacing(archive[i]))+1e-12),
                    "NPZ source differs from the native field")
        diff+=coef[i]*a
        deviations.append(abs(a.sum()*dv-target[-1]))
    checked(equal_array(d["electrons"],target,0) and coef@target==0,"Unbalanced electron populations")
    resolved=err+np.finfo(float).eps*np.maximum(1.,np.abs(diff))*count
    checked(np.any((diff>resolved)&(reported>report_error)) and
            np.any((diff < -resolved)&(reported < -report_error)),"Unresolved accumulation or depletion")
    correct=bool(np.all(np.abs(reported-diff)<=resolved+report_error))
    iso=number(d["iso_abs"])
    counts=[int((diff>=iso).sum()),int((diff<=-iso).sum())]
    return dict(correct=correct,iso_abs=iso,iso_counts=counts,integral=float(diff.sum()*dv),
                integral_bound=float(sum(deviations)+dv*resolved.sum()),profile=diff.mean(axis=(0,1)),
                parent_geometry_sha256=j["geometry_sha256"],fragment_count=count-1)


def cube_report(path):
    h,_,a=cube(path)
    return h,a


def vacuum_branch(z,profile,origin,period,gap,lo,hi):
    """Reindex a complete, already verified periodic field on the vacuum branch."""
    n=len(profile)
    checked(0<hi-lo<period and equal_array(gap,[lo,hi]) and n>=4 and len(z)>=n,
            "Inconsistent physical vacuum gap or incomplete profile")
    if z[0]<=lo and z[-1]>=hi:
        return None
    step=period/n
    first=int(np.floor((lo-origin)/step))
    segment=np.arange(first,first+n+2)
    grid=origin+segment*step
    checked(grid[0]<=lo and grid[-1]>=hi,"Unresolved vacuum branch")
    return grid,profile[segment%n]


def potential(j,raw):
    w=object_file(main_path(raw["potential"]))
    original(w)
    job=native_job({k:raw["property_"+k] for k in ("input","xyz","log","position_log") if "property_"+k in raw}
                   | {"cp2k_log":raw["property_log"]})
    cfg=job["cfg"]
    cell=cfg.cell
    checked(same_cell(job,j["cell_in"]) and cfg.charge==j["charge"] and
            congruent(job["geometry"],positions(j["final_xyz"]),cell),"Wrong property geometry or charge")
    normal=np.cross(*cell[:2])
    normal/=np.linalg.norm(normal)
    if normal@cell[2]<0:
        normal=-normal
    axis=int(np.argmax(abs(normal)))
    checked(cfg.dipole and abs(abs(normal[axis])-1)<1e-8 and "XYZ"[axis]==cfg.axis
            and str(w["normal_axis"]).upper()==str(w["dipole_axis"]).upper()==cfg.axis,
            "No active surface correction along the actual slab normal")
    (o,ds,shape),a=field(w["v_hartree_cube"],job,"V_HARTREE_CUBE")
    profile=a.mean(axis=(0,1))*HA
    del a
    period=float(cell[2]@normal)
    origin=float(o@normal*BOHR)
    n=shape[2]
    zz=np.asarray(w["z_A"],float)
    step=period/n
    checked(zz.ndim==1 and n<=len(zz)<=2*n+1 and n>=4,"Report a complete unwrapped profile")
    indices=np.rint((zz-origin)/step).astype(int)
    # Exact cell spacings avoid the accumulated rounding of CUBE axis records.
    z=origin+indices*step
    checked(np.all(np.diff(indices)==1) and equal_array(zz,z,1e-6+n*BOHR*.5e-6) and
            equal_array(w["value_eV"],profile[indices%n]),"Potential is not the native planar mean")
    heights=positions(j["final_xyz"])[1]@normal
    lo,hi=max(heights),min(heights)+period
    shift=round((number(w["gap_A"][0])-lo)/period)*period
    lo,hi=lo+shift,hi+shift
    # Work-function windows still need support in the original submitted profile.
    # Reindex only to locate a jump across the cut of an otherwise complete grid.
    w.pop("split_profile",None)
    branch=vacuum_branch(z,profile,origin,period,w["gap_A"],lo,hi)
    if branch is not None:
        w["split_profile"]=branch
    pos=lengths(cfg.one(DFT,"SURF_DIP_POS","-1"))
    checked(len(pos)==1,"Invalid dipole position")
    split=None
    if pos[0]>0:
        split=lo+(normal[axis]*pos[0]-lo)%period
        checked(lo<split<hi,"Explicit dipole plane outside the vacuum")
    levels(job,w)
    for k in ("face_order","energy_unit","quantity","vacuum_zero","reference_zero","convention"):
        checked(w.get(k),"Missing potential scale or face convention")
    w.update(z_A=zz.tolist(),value_eV=profile[indices%n].tolist(),gap_A=[float(lo),float(hi)],
             normal_axis=cfg.axis,dipole_axis=cfg.axis,dipole_plane_A=split,verified=True)
    return w
