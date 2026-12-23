"""Trace each solvent independently to the recorded attempts, electronic jobs and poses."""
import hashlib
import json
from collections import Counter
import numpy as np
from evidence import checked, file_id, file, positions, object_file, original, logged, source_values
from records import bind, stream
from review import NAMES
from qc_source import production,attempt,first_placement,analysis_sources
from verify import read_json
from grid_proof import igmh_record,ERRORS


def key(syms,coords):
    payload=[syms,np.round(coords,8).tolist()]
    return hashlib.sha256(json.dumps(payload,separators=(",",":")).encode()).hexdigest()


def job(label,raw,protocol,geometry,fragments):
    if not raw:
        return {}
    j={k:raw[k] for k in ("charge","multiplicity","solvent","periodic","diffuse_functions","Pb_I_ecp_electrons",
            "basis_scope","cavity","constraint_count","linear","scale","temperature_K","state","pressure_Pa",
            "omitted","mode_terms","vibrational_indices","hartree_to_kJ_mol") if k in raw}
    checked(abs(j.get("hartree_to_kJ_mol",2625.4996394799)-2625.4996394799)<0.01,"Energy units")
    symbols,x=positions(raw["xyz"])
    if label=="AB":
        checked(symbols==geometry[0] and np.allclose(x,geometry[1],rtol=0,atol=1e-6),"Wrong final structure")
    if label in ("Af","Bf"):
        target=fragments[label[0]]
        checked(symbols==target[0] and np.allclose(x,target[1],rtol=0,atol=1e-6),"Frozen fragments changed")
        x=target[1]
    if label in ("A","B"):
        checked(Counter(symbols)==Counter(fragments[label][0]),"Wrong reference species")
    if label=="AB":
        j.update(fragment_A=key(*fragments["A"]),fragment_B=key(*fragments["B"]))
    if label in ("AB","A","B"):
        j["linear"]=bool(np.linalg.matrix_rank(x-x.mean(0),tol=1e-4)<=1) if "linear" not in j else j["linear"]
    j.update(atom_count=len(symbols),geometry_sha256=key(symbols,x),method_sha256=file_id(raw["protocol"]))
    jobs=raw["native_jobs"]
    roles=[v["role"] for v in jobs]
    if label in ("AB","A","B"):
        checked(roles and roles[0] in ("opt","combined") and len(roles)==len(set(roles))
                and set(roles[1:])<=({"single","freq"} if roles[0]=="opt" else {"single"}),"Job sequence")
    else:
        checked(roles==["single"],"Expected a frozen-fragment job")
    logs=[v["log"] for v in jobs]
    checked(len({logged(path) for path in logs})==len(logs),"Repeated job output")
    thermal=next((i for i,k in enumerate(roles) if k in ("freq","combined")),None)
    # An explicit single point determines the electronic observables. Without one,
    # a native E record may identify the energy in an optimization or a frequency log.
    sources=dict(raw.get("sources",{}))
    if "E_ref" in sources:
        checked("E_freq" not in sources,"Duplicate thermal energy reference")
        sources["E_freq"]=sources.pop("E_ref")
    final=roles.index("single") if "single" in roles else sources.get("E",[[0]])[0][0]
    checked(type(final) is int and 0<=final<len(jobs),"Invalid energy source")
    methods=[production(rec,symbols,(symbols,x),electronic=(idx==final))
             for idx,rec in enumerate(jobs)]
    signature,cores,augmented=methods[final]
    checked(j["solvent"]=="DMF" and j["periodic"] is False,"Contradictory solvent declaration")
    valid=bool(protocol==j["method_sha256"] and augmented and
               type(j.get("diffuse_functions")) in (int,float) and j["diffuse_functions"]>0)
    if set(cores)&{"Pb","I"}:
        reported=j["Pb_I_ecp_electrons"]
        if isinstance(reported,dict):
            valid &= reported=={e:cores[e] for e in ("Pb","I") if e in cores}
            j["Pb_I_ecp_electrons"]=list(reported.values())
        else:
            valid &= sorted(set(reported))==sorted({cores[e] for e in ("Pb","I") if e in cores})
    j.update(native_signature=signature,cores=cores,symbols=symbols,method_verified=bool(valid),
             native_jobs=jobs,energy_job=final,thermal_job=thermal,exit_code=0,
             shared_reference=thermal is not None and methods[final][:2]==methods[thermal][:2])
    if not valid:
        j["protocol_issue"]="Unverified final electronic method, diffuse basis or ECP"
    # A field is linked to the job that actually produced it. No optimization
    # energy can overwrite a designated final energy or a thermal correction.
    checked(set(sources)<={"E","E_freq","ZPE","dH","dG","temperature_K","frequencies_cm","H","G"},
            "Unexpected quantity")
    for k,refs in sources.items():
        expected=final if k=="E" else thermal
        checked(refs and all(type(r[0]) is int and r[0]==expected for r in refs)
                and (k=="frequencies_cm" or len(refs)==1),"Wrong job or cardinality for "+k)
    for k,v in source_values(sources,logs,j.get("hartree_to_kJ_mol",2625.4996394799)).items():
        bind(j,k,v)
    j["source_jobs"]={k:refs[0][0] for k,refs in sources.items()}
    for kind in ("wave","electron_order"):
        if raw.get(kind):
            try:
                digest=file_id(raw[kind])
                if kind=="wave":
                    origin=jobs[final].get("wave")
                    if origin:
                        checked(file_id(origin)==digest,"Wrong wavefunction record")
                    if any(m[:2]!=methods[final][:2] for m in methods):
                        from qc_source import lines
                        from grid_proof import named
                        rec=jobs[final]
                        checked(origin or any(named("".join(lines(rec[k])),raw[kind]) for k in ("input","log")),
                                "Missing source of analyzed wavefunction")
                        for q,other in enumerate(jobs):
                            if methods[q][:2]!=methods[final][:2] and other.get("wave"):
                                checked(file_id(other["wave"])!=digest,"Wavefunction belongs to another method")
                j[kind+"_sha256"]=digest
            except ERRORS as exc:
                j[kind+"_issue"]=str(exc)[:180]
    return j


