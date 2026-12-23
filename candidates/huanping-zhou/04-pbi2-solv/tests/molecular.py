"""Evaluate native molecular tight-binding records without launching a solver."""
from pathlib import Path
import math
import re
import numpy as np
from records import checked, number, FLOAT
from qc_source import block, lines, marked, coincident, input_frame, clean


def recognized(log):
    return any(re.match(r"^\s*\*?\s*xtb version\s+\d",s,re.I) for s in log[:80])


def one(log,pattern):
    rows=[m[1] for s in log if (m:=re.fullmatch(pattern,s.strip(),re.I))]
    checked(len(rows)==1,"Missing or ambiguous native record: "+pattern)
    return rows[0]


def frames(rec,log,n):
    """Bind the native XYZ and first/last steps to the optimizer output."""
    source=input_frame(rec,n)
    name=one(log,r"coordinate file\s*:\s*(.+)")
    inp=rec.get("coordinate_file") or rec["input"]
    checked(Path(name).name==Path(inp).name and Path(inp).suffix.lower()==".xyz",
            "Different molecular input in driver output")
    final=marked(log,r"final structure:")
    role=rec.get("role")
    if role=="freq":
        checked(not final and not marked(log,r".*geometry optimization converged.*"),
                "Frequency calculation includes a new optimization")
        return [source]
    checked(len(final)==1 and int(log[final[0]+2])==n,"Missing optimized coordinates")
    last=block(log,dict(line=final[0]+5,element=0,x=1),n)
    trajectory=rec.get("trajectory") or Path(rec["log"]).with_name("xtbopt.log").as_posix()
    data=lines(trajectory)
    energies=[number(t[1]) for s in log if
              (t:=re.match(r"^\s*\*\s+total energy\s*:\s*("+FLOAT+r")\s+Eh",s,re.I))]
    checked(energies and len(data)==(n+2)*len(energies),"Missing optimizer trajectory steps")
    for i,e in enumerate(energies):
        k=i*(n+2)
        m=re.match(r"\s*energy:\s*("+FLOAT+r")\s+gnorm:",data[k+1],re.I)
        checked(int(data[k])==n and m and abs(number(m[1])-e)<=5.01e-8,"Trajectory energy mismatch")
        frame=block(data,dict(line=k+3,element=0,x=1),n)
        checked(frame[0]==source[0],"Optimizer atom order changed")
        if not i:
            checked(coincident(frame,source),"Different first optimizer frame")
    checked(coincident(frame,last),"Conflicting final trajectory frame")
    return [source,last]


def validate(rec,log,target):
    """Return a non-production signature. A final electronic source is checked elsewhere."""
    role=rec["role"]
    call=one(log,r"program call\s*:\s*(.+)").lower().split()
    method=one_or_same(log,r":\s*Hamiltonian\s+(GFN[12]-xTB)\s*:")
    solvent=one_or_same(log,r"Solvent\s+(\S+)")
    continuum=one_or_same(log,r"\*\s*Solvation model:\s+(ALPB|GBSA)")
    checked(solvent=="DMF" and "--"+continuum.lower() in call and
            call[call.index("--"+continuum.lower())+1]=="dmf","Implicit DMF not verified")
    checked(number(one_or_same(log,r":\s*net charge\s+("+FLOAT+r")\s*:"))==0 and
            number(one_or_same(log,r":\s*unpaired electrons\s+("+FLOAT+r")\s*:"))==0,
            "Expected a neutral singlet")
    text="".join(s for s in log if not re.fullmatch(
        r"\s*(?:fixed|frozen) atoms(?: in %)?\s*:\s*0(?:\.0+)?(?:\s+0)?\s*",s,re.I))
    checked(not re.search(r"(?im)^\s*\$(?:fix|constrain|periodic)|\b(?:fixed atoms|frozen atoms|constrained optimization|periodic calculation)\b",text)
            and not {"--pbc","--optimize-cell","--metadyn","--md","--path","--spinpol"}&set(call),
            "Expected a free molecule without constraints")
    if "--input" in call or "-i" in call:
        key="--input" if "--input" in call else "-i"
        param=rec["control_file"]
        checked(Path(param).name==Path(call[call.index(key)+1]).name and
                not re.search(r"(?im)^\s*\$(?:fix|constrain|periodic|wall|metadyn|scan|embedding)", "".join(lines(param))),
                "Unverified control file or external constraint")
    checked(len(marked(log,r"normal termination of xtb"))==1 and
            re.search(r"(?i)convergence criteria satisfied after\s+\d+",text) and
            not re.search(r"(?i)failed to converge|abnormal termination|scc (?:not converged|failed)",text),
            "Incomplete native electronic calculation")
    settings=rec.get("settings",{})
    for key,actual in (("method",method),("functional",method),("continuum",continuum),("solvent",solvent)):
        if key in settings:
            checked(clean(settings[key])==clean(actual),"Incorrect method setting: "+key)
    endpoints=frames(rec,log,len(target[0]))
    checked(coincident(endpoints[-1],target),"Calculation uses another geometry")
    if role in ("opt","combined"):
        steps=int(one(log,r"\*+\s*geometry optimization converged after\s+(\d+)\s+iterations?\s*\*+"))
        checked(steps>0,"No completed optimization")
    if role in ("freq","combined"):
        checked(any("projected vibrational frequencies" in x.lower() for x in log),
                "No vibration record")
    return (method,"internal",continuum,solvent,"internal"),{},False


