"""Rigid apo screen. Run from this file's directory. Input files in ../data."""
from pathlib import Path as P
import json,itertools,subprocess as sp,os,sys,shutil,csv,time
import numpy as np
from scipy.spatial import cKDTree
from concurrent.futures import ThreadPoolExecutor
from rdkit import Chem
os.chdir(P(__file__).resolve().parent)
D=P('../data');R=P('run');R.mkdir(exist_ok=True)
S=[1709,2603,4583]
mol={r['id']:D/r['structure_file'] for r in csv.DictReader((D/'candidates.csv').open())}
def pockets():
 lines=[a for a in (D/'model_apo.pdb').read_text().splitlines() if a.startswith('ATOM') and a[76:78].strip()!='H']
 xyz=np.array([[float(a[i:i+8]) for i in (30,38,46)] for a in lines])
 tree=cKDTree(xyz)
 g=np.stack(np.meshgrid(*[np.arange(a,b,1.5) for a,b in zip(xyz.min(0),xyz.max(0))]),-1).reshape(-1,3)
 near=tree.query(g)[0];g=g[(near>=3.3)&(near<=5.0)]
 dirs=np.array([p for p in itertools.product((-1,0,1),repeat=3) if any(p)])
 dirs=dirs/np.linalg.norm(dirs,axis=1)[:,None]
 hits=np.zeros((len(g),len(dirs)),bool)
 for rad in (2.,4.,6.,8.):
    hits|=tree.query(g[:,None,:]+rad*dirs,distance_upper_bound=2.65)[0]<2.65
 counts=hits.sum(1)
 # Integrate buried probe density within 6 Å to prefer pockets with usable volume.
 nbr=cKDTree(g).query_ball_point(g,6)
 score=np.array([np.maximum(counts[ix]-13,0).sum() for ix in nbr],float)
 boxes=[]
 for ix in np.argsort(-score,kind='stable'):
    if counts[ix]<16 or any(np.linalg.norm(g[ix]-b['center'])<14 for b in boxes):continue
    a=g[ix].round(3)
    res=sorted(set(l[17:20]+str(int(l[22:26])) for l,r in zip(lines,xyz) if np.linalg.norm(r-a)<=6))
    boxes.append(dict(id='B'+str(len(boxes)+1),center=a.tolist(),rays=int(counts[ix]),density=score[ix],near=res))
    if len(boxes)==4:break
 assert len(boxes)==4
 return boxes
def prepare(tool,*args):
 script=shutil.which(tool)
 if not script:raise FileNotFoundError(tool)
 sp.run([sys.executable,script,*map(str,args)],check=True)
boxes=pockets()
P('boxes.json').write_text(json.dumps(boxes,indent=2));print(boxes,flush=True)
prepare('mk_prepare_receptor.py','--read_pdb',D/'model_apo.pdb','-o',R/'protein','-p')
for k,p in mol.items():
 prepare('mk_prepare_ligand.py','-i',p,'-o',R/(k+'.pdbqt'))
 orig=Chem.SDMolSupplier(str(p))[0]
 smi=(R/(k+'.pdbqt')).read_text().splitlines()[0].split()[2]
 assert Chem.MolToSmiles(orig)==Chem.MolToSmiles(Chem.MolFromSmiles(smi))
assert len({v[22:26] for v in (R/'protein.pdbqt').read_text().splitlines() if v.startswith('ATOM')})==341
vina=os.environ.get('VINA','vina')
def job(par):
 f,seed,b,k=par
 stem=R/f"{f}_{b['id']}_{k}_{seed}"
 args=[vina,'--receptor',str(R/'protein.pdbqt'),'--ligand',str(R/(k+'.pdbqt')),'--scoring',f,'--seed',str(seed),'--cpu','2','--exhaustiveness','4','--num_modes','5','--out',str(stem)+'.pdbqt']
 for a,v in zip('xyz',b['center']):args+=['--center_'+a,str(v),'--size_'+a,'24']
 with open(str(stem)+'.log','w') as out:sp.run(args,stdout=out,stderr=sp.STDOUT,check=True)
 print('done',stem,flush=True)
with ThreadPoolExecutor(int(os.getenv('JOBS',16))) as pool:
 list(pool.map(job,itertools.product(['vina','vinardo'],S,boxes,mol)))
print('COMPLETE')
