"""Native adapters for single-job Gaussian/ORCA output, XYZ poses and CUBE grids."""
import re
from records import number,FLOAT,stream,file_hash,bind,checked
from review import NAMES
from grid_proof import ERRORS

KJ_PER_HARTREE=2625.4996394799

def xyz(name):
    with stream(name) as f:
        n=int(next(f))
        next(f)
        rows=[next(f).split() for _ in range(n)]
        checked(all(len(a)>=4 for a in rows),"Incomplete XYZ file")
        return {"elements":[a[0] for a in rows],"xyz_A":[list(map(number,a[1:4])) for a in rows]}

def native_qc(path,engine,role,job):
    """One designated calculation per file. Do not guess the mode projection."""
    if engine in ("mapped","xtb"):
        from molecular import recognized,measured
        from itertools import islice
        with stream(path) as fp:
            native=recognized(list(islice(fp,80)))
        if native:
            rec=next(x for x in job["native_jobs"] if x["log"]==path and x["role"]==role)
            return measured(rec,job)
    if engine=="mapped":
        from admission import mapped_native
        return mapped_native(job,next(x for x in job["native_jobs"] if x["log"]==path and x["role"]==role))
    checked(engine in ("orca","gaussian"),"Use mapped records for other engines")
    data={}
    freqs=[]
    finished=False
    optimized=False
    found=False
    steps=[]
    factor=number(job.get("hartree_to_kJ_mol",KJ_PER_HARTREE))
    with stream(path) as source:
        for line in source:
            if engine=="gaussian":
                m=re.search(r"SCF Done:.*?=\s*("+FLOAT+r")",line)
                if m:
                    data["E"]=number(m[1])*factor
                if "Frequencies --" in line:
                    freqs.extend(map(number,line.split("--",1)[1].split()))
                for term,label in (("ZPE","Zero-point correction"),("dH","Thermal correction to Enthalpy"),
                                   ("dG","Thermal correction to Gibbs Free Energy")):
                    if label in line and "=" in line:
                        data[term]=number(line.split("=")[1].split()[0])*factor
                m=re.search(r"Step number\s+(\d+)",line)
                if m:
                    steps.append(int(m[1]))
                if "Optimization completed" in line:
                    optimized=True
                if "Normal termination of Gaussian" in line:
                    finished=True
                if "Error termination" in line:
                    finished=False
                if "SCF Done:" in line or "Gaussian" in line:
                    found=True
            else:
                if "FINAL SINGLE POINT ENERGY" in line:
                    data["E"]=number(line.split("ENERGY",1)[1].split()[0])*factor
                    found=True
                m=re.match(r"\s*\d+:\s*("+FLOAT+r")\s+cm(?:\*\*|\^)?-1",line)
                if m:
                    freqs.append(number(m[1]))
                m=re.search(r"GEOMETRY OPTIMIZATION CYCLE\s+(\d+)",line)
                if m:
                    steps.append(int(m[1]))
                optimized |= "THE OPTIMIZATION HAS CONVERGED" in line
                finished |= "ORCA TERMINATED NORMALLY" in line
                found |= "O   R   C   A" in line
    checked(found,"Unsupported electronic structure log "+path)
    if "E" in data and finished:
        data["scf"]="converged"
    if role in ("opt","combined"):
        data["opt"]="converged" if optimized and finished else "unconverged"
        if steps:
            data["opt_steps"]=max(steps)
    if role in ("freq","combined") and finished:
        if engine=="orca":
            idx=job.get("vibrational_indices")
            checked(idx is not None and len(set(idx))==len(idx) and all(0<=i<len(freqs) for i in idx),
                    "Designate the physical ORCA modes in native order, including imaginary modes")
            checked(idx==sorted(idx) and all(abs(v)<=1e-4 for i,v in enumerate(freqs) if i not in idx),
                    "Only projected rigid-body zeros may be excluded")
            freqs=[freqs[i] for i in idx]
        checked(freqs,"No native frequencies detected in the designated file")
        data["frequencies_cm"]=freqs
    return data,finished

