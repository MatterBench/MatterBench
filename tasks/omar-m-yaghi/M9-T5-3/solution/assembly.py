"""Adjacent transfer, common sign ambiguity, and exact extrema over complete thermal histories."""
from itertools import combinations,product
import numpy as np
from thermal import L,N,occupied,inventory,variants,kinetics,assay,transport

OPERATIONS=[[60.,6.],[25.8,19.]]
EPS=.002
ZERO=.003
LIMIT=.003


def thermal_edges(base,spec,v,operations=OPERATIONS,aging=True,local=False):
    pre,post=spec["production"]
    a,d=occupied(base,spec,pre,v)
    b,_=occupied(base,spec,post,v)
    if aging:
        a=a*(d+(1-d)*a)
    h,k=kinetics(base,spec,125)
    edges=np.zeros((4,L,32,32))
    for j,(q,t) in enumerate(operations):
        f=1/(1+(h/q)**10)
        vent=-np.expm1(-t*k)
        pair=(a+(1-a)*b)*(1-f)+f
        edges[j]=np.mean(pair*vent,axis=-1)[:,:,None]
        if not local:
            # Replace both single-site refills by cross-fed refills.
            for i in range(j,L-1,2):
                z=(b[i+1,None,:]-b[i,:,None])*(a[i+1,None,:]-a[i,:,None])
                edges[j,i]+=np.mean(z*((1-f)*vent),axis=-1)
        edges[j+2]=np.mean(f*vent)
    return edges.transpose(1,0,2,3)


def network(base,spec,layout):
    v=variants(layout)
    y=thermal_edges(base,spec,v)
    traces=np.array([inventory(base,spec,pair,v).mean(-1) for pair in spec["followup"]])
    return y,traces


def optimum(g):
    cases=[]
    for start in [0,16]:
        val=np.zeros(16)
        policy=[]
        for e in g[::-1,start:start+16,start:start+16]:
            m=e+val
            val=m.max(1)
            policy.append(m.argmax(1))
        choice=[int(val.argmax())]
        for rule in policy[:0:-1]:
            choice.append(int(rule[choice[-1]]))
        cases.append((float(val.max()/L),[u+start for u in choice]))
    return max(cases)


def releases(edges,settings):
    return np.array([edges[np.arange(L),:,v,v[1:]+[0]].mean(0) for v in settings])

def solve_pair(g,allowed):
    # The two configurations may use different common flip parity.
    value=(-1.,)
    for i,j in product([0,16],repeat=2):
        block=allowed[:,i:i+16,j:j+16]
        if not block.any((1,2)).all():
            continue
        pred=[]
        a=b=np.array([0])
        f=np.zeros(1)
        for matrix,legal in zip(g[::-1],block[::-1]):
            x,y=np.where(legal)
            x+=i
            y+=j
            t=matrix[x[:,None],a]-matrix[y[:,None],b]+f
            f=t.max(1)
            pred.append((x,y,t.argmax(1)))
            a,b=x,y
        cur=int(f.argmax())
        left,right=[],[]
        for a,b,when in pred[::-1]:
            left.append(int(a[cur]))
            right.append(int(b[cur]))
            cur=when[cur]
        value=max(value,(float(f.max()/L),left,right))
    return value


def compatible(traces,probes,eps=EPS,zero=ZERO):
    t=traces[list(probes)]
    d=t[:,:,:,None]-t[:,:,None,:]
    hi,lo=d.max(0),d.min(0)
    return (hi<=2*(zero+eps))&(lo>=-2*(zero+eps))&(hi-lo<=4*eps)


def certificate(g,traces,selected,eps=EPS,zero=ZERO):
    return max(solve_pair(g,compatible(traces,sub,eps,zero)) for sub in combinations(selected,4))


def optimize(g,traces,eps=EPS,zero=ZERO):
    keys=list(combinations(range(len(traces)),4))
    scores={k:solve_pair(g,compatible(traces,k,eps,zero))[0] for k in keys}
    ranking=[(max(scores[c] for c in combinations(p,4)),p) for p in combinations(range(len(traces)),6)]
    return sorted(ranking)


def encode(x):
    return [["".join("+" if u>0 else "-" for u in row) for row in lane.reshape(4,N)] for lane in x]


def report(base,spec,layout,rank=0,selected=None):
    y,traces=network(base,spec,layout)
    g=y[:,0]-y[:,1]
    extrema=[optimum(g)[1],optimum(-g)[1]]
    out=releases(y,extrema)
    info={}
    if selected is None:
        choices=optimize(g,traces)
        selected=choices[rank][1]
        info.update(evaluated=len(choices),passing=sum(a<=LIMIT for a,b in choices),
                    first=choices[:6],median=choices[len(choices)//2][0])
    width,left,right=certificate(g,traces,selected)
    future=assay(transport(base,spec,spec["forecast"]),layout)
    ans=dict(lanes=encode(layout),extremes=extrema,release=out.tolist(),checks=list(selected),
             width=width,witness=[left,right],forecast=future.round(6).tolist())
    return ans,info