def attempt_history(value):
    if type(value) is str:
        value=read_json(file(value))
    checked(type(value) is list and all(type(x) is dict for x in value),"Expected a JSON array of attempts")
    original(value)
    return value


def assemble_one(row,method):
    attempts=attempt_history(row["attempt_log"])
    # Reuse addresses only for the identical raw input/output pair.
    jobs=row.get("AB",{}).get("native_jobs",[])
    mapped={(r["input"],r["log"]):r for r in jobs if isinstance(r,dict) and
            r.get("role") in ("opt","combined") and r.get("engine") in ("mapped","xtb")}
    for branch in attempts:
        for ev in branch.get("evaluations") or [branch]:
            ref=mapped.get((ev.get("input"),ev.get("log")))
            if ref:
                for field in ("input_frame","coordinate_file","output_frames","engine","trajectory","role"):
                    if field in ref:
                        ev.setdefault(field,ref[field])
    seq=[a["sequence"] for a in attempts]
    ids=[a["branch"] for a in attempts]
    checked(all(type(i) is int and i>0 for i in seq) and len(ids)==len(set(ids))
            and all(type(k) is str and k for k in ids) and seq==sorted(set(seq)), "Ambiguous attempt history")
    item={"cas":row["cas"],"attempt_log":[],"selected_branch":row.get("selected_branch")}
    seen=set()
    for a in attempts:
        file(a["first_xyz"])
        logged(a["log"])
        branch=dict(sequence=a["sequence"],branch=a["branch"],launched=True,first_xyz=a["first_xyz"])
        branch["first_verified"]=False
        try:
            branch["first_verified"]=first_placement(a)
            input_id,logs=attempt(a)
            checked(not seen.intersection(logs),"Reused attempt record")
            seen.update(logs)
            branch.update(input_id=input_id,linked=True)
        except ERRORS as exc:
            branch.update(linked=False,reason=str(exc)[:160])
        item["attempt_log"].append(branch)
    if not attempts or not row.get("final_xyz") or row.get("selected_branch") not in ids:
        return item
    if ids.index(row["selected_branch"])>=3:
        return item
    item["final_xyz"]=row["final_xyz"]
    symbols,x=positions(row["final_xyz"])
    a,b=row["groups"]
    checked(len(a)>0 and len(b)==3 and all(type(i) is int for i in a+b) and sorted(a+b)==list(range(len(x))),"Fragments")
    item.update(groups=[a,b],final_geometry_sha256=key(symbols,x))
    fragments={label:([symbols[j] for j in idx],x[idx]) for label,idx in (("A",a),("B",b))}
    for label in ("AB","A","B","Af","Bf"):
        try:
            item[label]=job(label,row.get(label),method,(symbols,x),fragments)
        except ERRORS as exc:
            item[label]={}
            item.setdefault("incomplete",{})[label]=str(exc)[:160]
    if item["AB"]:
        selected=attempts[ids.index(row["selected_branch"])]
        item["selected_linked"]=any(file_id(v["log"])==file_id(selected["log"])
                    and file_id(v["input"])==item["attempt_log"][ids.index(row["selected_branch"])].get("input_id")
                    for v in item["AB"]["native_jobs"] if v["role"] in ("opt","combined"))
    if row.get("analysis"):
        try:
            analysis(item,row)
        except ERRORS as exc:
            item.setdefault("incomplete",{})["analysis"]=str(exc)[:180]
    return item


