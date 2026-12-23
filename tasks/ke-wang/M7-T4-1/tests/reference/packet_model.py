from pathlib import Path
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
def profiles():
 x=np.load(Path(__file__).resolve().parents[1]/'data'/'measured_sector_observations.npz')['intensity'][1:].astype(float)
 m=np.median(x[:,:,[0,1,2,3,-4,-3,-2,-1]],2)
 p=np.maximum(x[:,:,20:48]-m[:,:,None],0).reshape(13,3,14,2).sum(3)
 return (p/p.sum(2,keepdims=True)).transpose(1,0,2)
def make(p):
 # split history into three blocks of four edges, require a return within each
 T=13;B=14
 edges=[]
 for sep in (6,):
  for base in range(-sep-1,15):
   valid={k:list(range(max(0,base+sep*k-1),min(B,base+sep*k+2))) for k in (0,1)}
   states={(0,0,0,-1)}
   for t in range(T):
    new=set()
    for prev,num,block,last in sorted(states):
     for k in (0,1):
      if not valid[k]:continue
      c=min(2,num+int(t>0 and k!=prev))
      flag=block
      if t and t%4==0:flag+=int(c==2);c=0
      for j in valid[k]:
       new.add((k,c,flag,j))
       src=(sep,base,t,prev,num,block,last) if t else None
       dst=(sep,base,t+1,k,c,flag,j) if t<T-1 else None
       edges.append((src,dst,t*B+j,flag==3 and t==12,sep,base,k,j))
    states=new
 nodes={};rows=[];cols=[];vals=[]
 for i,(u,v,j,*_) in enumerate(edges):
  rows.append(j);cols.append(i);vals.append(1)
  for s,w in [(u,-1),(v,1)]:
   if s is None:continue
   rows.append(nodes.setdefault(s,T*B+len(nodes)));cols.append(i);vals.append(w)
 A=coo_matrix((vals,(rows,cols)),shape=(T*B+len(nodes),len(edges))).tocsc()
 cost=np.array([int(e[3]) for e in edges])
 activity=np.array([int(e[0] is not None and e[0][3]!=e[6]) for e in edges])
 return A,cost,activity,edges,np.r_[p.ravel(),np.zeros(len(nodes))]
from scipy.sparse import block_diag,hstack,vstack
def solve(p):
 A,cost,activity,edges,rhs=make(p)
 first=linprog(activity,A_eq=A,b_eq=rhs,method='highs-ipm')
 assert first.success
 idx=[i for i,e in enumerate(edges) if e[0] is not None]
 C=coo_matrix((np.ones(len(idx)),([(edges[i][2]//14-1)*196+14*edges[i][0][-1]+edges[i][7] for i in idx],idx)),shape=(12*196,len(edges)))
 eq=vstack([block_diag((A,A)),hstack([C,-C])]).tocsc()
 result=linprog(np.r_[cost,-cost],A_eq=eq,b_eq=np.r_[rhs,rhs,np.zeros(C.shape[0])],A_ub=np.r_[activity,np.zeros(len(edges))][None],b_ub=[first.fun+1.0],method='highs-ipm',options={'primal_feasibility_tolerance':1e-9})
 assert result.success
 return first,result,edges

from itertools import combinations
def split(x,E):
 x=x.copy()
 out={}
 for i,e in enumerate(E):
  if x[i]>1e-12:out.setdefault(e[0],[]).append(i)
 paths=[]
 while out[None]:
  state=None;row=[];arcs=[]
  for j in range(13):
   while out[state] and x[out[state][-1]]<1e-12:out[state].pop()
   if not out[state]:break
   i=out[state][-1];arcs.append(i)
   state=E[i][1];row.append(E[i][7])
  if not arcs:break
  if len(arcs)<13:
   assert x[arcs].min()<1e-8
   x[arcs[0]]=0;continue
  w=float(x[arcs].min());x[arcs]-=w
  paths.append([w,E[i][5],*row])
 return paths
def table(v,ids):
 a=np.array(v)
 return np.bincount(a[:,np.array(ids)+2].astype(int)@14**np.arange(len(ids)),weights=a[:,0],minlength=14**len(ids))
def tv(a,b,ids):
 return np.sum(np.abs(table(a,ids)-table(b,ids)))*.5
def report():
 output=[]
 for p in profiles():
  f,z,E=solve(p)
  a,b=[split(u,E) for u in np.split(z.x,2)]
  g,j=max((tv(a,b,j),j) for j in combinations(range(13),3))
  print(f.fun,-z.fun,len(a),len(b),g,j,flush=True)
  output.append(dict(minimum=split(f.x,E),low=a,high=b,tag=list(j)))
 return output

if __name__=='__main__':
 import json
 Path('packets.json').write_text(json.dumps(report()),encoding='utf8')
