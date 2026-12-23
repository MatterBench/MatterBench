"""Parametric optimal log-enrichment slopes on a continuous pressure interval."""
from itertools import combinations
from math import sqrt,exp,log,fsum

def dot(x,y):return fsum(a*b for a,b in zip(x,y))

def solve_linear(rows,b):
    a=[list(x)+[y] for x,y in zip(rows,b)]
    for i in range(len(a)):
        j=max(range(i,len(a)),key=lambda j:abs(a[j][i]))
        if abs(a[j][i])<1e-12:raise ArithmeticError
        a[i],a[j]=a[j],a[i]
        a[i]=[v/a[i][i] for v in a[i]]
        for j in range(len(a)):
            if j!=i:a[j]=[x-y*a[j][i] for x,y in zip(a[j],a[i])]
    return [r[-1] for r in a]


def solve(row):
    q=[float(row[k]) for k in ['u4','u15','u4w','u15w']]
    dry,wet,L=log(q[1]/q[0]),log(q[3]/q[2]),log(15/4)
    if not 0<wet<dry<L:return None
    slopes=[(.32,0.,.05,.06),(-.08,0.,.05,-.06),(0.,-.22,.07,.08),(0.,.38,.07,-.08)]
    rhs=[dry,dry,wet,wet]
    names=['dry4','dry15','wet4','wet15']
    domain=[]
    for a,b,n in zip(slopes,rhs,names):
        domain.extend([(a,L-b,n+'_hi'),(tuple(-x for x in a),b,n+'_lo')])
    rel=[tuple(y-x for x,y in zip(a,b)) for a,b in zip(slopes,slopes[2:])]
    mean=[(u+v)/2 for u,v in zip(*rel)]
    def faces(local):
        for i in range(2 if local else 1):
            rows=domain[:]
            g=rel[i] if local else mean
            if local:
                rows.append(([a-b for a,b in zip(g,rel[1-i])],0.,'equal'))
            for n in range(4):
                for ids in combinations(range(len(rows)),n):
                    A=[rows[j][0] for j in ids]
                    K=[[dot(u,v) for u in A] for v in A]
                    try:
                        c=solve_linear(K,[rows[j][1] for j in ids])
                        m=solve_linear(K,[dot(a,g) for a in A])
                    except ArithmeticError:continue
                    p=[dot(c,v) for v in zip(*A)] if A else [0.]*4
                    t=[b-dot(m,v) for b,v in zip(g,zip(*A))] if A else list(g)
                    if dot(t,t)<1e-20 or dot(p,p)>=36:continue
                    half=[(b-dot(a,p),-dot(a,t)) for a,b,_ in rows]
                    # x=p+u*t. Lagrange weights of active faces are u*m-c.
                    half.extend((-v,w) for v,w in zip(c,m))
                    if len(domain) in ids:
                        j=ids.index(len(domain))
                        half.append((c[j],1-m[j]))
                    lo,hi=0.,sqrt((36-dot(p,p))/dot(t,t))
                    for b,a in half:
                        if abs(a)<1e-12:
                            if b<-1e-10:hi=-1.
                        elif a>0:lo=max(lo,-b/a)
                        else:hi=min(hi,-b/a)
                    if hi<=lo+1e-9:continue
                    r,s=[sqrt(dot(p,p)+y*y*dot(t,t)) for y in [lo,hi]]
                    both=len(domain) in ids
                    if i and both:continue
                    yield r,s,dict(offset=p,direction=[x/sqrt(dot(t,t)) for x in t],
                                   active=[rows[j][2] for j in ids if j<8],
                                   limiting=('both' if both else ['low','high'][i]) if local else 'average')
    def path(local):
        intervals=sorted(faces(local),key=lambda x:x[0])
        assert intervals and abs(intervals[-1][1]-6)<1e-8
        def point(R,z):
            a,b,c,k=z
            y=[v*exp(s) for v,s in zip(q,[.04*a,.16*a+.05*c,.06*b,.14*b+.07*c])]
            slopes=[wet-dry+dot(g,z) for g in rel]
            return dict(radius=R,z=z,uptakes=y,slopes=slopes,
                        value=min(slopes) if local else sum(slopes)/2)
        def value(R,law):
            p,t=law['offset'],law['direction']
            return point(R,[a+sqrt(max(0.,R*R-dot(p,p)))*v for a,v in zip(p,t)])
        nodes=[value(r,b) for r,s,b in intervals]+[value(6.,intervals[-1][2])]
        for a,b in zip(intervals,intervals[1:]):assert abs(a[1]-b[0])<1e-8
        targets=[]
        for y in [0.,.1,.15]:
            if nodes[-1]['value']<y:
                targets.append(None)
                continue
            for l,h,law in intervals:
                if value(h,law)['value']<y-1e-12:continue
                for _ in range(60):
                    mid=(l+h)/2
                    if value(mid,law)['value']<y:l=mid
                    else:h=mid
                targets.append(value(h,law))
                break
        return dict(nodes=nodes,pieces=[a[2] for a in intervals],thresholds=targets)
    return dict(endpoint=path(False),uniform=path(True))
