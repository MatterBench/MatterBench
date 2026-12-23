import json,csv,os,numpy as np
from rdkit import Chem
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
rows=[];result={}
p={m.GetProp('_Name'):m for m in Chem.SDMolSupplier('poses.sdf')}
for m in Chem.SDMolSupplier('rescored.sdf'):
 name=m.GetProp('_Name')
 f,b,k,s=name.split('_')
 from scipy.spatial.distance import cdist
 # GNINA reorders atoms. Verify the molecular graph and one-to-one heavy-atom correspondence.
 ref=p[name]
 D=cdist(ref.GetConformer().GetPositions(),m.GetConformer().GetPositions())
 assert D.shape[0]==D.shape[1]==len(set(D.argmin(1))) and D.min(axis=1).max()<.002
 assert Chem.MolToSmiles(ref)==Chem.MolToSmiles(m),name
 rows.append(dict(function=f,box=b,id=k,seed=s,pose=float(m.GetProp('CNNscore')),affinity=float(m.GetProp('CNNaffinity'))))
assert len(rows)==len(p)==288
with open('cnn.csv','w') as h:w=csv.DictWriter(h,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
def best(item):
 v=[t for t in rows if t['id']==item]
 def numbers(seq):
    return [round(float(np.median([r[k] for r in seq])),4) for k in ('pose','affinity')]
 sel=[max([t for t in v if t['seed']==s],key=lambda q:q['pose']) for s in sorted(set(t['seed'] for t in v))]
 return dict(pooled_medians=numbers(v),top_pose_medians=numbers(sel),top_boxes=[r['box'] for r in sel],by_box={b:numbers([t for t in v if t['box']==b]) for b in ['B1','B2','B3','B4']})
result={item:best(item) for item in sorted(set(r['id']for r in rows))}
print(result)
Path('cnn.json').write_text(json.dumps(result,indent=2))
