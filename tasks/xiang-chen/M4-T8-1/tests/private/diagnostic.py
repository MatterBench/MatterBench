"""Compute the experimental checks from public files and released CSVs only."""
from pathlib import Path
import numpy as np
import csv,sys,json
def rows(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
def area(v,y):
 x=np.unique(np.r_[1.8,v[(v>1.8)&(v<2.6)],2.6]);a=np.interp(x,v,y)
 return np.diff(x)@(a[:-1]+a[1:])/2
def graphite(d,w):
 t=np.loadtxt(d/'rate_scan.csv',delimiter=',',skiprows=1,dtype=int)
 x,y,r,g,b=t.T
 bins=[(424,470),(483,526)]
 res={}
 for name,mask in [('E3',(r-g>=30)&(r-b>=30)),('C',(r<135)&(g<160)&(b<175))]:
  res[name]=[]
  for l,h in bins:
   med=[np.median(y[(x==j)&mask&(y>=180)]) for j in range(l,h+1) if np.any((x==j)&mask&(y>=180))]
   res[name].append(float((390-np.median(med))/.775))
 def curve(k):
  c={int(m['cycle']):float(m['capacity_mAh_g']) for p in [d/'early_cycling.csv',w/'cycling.csv'] for m in rows(p) if m['formulation']==k and int(m['cycle'])<=100}
  return np.interp(np.arange(5,101),sorted(c),[c[t] for t in sorted(c)])
 delta=np.cumsum(curve('C')-curve('E3'))
 start=4*(sum(res['E3'])-sum(res['C']))
 return res,dict(screen=res,lead_mAh_g=start,overtake=int(np.flatnonzero(delta>start)[0]+5),C_net_at_100_Ah_g=(delta[-1]-start)/1000)
if __name__=='__main__':
 d=Path(sys.argv[1])/'data';w=Path(sys.argv[2])
 print(json.dumps(graphite(d,w)[1],indent=2))
