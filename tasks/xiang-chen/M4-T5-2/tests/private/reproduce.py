"""Reference analyses. Inputs are public data and CSV receipts, including any post-lock release."""
import json,sys,csv,math,itertools,runpy
import numpy as np
from pathlib import Path
here=Path(__file__).resolve().parent
def rows(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
def script(n):return runpy.run_path(str(here/(n+'.py')))
def show(d):print(json.dumps(d,indent=2,allow_nan=False))
def prospective(d):
 from scipy.optimize import linprog
 from itertools import product
 m=np.array([list(map(float,list(v.values())[1:])) for v in rows(d/'anion_contacts.csv')])/100
 dme=np.array([2*float(r['DME_molecules_per_LiFSI_pair']) for r in rows(d/'series.csv')])
 cal={(int(v['coordinating_O_atoms']),v['donor_family'].startswith('FSI')):tuple(float(v[z]) for z in ('approx_shift_low_ppm','approx_shift_high_ppm')) for v in rows(d/'cluster_controls.csv')}
 states=[(k,n,f) for k in range(6) for n in (4,5,6) for f in range(k,min(2*k,n)+1)]
 k,n,f=np.array(states).T;basis=np.array([k==i for i in range(6)],float)
 free=[v for v in cal if v[0]>=4 and cal[v][0]!=cal[v][1]]
 profiles=[]
 for bits in product([0,1],repeat=len(free)):
  sel=dict(zip(free,bits))
  profiles.append(np.array([cal[n,2*f>n][sel.get((n,2*f>n),0)] for k,n,f in states]))
 ans={}
 for cap in (5,10,20):
  u=[];v=[]
  for i in range(3):
   u.extend([m[i,k]*f,m[i,k]*(n-f),m[i,k]*(n!=5)]);v.extend([4,dme[i],cap/100])
  def bound(z):
   res=linprog(z,u,v,basis,np.ones(6),method='highs',options={'threads':1})
   if not res.success:raise ValueError(res.message)
   return float(res.fun)
  ans[str(cap)]={key:[sg*min(bound(sg*(m[i,k]-m[0,k])*sh) for sh in profiles) for sg in [1,-1]] for i,key in [(1,'B'),(2,'C')]}
 return ans
def solve(d,wet):
 bounds=prospective(d)
 peaks={x:float(rows(wet/('measured_nmr_'+x.lower()+'.csv'))[0]['experimental_shift_minus_A_ppm']) for x in ['B','C']}
 short={x:[] for x in peaks}
 for cap,pair in bounds.items():
  for x,(lo,hi) in pair.items():short[x].append(max(0,lo-peaks[x]-.01,peaks[x]-hi-.01))
 # The same fixed marginals and budgets apply to the post-validation joint fit.
 a,det=script('population')['calculate'](d.parent,wet)
 evidence=script('raster')['nmr'](d,wet)[1]
 return dict(reject_gap_ppm=short,minimum_pct=a,raster=evidence),bounds,det
if __name__=='__main__':show(solve(Path(sys.argv[1]),Path(sys.argv[2]))[:2])
