"""Native production geometry input for task 01, independent of the simulation engine."""
import shlex
import csv
import numpy as np
from records import stream,derived,number,checked
from measure import native

def extxyz(path,metadata):
    fields={"Pb_A":[],"X_A":[],"cell_A":[],"time_ps":[],"kinetic_K":[]}
    with stream(path) as f:
        for first in f:
            if not first.strip():
                continue
            n=int(first)
            header=dict(tok.split("=",1) for tok in shlex.split(next(f)) if "=" in tok)
            props=header.get("Properties","species:S:1:pos:R:3").split(":")
            idx={}
            start=0
            for i in range(0,len(props),3):
                idx[props[i]]=start
                start+=int(props[i+2])
            pb,x=[],[]
            for _ in range(n):
                parts=next(f).split()
                label=parts[idx["species"]]
                if label in ("Pb","Br","Cl","I"):
                    offset=idx["pos"]
                    (pb if label=="Pb" else x).append(list(map(number,parts[offset:offset+3])))
            fields["Pb_A"].append(pb)
            fields["X_A"].append(x)
            fields["cell_A"].append(np.array(list(map(number,header["Lattice"].split()))).reshape(3,3))
            if "time_ps" in header:
                fields["time_ps"].append(number(header["time_ps"]))
            else:
                fields["time_ps"].append(number(header[metadata["time_key"]])*number(metadata["time_to_ps"]))
            if "kinetic_K" in header:
                fields["kinetic_K"].append(number(header["kinetic_K"]))
    if not fields["kinetic_K"]:
        del fields["kinetic_K"]
    checked(fields["time_ps"] and all(len(v)==len(fields["time_ps"]) for v in fields.values()),
            "Empty or inconsistent extended XYZ export")
    return derived(**{k:np.asarray(v) for k,v in fields.items()})

def stats(series,t=None):
    if not len(series):
        return None
    a=np.asarray(series,dtype=float)
    checked(a.ndim==1 and np.isfinite(a).all(),"Invalid production series")
    means=[float(np.mean(x)) for x in np.array_split(a,min(4,len(a)))]
    result=dict(sample_mean=float(a.mean()),block_means=means,block_range=max(means)-min(means),
                samples=len(a))
    if t is not None and len(t)>1:
        checked(len(t)==len(a) and np.all(np.diff(t)>0),"Invalid thermal timeline")
        result["time_mean"]=float(np.trapz(a,t)/(t[-1]-t[0]))
    return result

def normalize(data):
    trace={}
    for label,run in data["runs"].items():
        for q in ("temperature_K","pressure_bar"):
            # Legacy fields were the control parameters, never the observed means.
            if "target_"+q not in run and q in run:
                run["target_"+q]=run[q]
        if run.get("extxyz"):
            run["trajectory"]=extxyz(run["extxyz"],run)
        diag=trace[label]=dict(target_K=run.get("target_temperature_K"),
                                target_bar=run.get("target_pressure_bar"),temperature=None,
                                source=run.get("extxyz",run.get("trajectory")))
        if run.get("temperature_csv"):
            with stream(run["temperature_csv"]) as f:
                rows=list(csv.DictReader(f))
            t=np.array([number(x["time_ps"]) for x in rows])
            a=np.array([number(x["kinetic_K"]) for x in rows])
            left=run["equil_ps"]
            sel=(t>=left)&(t<=left+run["production_ps"]+1e-7)
            diag["temperature"]=stats(a[sel],t[sel])
        elif run.get("trajectory"):
            with np.load(native(run["trajectory"]),allow_pickle=False) as z:
                if "kinetic_K" in z:
                    diag["temperature"]=stats(z["kinetic_K"],z["time_ps"])
        if diag["temperature"]:
            v=diag["temperature"]
            v["offset_from_target_K"]=v.get("time_mean",v["sample_mean"])-run["target_temperature_K"]
    return trace