def analysis(item,row):
    d=object_file(row["analysis"])
    original(d)
    for name in ("dipole_D","cm5","cm5_scale","charge_half_lsb","igmh_groups","density_iso","igmh_iso",
                 "color_limits","density_convention","density","igmh","density_cubes","igmh_cubes","bcp","search_points","contact_points"):
        if name in d:
            item[name]=d[name]
    for name in ("density","igmh"):
        if item.get(name):
            file(item[name])
    if d.get("wave") and d.get("electron_order"):
        item.update(analysis_sha256=file_id(d["wave"]),analysis_order_sha256=file_id(d["electron_order"]))
    if d.get("xyz"):
        item["analysis_geometry_sha256"]=key(*positions(d["xyz"]))
    logged(d["analysis_log"])
    try:
        item["igmh_proof"]=igmh_record(item,d)
    except ERRORS as exc:
        item.setdefault("incomplete",{})["igmh"]=str(exc)[:200]
    try:
        analysis_sources(item,d)
    except (ValueError,KeyError,TypeError,IndexError,StopIteration) as exc:
        item.setdefault("incomplete",{})["analysis"]=str(exc)[:200]


def assemble(rec):
    method=file_id(rec["protocol"])
    checked(isinstance(rec["systems"],dict) and set(rec["systems"])<=set(NAMES),"Unexpected solvent")
    out={"systems":{},"method_sha256":method,"unreadable":{},"submitted":tuple(rec["systems"])}
    for sid in NAMES:
        row=rec["systems"].get(sid)
        try:
            if row is not None:
                checked(isinstance(row,dict),"Invalid solvent record")
                original(row)
            out["systems"][sid]=assemble_one(row,method) if row else {}
        except ERRORS as e:
            out["unreadable"][sid]=str(e)[:200]
            out["systems"][sid]={}
    for sid,item in out["systems"].items():
        primary=item.get("AB",{})
        for label in ("A","B","Af","Bf"):
            ref=item.get(label,{})
            if ref and (not primary.get("method_verified") or ref["native_signature"]!=primary.get("native_signature") or
                        any(primary.get("cores",{}).get(e)!=ref["cores"].get(e) for e in ref["symbols"])):
                ref["method_verified"]=False
                item.setdefault("incomplete",{})[label]="Inconsistent production protocol"
    return out


def mapped_native(j,rec):
    import re
    with stream(rec["log"]) as f:
        lines=f.readlines()
    def marker(k):
        i=rec[k]
        checked(type(i) is int and 1<=i<=len(lines),"Missing native event")
        return lines[i-1].lower()
    def has(k,pat):
        return bool(re.search(pat,marker(k)))
    ok=bool(rec.get("end_line") and rec.get("scf_line")) and has("end_line",r"normal termination|terminated normally|program ended|finished successfully|calculation completed")
    ok=ok and has("scf_line",r"converged|scf done|convergence reached") and "not converged" not in marker("scf_line")
    data={}
    data["scf"]="converged" if ok else "incomplete"
    if rec["role"] in ("opt","combined"):
        yes=has("opt_line",r"optimization completed|optimization (?:has )?converged|geometry converged|stationary point found")
        steps=int(yes)
        if not yes and marker("opt_line").strip()=="converged! =d":
            i=rec["opt_line"]-1
            region=lines[max(0,i-18):i]
            steps=sum(bool(re.match(r"^\s*cycle\s+\d+:\s*E\s*=",s,re.I)) for s in lines[:i])
            yes=bool(steps and rec["scf_line"]<rec["opt_line"]<rec["end_line"]
                     and any(re.search(r"\bGrad\s*=|Gradient",s,re.I) for s in region)
                     and any(re.search(r"^\s*Final optimization Cartesian coordinates",s,re.I)
                             for s in lines[i+1:rec["end_line"]]))
        data.update(opt="converged" if yes and ok else "unconverged",opt_steps=steps if yes and ok else 0)
    if rec["role"] in ("freq","combined") and not j.get("frequencies_cm"):
        data["frequencies_cm"]=[]
    return data,ok
