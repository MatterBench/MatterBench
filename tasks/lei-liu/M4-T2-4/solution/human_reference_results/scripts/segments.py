"""Trace ligand moieties in the receptor frame. Distances refer to heavy atoms."""
from rdkit import Chem
from scipy.spatial.distance import cdist
from pathlib import Path as P
import numpy as np, json, csv,os
os.chdir(P(__file__).resolve().parent)
rec=[s for s in P('../public/model_apo.pdb').read_text().splitlines() if s.startswith('ATOM') and s[76:78].strip()!='H']
coord=np.array([[float(s[i:i+8]) for i in (30,38,46)] for s in rec])
ids=[s[17:20]+str(int(s[22:26])) for s in rec]
polar=np.array([s[76:78].strip() in ('N','O') for s in rec])
features={'sulfonamide':'S(=O)(=O)N','difluoromethyl':'[CH](F)F','cyclohexyl':'C1CCCCC1','methyl_oxazole':'Cc1cnco1','isobutyl':'[CH2][CH]([CH3])[CH3]','cyclopentyl_ring':'C1CCCC1'}
rows=[]
for mol in Chem.SDMolSupplier('poses.sdf'):
 n=mol.GetProp('_Name')
 score,box,key,seed=n.split('_')
 d=cdist(mol.GetConformer().GetPositions(),coord)
 for name,smarts in features.items():
  ix=mol.GetSubstructMatch(Chem.MolFromSmarts(smarts))
  if not ix:continue
  close=np.where(d[list(ix)].min(0)<4.0)[0]
  pa=[a for a in ix if mol.GetAtomWithIdx(a).GetAtomicNum() in (7,8)]
  pc=np.where((d[pa].min(0)<=3.5)&polar)[0] if pa else []
  rows.append(dict(id=key,function=score,box=box,seed=seed,group=name,
   contacts=' '.join(sorted({ids[j] for j in close})),polar_proximity=' '.join(sorted({ids[j]for j in pc}))))
assert len({(r['id'],r['function'],r['box'],r['seed']) for r in rows})==288
with open('segments.csv','w') as f:
 w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
