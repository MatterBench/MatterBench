from Bio.PDB import PDBParser,ShrakeRupley,DSSP
from Bio.SeqUtils import seq1
from scipy.spatial.distance import cdist
from Bio.PDB.vectors import calc_dihedral
from pathlib import Path
import numpy as np,math,json
st=PDBParser(QUIET=True).get_structure('G','parent_model.pdb')[0]['A']
for r in st:
 for a in list(r):
    if a.element=='H':r.detach_child(a.id)
sr=ShrakeRupley(n_points=500);sr.compute(st,level='R')
def xyz(atoms):return np.array([a.coord for a in atoms])
def side(r):return [a for a in r if a.name not in ['N','CA','C','O','OXT']] or [r['CA']]
chrom=xyz([a for k in [65,66,67]for a in st[k]])
d={}
for r in st:
 i=r.id[1];s=side(r)
 phi=None
 if i!=1:phi=math.degrees(calc_dihedral(st[i-1]['C'].get_vector(),r['N'].get_vector(),r['CA'].get_vector(),r['C'].get_vector()))
 contacts=[];polar=[]
 for o in st:
    j=o.id[1]
    if abs(i-j)<2:continue
    dist=cdist(xyz(s),xyz(o))
    nearest=dist.min()
    if nearest<=5:contacts.append([seq1(o.resname)+str(j),round(float(nearest),2)])
    for a,b in zip(*np.where(dist<3.5)):
        if s[a].element in ('N','O') and list(o)[b].element in ('N','O'):polar.append([s[a].name,seq1(o.resname)+str(j),list(o)[b].name,round(float(dist[a,b]),2)])
 d[seq1(r.resname)+str(i)]={'sasa':round(float(r.sasa),2),'side_sasa':round(float(sum(a.sasa for a in s)),2),'to_65_67':round(float(cdist(xyz(s),chrom).min()),2),'phi':round(phi,1) if phi else None,'contacts':sorted(contacts,key=lambda x:x[1]),'polar':polar,'plddt':r['CA'].bfactor}
Path('sites.json').write_text(json.dumps(d,indent=1))
