"""Compute the experimental checks from public files and released CSVs only."""
from pathlib import Path
import numpy as np
import csv,sys,json
def rows(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
def area(v,y):
 x=np.unique(np.r_[1.8,v[(v>1.8)&(v<2.6)],2.6]);a=np.interp(x,v,y)
 return np.diff(x)@(a[:-1]+a[1:])/2
def electrolyte(d,w):
 cv=rows(d/'cv_trace.csv');u={};ex={}
 pilot={r['electrolyte_id']:float(r['discharge_capacity_mAh_gS']) for r in rows(d/'pilot_cycling.csv') if r['cycle']=='1'}
 for k in sorted(pilot):
  v,l,h=np.array(sorted((float(r['voltage_V']),float(r['lower_trace_relative_px']),float(r['upper_trace_relative_px'])) for r in cv if r['electrolyte_id']==k)).T
  u[k]=float(area(v,h-l))
 screen={k:100*x/u['E00'] for k,x in u.items()}
 current=rows(w/'shuttle_current.csv')
 for row in rows(w/'solubility.csv'):
  k=row['electrolyte_id']
  if k not in ['E10','E20']:continue
  v,j=np.array(sorted((float(r['hold_voltage_V']),float(r['shuttle_current_mA_cm2'])) for r in current if r['electrolyte_id']==k)).T
  assert len(j)==7
  avg=float(np.diff(v)@(j[:-1]+j[1:])/2/(v[-1]-v[0]))
  pool=float(row['Li2S8_solubility_M_as_S'])*.0061*32.06
  ex[k]=[avg,100*pool,pilot[k]/1672/pool]
 return screen,dict(screen=screen,assays=ex,utilization_residual_pp={k:100*pilot[k]/pilot['E00']-v for k,v in screen.items()})
if __name__=='__main__':
 d=Path(sys.argv[1])/'data';w=Path(sys.argv[2])
 print(json.dumps(electrolyte(d,w)[1],indent=2))