def one_or_same(log,pattern):
    values={m[1].upper() for s in log if (m:=re.fullmatch(pattern,s.strip(),re.I))}
    checked(len(values)==1,"Missing or conflicting active setting: "+pattern)
    return values.pop()


def measured(rec,job):
    log=lines(rec["log"])
    result={"scf":"converged"}
    if rec["role"] in ("opt","combined"):
        steps=one(log,r"\*+\s*geometry optimization converged after\s+(\d+)\s+iterations?\s*\*+")
        result.update(opt="converged",opt_steps=int(steps))
    if rec["role"]=="opt":
        return result,True
    n=job["atom_count"]
    rigid=5 if job["linear"] else 6
    starts=[i for i,line in enumerate(log) if "projected vibrational frequencies" in line.lower()]
    checked(starts,"Missing native spectrum")
    values=[]
    for line in log[starts[-1]+1:]:
        if not re.match(r"^\s*eigval\s*:",line,re.I):
            break
        values.extend(number(x) for x in line.split(":",1)[1].split())
    checked(len(values)==3*n and number(one_or_same(log,r":\s*scaling factor\s+("+FLOAT+r")\s*:"))==1,
            "Incomplete or scaled native spectrum")
    # Remove only the projected rigid zeros. A negative vibration can precede them.
    dropped=sorted(range(3*n),key=lambda i:abs(values[i]))[:rigid]
    checked(all(values[i]==0 for i in dropped),"Unresolved rigid modes")
    modes=[x for i,x in enumerate(values) if i not in dropped]
    result.update(frequencies_cm=modes,temperature_K=298.15)
    # Derive harmonic quantities from the printed ROT/TR rows and signed spectrum,
    # independent of any built-in interpolation for free rotors.
    header=marked(log,r"temp\.\s+\(K\)\s+partition function.*entropy")
    checked(len(header)==1,"Missing thermal partition table")
    rows=log[header[0]+1:]
    starts=[i for i,s in enumerate(rows) if re.match(r"^\s*298\.15\s+VIB\s",s)]
    checked(len(starts)==1,"Missing 298.15 K thermochemistry")
    table=rows[starts[0]:]
    stop=next(i for i,s in enumerate(table) if s.strip().startswith("TOT "))
    terms=[line.split() for line in table[:stop] if line.split() and line.split()[0] in ("TR","ROT")]
    checked(sorted(a[0] for a in terms)==["ROT","TR"],"Missing translation or rotation")
    zpe=0.
    dh=sum(number(t[-3]) for t in terms)*.004184
    dg=dh-298.15*sum(number(t[-1]) for t in terms)*.004184
    omitted=[i for i,x in enumerate(modes) if x<=0]
    checked(job.get("omitted")==omitted,"Report all omitted nonpositive harmonic modes")
    rt=.00831446261815324*298.15
    for w in modes:
        if w<=0:
            continue
        x=1.4387768775039338*w/298.15
        zpe+=rt*x/2
        dh+=rt*x*(.5+1/math.expm1(x))
        dg+=rt*(x/2+math.log(-math.expm1(-x)))
    result.update(ZPE=zpe,dH=dh,dG=dg)
    return result,True
