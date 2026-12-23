"""Inverse parametric program. Project zero onto all fits achieving a given
score. Multipliers and fit coordinates are affine in that score on each face."""
from math import log,sqrt,exp,fsum
from itertools import combinations

def dot(x,y):return fsum(u*v for u,v in zip(x,y))

def invert(a):
    n=len(a)
    v=[r+[float(i==j) for j in range(n)] for i,r in enumerate(a)]
    for j in range(n):
        k=max(range(j,n),key=lambda i:abs(v[i][j]))
        if abs(v[k][j])<1e-12:raise ValueError
        v[j],v[k]=v[k],v[j]
        v[j]=[x/v[j][j] for x in v[j]]
        for i in range(n):
            if i!=j:v[i]=[x-y*v[i][j] for x,y in zip(v[i],v[j])]
    return [r[n:] for r in v]


def centers(record):
    return [float(record[k]) for k in ('u4','u15','u4w','u15w')]


def profile(q,z):
    a,b,c,k=z
    dry=log(q[1]/q[0])+.12*a+.05*c
    wet=log(q[3]/q[2])+.08*b+.07*c
    bend=.20*a+.06*k
    hump=-.30*b+.08*k
    return [dry+bend,dry-bend,wet+hump,wet-hump]


def node(q,z,local):
    a,b,c,k=z
    s=profile(q,z)
    slopes=[s[2]-s[0],s[3]-s[1]]
    x=q[0]*exp(.04*a)
    y=q[2]*exp(.06*b)
    return dict(z=z,radius=sqrt(dot(z,z)),slopes=slopes,
                value=min(slopes) if local else sum(slopes)/2,
                uptakes=[x,x*exp(sum(s[:2])/2),y,y*exp(sum(s[2:])/2)])


def vector_at(law,r):
    p=law['offset']
    return [x+u*sqrt(max(0.,r*r-dot(p,p))) for x,u in zip(p,law['direction'])]


def derive(row):
    q=centers(row)
    base=profile(q,[0.]*4)
    cap=log(15/4)
    if not 0<base[2]<base[0]<cap:return None
    cols=[profile(q,[int(k==j) for j in range(4)]) for k in range(4)]
    A=[[v-a for v in col] for col,a in zip(zip(*cols),base)]
    g=[[u-v for u,v in zip(a,b)] for a,b in zip(A[2:],A[:2])]
    labels=('dry4','dry15','wet4','wet15')
    constraints=[]
    for l,a,t in zip(labels,A,base):
        constraints.extend([(a,-t,0.,l+'_lo'),([-v for v in a],t-cap,0.,l+'_hi')])
    def pieces(local):
        # Set inverse demand H = improvement over the unperturbed value.
        goals=g if local else [[(a+b)/2 for a,b in zip(*g)]]
        cons=constraints+[(a,0.,1.,n) for a,n in zip(goals,['low','high'])]
        for r in (1,2,3,4):
            for active in combinations(cons,r):
                if not active[-1][2]:continue
                G,b,e,names=zip(*active)
                try:inv=invert([[dot(x,y) for x in G] for y in G])
                except ValueError:continue
                u=[dot(a,b) for a in inv]
                v=[dot(a,e) for a in inv]
                p=[dot(a,u) for a in zip(*G)]
                h=[dot(a,v) for a in zip(*G)]
                lo,hi=0.,2*cap
                # Active multipliers and inactive feasible slacks.
                tests=list(zip(u,v))+[(dot(a,p)-c,dot(a,h)-d) for a,c,d,_ in cons]
                for x,y in tests:
                    if abs(y)<1e-9:
                        if x<-1e-9:hi=-1.
                    elif y<0:hi=min(hi,-x/y)
                    else:lo=max(lo,-x/y)
                if lo>=hi-1e-10:continue
                H=sqrt(dot(h,h))
                direction=[t/H for t in h]
                m=dot(p,direction)
                offset=[a-m*t for a,t in zip(p,direction)]
                l,j=[sqrt(dot(offset,offset)+(m+H*t)**2) for t in (lo,hi)]
                if l>=6:continue
                assert m+H*lo>=-1e-8
                mode='average' if not local else 'both' if sum(e)==2 else names[-1]
                yield l,min(j,6.),dict(active=[n for n in names if '_' in n],limiting=mode,
                                offset=offset,direction=direction)
    def build(local):
        branches=sorted(pieces(local),key=lambda t:t[0])
        assert abs(branches[0][0])<1e-9 and branches[-1][1]==6.
        assert all(abs(x[1]-y[0])<1e-9 for x,y in zip(branches,branches[1:]))
        nodes=[node(q,vector_at(w,r),local) for r,_,w in branches]
        nodes.append(node(q,vector_at(branches[-1][2],6.),local))
        def crossing(t):
            for x,y in zip(nodes,nodes[1:]):
                if x['value']-1e-10<=t<=y['value']+1e-10:
                    a=(t-x['value'])/(y['value']-x['value'])
                    return node(q,[v+a*(w-v) for v,w in zip(x['z'],y['z'])],local)
        return dict(nodes=nodes,pieces=[p for l,h,p in branches],thresholds=[crossing(t) for t in [0.,.1,.15]])
    return dict(endpoint=build(False),uniform=build(True))
