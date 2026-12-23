"""Analyze only ranked poses. No identifiers of preferred ligands are supplied."""
import itertools,json,csv,os
from collections import Counter
from pathlib import Path
from rdkit import Chem
from scipy.spatial.distance import cdist
import numpy as np
os.chdir(Path(__file__).resolve().parent)
boxes=json.load(open('boxes.json')); rows=[]; coords={};poses={}
def atoms(file):
 l=[]
 for a in file.read_text().splitlines():
    if a.startswith('ENDMDL'):break
    if a.startswith(('ATOM','HETATM')) and not a.split()[-1].startswith('H'):l.append(a)
 return l,np.array([[float(v[i:i+8]) for i in (30,38,46)] for v in l])
p=Path('run')
ag,receptor=atoms(p/'protein.pdbqt')
for f in sorted(p.glob('*_B*_*.pdbqt')):
 func,b,k,s=f.stem.split('_')
 score=float(f.read_text().split('VINA RESULT:')[1].split()[0])
 lg,x=atoms(f)
 assert x.shape[0]==Chem.SDMolSupplier(str(Path('../data/ligands')/f'{k}.sdf'))[0].GetNumHeavyAtoms()
 dist=cdist(x,receptor);hits=sorted({ag[i][17:20]+str(int(ag[i][22:26])) for i in np.where(dist.min(0)<4.0)[0]})
 rows.append(dict(function=func,box=b,id=k,seed=int(s),score=score,min_heavy_A=round(float(dist.min()),3),contacts=' '.join(hits),centroid_A=' '.join(str(round(float(v),2)) for v in x.mean(0))))
 poses[func,b,k,int(s)]=(score,set(hits),x.mean(0))
with open('poses.csv','w') as h:
 w=csv.DictWriter(h,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
assert len(poses)==288
