"""Nearest terminal N distances for the only Arg/Arg pair at positions 42 and 111."""
import json,os
from pathlib import Path as P
import mdtraj as md
from scipy.spatial.distance import cdist
os.chdir(P(__file__).resolve().parent)
x={}
for p in sorted(P('work').glob('*/solved.pdb')):
 t=md.load(str(p));rr=[t.top.residue(i-1) for i in (42,111)]
 if any(a.code!='R' for a in rr):continue
 a,b=[t.xyz[0,[v.index for v in r.atoms if v.name in ['NH1','NH2','NE']]]for r in rr]
 x[p.parent.name]=round(10*float(cdist(a,b).min()),3)
print(x);P('arginines.json').write_text(json.dumps(x,indent=2))