def merge(job,events):
    final,thermal=job["energy_job"],job["thermal_job"]
    for i,rec in enumerate(job["native_jobs"]):
        path,role=rec["log"],rec["role"]
        fields,finished=native_qc(path,rec["engine"],role,job)
        event=dict(path=path,normal_termination=finished,role=role,measurements=sorted(fields),
                   settings=rec.get("settings",{}),electronic_source=i==final,thermal_source=i==thermal)
        events.append(event)
        if i==final:
            job.update(output_sha256=file_hash(path),input_sha256=file_hash(rec["input"]))
            if "E" in fields:
                bind(job,"E",fields["E"])
            job["scf"]="converged" if (finished and "E" in job and fields.get("scf")=="converged") else "incomplete"
            for k in ("protocol_issue","wave_issue","electron_order_issue"):
                if k in job:
                    event[k]=job[k]
        if role in ("opt","combined"):
            for k in ("opt","opt_steps"):
                if k in fields:
                    bind(job,k,fields[k])
            job["opt_scf"]="converged" if finished and fields.get("scf")=="converged" else "incomplete"
            if job["opt_scf"]!="converged":
                job["opt"]="unconverged"
        if i==thermal:
            if not finished or fields.get("scf")=="incomplete":
                job["frequencies_cm"]=[]
                event["issue"]="No completed frequency calculation with normal termination"
                for key in ("E_freq","ZPE","dH","dG","H","G"):
                    job.pop(key,None)
                continue
            if "E" in fields:
                bind(job,"E_freq",fields["E"])
            if i==final and "E" in job:
                bind(job,"E_freq",job["E"])
            for k in ("frequencies_cm","ZPE","dH","dG","temperature_K","H","G"):
                if k in fields:
                    bind(job,k,fields[k])
    # Subtract the native electronic energy of the thermal job only. Corrections
    # already expressed as deltas include ZPE and must not receive it a second time.
    for total,delta in (("H","dH"),("G","dG")):
        if total in job:
            if "E_freq" not in job and job["shared_reference"] and "E" in job:
                # Older exports of one common method may contain only one reference.
                job["E_freq"]=job["E"]
            checked("E_freq" in job,"Thermal total without its electronic reference")
            bind(job,delta,job[total]-job["E_freq"])
    if thermal is not None:
        events[thermal]["thermal_quantities_kJ_mol"]={k:job[k] for k in ("E_freq","ZPE","dH","dG") if k in job}
    if "E" in job:
        events[final]["electronic_energy_kJ_mol"]=job["E"]


def normalize(data):
    checked(set(data["systems"])==set(NAMES),"Unexpected internal solvent inventory")
    log={}
    for sid,item in data["systems"].items():
        try:
            trace=log[sid]={}
            for label in ("first","final"):
                key=label+"_xyz"
                if item.get(key):
                    bind(item,label,xyz(item[key]))
                    trace[label]=item[key]
            if "final" in item and item.get("AB",{}).get("geometry_sha256"):
                checked(bool(item.get("final_geometry_sha256")),"Record the mapped final XYZ identity")
            if item.get("attempt_log"):
                attempts=item["attempt_log"]
                checked(all(a["sequence"]<b["sequence"] for a,b in zip(attempts,attempts[1:])),
                        "Invalid attempt chronology")
                launched=[v for v in attempts if v["launched"]]
                bind(item,"attempts",len(launched))
                if launched:
                    path=launched[0]["first_xyz"]
                    bind(item,"first",xyz(path))
                    item["first_linked"]=bool(launched[0]["first_verified"])
                    trace["attempts"]=[{k:v.get(k) for k in ("sequence","branch","first_verified","linked","reason")}
                                       for v in launched]
                    trace["chronology"]="first recorded input, no independent timestamp"
                    branch=item.get("selected_branch")
                    bind(item,"selected_attempt",next((j for j,v in enumerate(launched,1) if v["branch"]==branch),0))
                trace["blocked_attempts"]=len(attempts)-len(launched)
            for label in ("AB","A","B","Af","Bf"):
                job=item.get(label,{})
                if job:
                    try:
                        merge(job,trace.setdefault(label,[]))
                    except ERRORS as exc:
                        item.setdefault("incomplete",{})[label]=str(exc)[:200]
                        item[label]={}
            # The scorer now reads each native field group once and releases it on return.
            # No full-grid copies are written to the verifier log volume.
            for key in ("density","igmh"):
                if item.get(key+"_cubes") or item.get(key):
                    trace[key]=item.get(key+"_cubes",item.get(key))
            for pt in item.get("bcp",{}).values():
                if pt.get("position_unit","bohr") in ("A","Å","angstrom"):
                    pt["values"]=[x/0.529177210903 for x in pt["values"][:3]]+pt["values"][3:]
                else:
                    checked(pt.get("position_unit","bohr")=="bohr","Unknown native BCP length unit")
            trace["incomplete"]=item.get("incomplete",{})
        except ERRORS as exc:
            data["unreadable"][sid]=str(exc)[:200]
            data["systems"][sid]={}
    log["unreadable"]=data.get("unreadable",{})
    return log
