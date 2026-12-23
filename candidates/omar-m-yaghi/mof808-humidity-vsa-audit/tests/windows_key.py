"""Pixel-based duration and registration audit with independent extremum certificates."""
import itertools
from bisect import bisect_right
from math import fsum
from functools import lru_cache
import clock_key
from cal_key import dot,solve_system


@lru_cache(None)
def poly():
    # Intersect the box with first and second difference halfspaces.
    # Every edge sits on at least four common facets. A redundant cut
    # may keep additional feasible points, which do not change supports.
    eq=[]
    for n,cap in [(1,1.),(2,.65),(3,.55)]:
        for i in range(6-n):
            for sign in [-1,1]:
                row=[0.]*5
                row[i:i+n]=[sign*x for x in {1:[1],2:[1,-1],3:[1,-2,1]}[n]]
                eq.append((row,cap))
    pts=set(itertools.product((-1.,1.),repeat=5))
    for j,(a,b) in enumerate(eq[10:],10):
        pos=[]
        neg=[]
        keep=set()
        for x in pts:
            slack=b-dot(x,a)
            if slack>=-1e-11:keep.add(x)
            if abs(slack)<1e-11:continue
            active=sum(1<<i for i,(n,v) in enumerate(eq[:j]) if abs(dot(x,n)-v)<1e-10)
            (pos if slack>0 else neg).append((x,slack,active))
        for (x,r,m),(y,s,k) in itertools.product(pos,neg):
            if (m&k).bit_count()>=4:
                keep.add(tuple(round((u*s-v*r)/(s-r),13) for u,v in zip(x,y)))
        pts=keep
    return eq,sorted(pts)


def read(folder,rows,tau):
    stats={}
    events,unit,k,cold,warm=clock_key.read_clock(folder,rows,tau,stats)
    cells=[]
    M=[[0.]*5 for i in range(5)]
    for _,v,knots,parts in events:
        pos=min(3,int(v*4))
        b=v*4-pos
        weights=[0.]*5
        weights[pos:pos+2]=[1-b,b]
        h=min(seg[3] for seg in parts)
        for i,j in itertools.product([pos,pos+1],repeat=2):
            M[i][j]+=weights[i]*weights[j]*h
        cells.append((pos,b,knots,parts))
    pivots=[]
    for i in range(5):
        u=M[i][i]-(M[i][i-1]**2/pivots[-1] if i else 0.)
        assert u>1e-10
        pivots.append(u)
    stats.update(pivots=pivots,unit=unit,cold_scale=k*273.15/cold,warm_scale=k*273.15/warm)
    return cells,stats


def eval_at(cells,x,diff=True):
    H=[[0.]*5 for _ in x]
    g=[0.]*5
    amount=[]
    for j,b,knots,parts in cells:
        a=1-b
        w=a*x[j]+b*x[j+1]
        t,y,d,k=parts[bisect_right(knots,w)]
        u=w-t
        amount.append(y+u*(d+.5*u*k))
        if diff:
            for i,c in ((j,a),(j+1,b)):
                g[i]+=(d+u*k)*c
                H[i][j]+=k*a*c
                H[i][j+1]+=k*b*c
    return fsum(amount),g,H,amount


def solve(cells):
    eq,V=poly()
    x=[0.]*5
    active=[]
    for _ in range(80):
        q,g,H,_=eval_at(cells,x)
        h=[[v*1e6 for v in row] for row in H]
        rhs=[dot(x,r)-v*1e6 for r,v in zip(h,g)]
        lhs=[r+[eq[k][0][i] for k in active] for i,r in enumerate(h)]
        for k in active:
            lhs.append(eq[k][0]+[0.]*len(active))
            rhs.append(eq[k][1])
        v=solve_system(lhs,rhs)
        if min(v[5:],default=0)<-1e-11:
            active.pop(v[5:].index(min(v[5:])))
            continue
        p=v[:5]
        err,j=max((dot(p,a)-b,i) for i,(a,b) in enumerate(eq))
        if err>1e-11:
            active.append(j)
            continue
        x=p
        q,g,_,_=eval_at(cells,x)
        gap=dot(g,x)-min(dot(g,u) for u in V)
        if gap<1e-15:break
    assert gap<1e-13
    y=max(V,key=lambda t:eval_at(cells,t,False)[0])
    return x,y,gap


def levels(cells,stats,x,side,mass,regen):
    q,g,_,vals=eval_at(cells,x)
    n=len(stats['control'])
    m=len(vals)-n
    blank=[-v*mass*n for v in vals[:n]]
    bg=fsum(blank)/n
    net=[v*m-bg/mass for v in vals[n:]]
    avgs=[q,q*stats['warm_scale' if side=='min' else 'cold_scale']]
    total=fsum(stats['sample'])+m*regen
    return dict(offsets_s=[v*stats['unit'] for v in x],control_mmol_bed=blank,net_mmolg=net,
                means=avgs,outer=[v+(-3e-13 if side=='min' else 3e-13) for v in avgs],
                rates=[v*60*m/total for v in avgs])


def derive(folder,obs,record,details=None):
    mass=float(obs['column']['mass_g'])
    b=float(record['t_regen'])
    result=[]
    for tau in (-1/30,0.,1/30):
        cells,s=read(folder,obs,tau)
        x,y,gap=solve(cells)
        result.append(dict(sample_minutes=s['sample'],control_minutes=s['control'],
            elapsed_min=fsum(s['sample'])+len(s['sample'])*b,
            min=levels(cells,s,x,'min',mass,b),max=levels(cells,s,y,'max',mass,b)))
        if details is not None:
            details.append(dict(tau=tau,pivots=s['pivots'],slope_lower=s['slope'],support_gap=gap,
                                candidates=len(poly()[1]),min_controls=x,max_controls=y))
    mu=fsum(result[1]['sample_minutes'])/len(result[1]['sample_minutes'])
    assert s['slope']*(mu*29/30+b)>result[-1]['max']['means'][0]*mu
    assert s['slope']*.985*min(1.,s['warm_scale'])>float(record['rate'])*1.05*mu/60
    return dict(slices=result)
