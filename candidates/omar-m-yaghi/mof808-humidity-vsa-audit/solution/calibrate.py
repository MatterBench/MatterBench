"""Joint calibration. Exact linear elimination for the floor, then convex projections."""
from math import fsum
from decimal import Decimal
from itertools import product

KEYS=('rate','si_capacity','t_ads','t_regen')
BANDS={'standard':[.006715,.006725,.007,.008],
       'ambient':[.000445,.000450,.000475,.001]}


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def floor(rows):
    # Each row is a.x <= b. Eliminate every column but the band,
    # choosing the next variable by the number of opposite-sign pairs.
    while len(rows[0][0])>1:
        def weight(j):
            return sum(a[j]>1e-11 for a,b in rows)*sum(a[j]<-1e-11 for a,b in rows)
        k=min(range(len(rows[0][0])-1),key=weight)
        down,up,flat=[],[],[]
        for a,b in rows:
            u=a[k]
            v=a[:k]+a[k+1:]
            if abs(u)<1e-11:flat.append((v,b))
            else:(down if u<0 else up).append(([x/abs(u) for x in v],b/abs(u)))
        for (a,b),(c,d) in product(up,down):
            flat.append(([x+y for x,y in zip(a,c)],b+d))
        rows=[]
        for a,b in flat:
            m=max(map(abs,a))
            if m<1e-10:
                if b< -1e-8:return None
            else:rows.append(([x/m for x in a],b/m))
    return max([0.]+[b/a[0] for a,b in rows if a[0]<0])/1000


def projection(eq,planes):
    # Add one half-space at a time. If it excludes the earlier minimum,
    # the new minimum lies on its boundary. Recurse in that affine space.
    def search(x,basis,rows):
        anchor=x
        for j,(a,b) in enumerate(rows):
            violation=dot(x,a)-b
            if violation<3e-11:continue
            v=a[:]
            for w in basis:
                d=dot(w,v)
                v=[r-d*s for r,s in zip(v,w)]
            norm=dot(v,v)**.5
            if norm<1e-10:return None
            w=[r/norm for r in v]
            pt=[r-s*(dot(anchor,a)-b)/norm for r,s in zip(anchor,w)]
            x=search(pt,basis+[w],rows[:j])
            if x is None:return None
        return x
    a,b=eq
    k=dot(a,a)**.5
    return search([b*v/k**2 for v in a],[[v/k for v in a]],planes)


def solve(row,clocks,mean,vectors,mass):
    result={}
    r,q,a,b=c=[float(row[k]) for k in KEYS]
    hr,hq,ha,hb=h=[float(Decimal('0.5').scaleb(Decimal(row[k]).as_tuple().exponent)) for k in KEYS]
    eq=([hr*(a+b),-60*hq,r*ha,r*hb,0.,0.],60*q-r*(a+b))
    bounds=[]
    for i in range(6):
        for sign in (1,-1):
            v=[0.]*6
            v[i]=sign
            if i in (2,3):v[0]=-hr/r
            bounds.append((v,1.))
    for mode,bands in BANDS.items():
        checks=[]
        for side,sgn in [('max',1),('min',-1)]:
            limit=clocks['flex'][mode][side]['net_mmolg']
            for target,dr,dq,db in [(q,0.,hq,0.),(r*(mean+b)/60,hr*(mean+b)/60,0.,r*hb/60)]:
                checks.append(([1000*sgn*t for t in [-dr,-dq,0.,-db,limit*.015,-.0045/(2*mass)]],
                               1000*sgn*(target-limit)))
        lhs,rhs=eq
        rows=[(v+[0.],d) for v,d in bounds+[eq,([-z for z in lhs],-rhs)]]
        threshold=floor(rows+[(v+[-1.],d) for v,d in checks])
        trials=[]
        for band in bands:
            x=projection(eq,bounds+[(v,d+1000*band) for v,d in checks])
            assert (x is None)==(threshold is None or threshold>band+1e-12)
            if x is None:
                trials.append(None)
                continue
            R=r+hr*x[0]
            Q=q+hq*x[1]
            A=a+r*ha*x[2]/R
            B=b+r*hb*x[3]/R
            phi=.015*x[4]
            beta=.0045*x[5]
            arrays={}
            means=[]
            for side in ('min','max'):
                control,sample=vectors[mode,side]
                blank=[v*(1+phi)+beta*i/(len(control)-1) for i,v in enumerate(control)]
                net=[(v*(1+phi)-fsum(blank)/len(blank))/mass for v in sample]
                arrays[side]=dict(control_mmol_bed=blank,net_mmolg=net)
                means.append(fsum(net)/len(net))
            worst=lambda y:max(abs(y-t) for t in means)
            trials.append(dict(witness=dict(zip(KEYS,(R,Q,A,B))),flow_error=phi,drift_mmol_bed=beta,
                capacity_gap_mmolg=worst(Q),rate_gap_mmolg=worst(R*(mean+B)/60),min_cost=dot(x,x),
                at_min=arrays['min'],at_max=arrays['max']))
        result[mode]=dict(floor_mmolg=threshold,trials=trials)
    return result
