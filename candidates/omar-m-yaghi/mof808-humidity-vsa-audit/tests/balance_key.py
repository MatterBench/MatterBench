"""Independent joint key. Homogenized polytope vertices and a tangent
lower bound on the optimum, with high precision decimal arithmetic."""
from itertools import combinations
from decimal import Decimal as D,localcontext
from expected import parsed,NAMES

BUDGETS=tuple(map(D,('.010','.0084','.008','.002','.0015')))


def vertices(rows,n):
    # Solve active plane systems by pivoting. The dimensions are 3 or 4.
    pts=set()
    for subset in combinations(rows,n):
        matrix=[list(a)+[b] for a,b in subset]
        for j in range(n):
            i=max(range(j,n),key=lambda i:abs(matrix[i][j]))
            if abs(matrix[i][j])<D('1e-32'):
                break
            matrix[i],matrix[j]=matrix[j],matrix[i]
            r=matrix[j]
            z=r[j]
            for k in range(j,n+1):
                r[k]/=z
            for i in range(n):
                if i!=j:
                    s=matrix[i]
                    a=s[j]
                    for k in range(j,n+1):
                        s[k]-=a*r[k]
        else:
            point=tuple(line[-1] for line in matrix)
            if all(sum(x*y for x,y in zip(a,point))<=b+D('1e-28') for a,b in rows):
                pts.add(point)
    return pts


def profile(record,L,H,measured,d):
    center,width=parsed(record)
    r,q,a,b=center
    hr,hq,ha,hb=width
    # Coordinates (s, A, B, w) = (60 / rate, ad, regen, s * gap).
    rows=[((1,0,0,0),60/(r-hr)),((-1,0,0,0),-60/(r+hr)),
          ((0,1,0,0),a+ha),((0,-1,0,0),ha-a),
          ((0,0,1,0),b+hb),((0,0,-1,0),hb-b),
          ((-q-hq,1,1,0),-d),((q-hq,-1,-1,0),d),
          ((H,-1,-1,-1),d),((-L,1,1,-1),-d),
          ((H,0,-1,-1),d+measured),((-L,0,1,-1),-d-measured),
          ((0,0,0,-1),0)]
    rows=[(tuple(map(D,coeff)),D(k)) for coeff,k in rows]
    hull=vertices(rows,4)
    if not hull:
        return dict(floor_mmolg=None,trials=[None]*len(BUDGETS))
    floor=min(w/s for s,A,B,w in hull)
    trials=[]
    cache={}
    for band in BUDGETS:
        points=vertices([((x+w*band,y,z),c) for (x,y,z,w),c in rows],3)
        assert bool(points)==(floor<=band+D('1e-25'))
        if not points:
            trials.append(None)
            continue
        def terms(s):
            # Fix s and use T=A+B. The optimal A is a clipped affine
            # fraction of T. Enumerate its free and four clamped pieces.
            low=max(b-hb,s*(H-band)-d-measured)
            high=min(b+hb,s*(L+band)-d-measured)
            p=max(a-ha+low,s*max(q-hq,H-band)-d)
            t=min(a+ha+high,s*min(q+hq,L+band)-d)
            assert p<=t+D('1e-24')
            target=s*q-d
            K=(s*hq)**2
            candidates=[p,t,(K*(a+b)+(ha**2+hb**2)*target)/(K+ha**2+hb**2)]
            for fixed,m,w in [(a-ha,b,hb),(a+ha,b,hb),(low,a,ha),(high,a,ha)]:
                candidates.append((K*(fixed+m)+w*w*target)/(K+w*w))
            def score(total):
                total=max(p,min(t,total))
                A0=a+(total-a-b)*ha**2/(ha**2+hb**2)
                A=max(a-ha,total-high,min(a+ha,total-low,A0))
                ans=(60/s,(total+d)/s,A,total-A)
                return sum(((v-x)/w)**2 for v,x,w in zip(ans,center,width)),ans
            return min(map(score,candidates))
        slo,shi=min(points)[0],max(points)[0]
        lo,hi=slo,shi
        for _ in range(104):
            m1=(lo*2+hi)/3
            m2=(hi*2+lo)/3
            if terms(m1)[0]<=terms(m2)[0]:hi=m2
            else:lo=m1
        objective,pt=min(map(terms,[lo,hi,slo,shi]))
        R,Q,A,B=pt
        s=60/R
        # Convexity on the entire feasible polytope follows from the
        # Schur complement in (s,A+B) plus the two positive time terms.
        g=2*(Q-q)/(s*hq*hq)
        grad=(-2*(R-r)*R/(s*hr*hr)-g*Q,2*(A-a)/(ha*ha)+g,2*(B-b)/(hb*hb)+g)
        slack=min(sum(slope*(v-p) for slope,v,p in zip(grad,corner,(s,A,B))) for corner in points)
        assert -D('1e-10')<=slack<=D('1e-15'),slack
        def gap(x):return float(max(abs(x-H),abs(x-L)))
        trials.append(dict(min_cost=float(objective),witness=dict(zip(NAMES,map(float,pt))),
                           capacity_gap_mmolg=gap(Q),rate_gap_mmolg=gap((measured+B+d)/s)))
    return dict(floor_mmolg=float(floor),trials=trials)


def derive(record,drift,mean_time):
    with localcontext() as ctx:
        ctx.prec=48
        return {mode+suffix:profile(record,D(str(item['min']['net_mmolg'])),D(str(item['max']['net_mmolg'])),
                                    D(str(mean_time)),D(delay))
                for mode,item in drift.items() for suffix,delay in [('',0),('_delay','.2')]}
