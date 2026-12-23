"""Parametric calibration in six jointly normalized physical coordinates."""
from decimal import Decimal
from itertools import combinations
from math import fsum
from windows import linear
from calibrate import KEYS,dot,projection,floor as eliminate

DOMAIN={'short':(0,1),'long':(1,2),'both':(0,2)}
LAST=14.  # millimoles per kilogram


def make(row,windows,mass,mode,pair):
    r,q,a,b=c=[float(row[k]) for k in KEYS]
    hr,hq,ha,hb=h=[float(Decimal('.5').scaleb(Decimal(row[k]).as_tuple().exponent)) for k in KEYS]
    eq=([hr*(a+b),-60*hq,r*ha,r*hb,0.,0.],60*q-r*(a+b))
    rows=[]
    for j,name in enumerate(('rate','si_capacity','t_ads','t_regen','flow','drift')):
        for s,side in [(-1,'lo'),(1,'hi')]:
            w=[0.]*6
            w[j]=s
            if j in (2,3):w[0]=-hr/r
            rows.append((w,1.,0.,name+'_'+side))
    ends=[]
    for i,s,side,code in [(pair[0],-1,'min','lo'),(pair[1],1,'max','hi')]:
        v=windows[i]
        Z=v[side]['means'][mode]
        m=fsum(v['sample_minutes'])/len(v['sample_minutes'])
        ends.append((Z,m))
        for tag,goal,dr,dq,db in [('capacity',q,0.,hq,0.),('marker',r*(m+b)/60,hr*(m+b)/60,0.,r*hb/60)]:
            w=[1000*s*t for t in (-dr,-dq,0.,-db,.015*Z,-.0045/(2*mass))]
            rows.append((w,1000*s*(goal-Z),1.,tag+'_'+code))
    def event(z,e):
        R=r+hr*z[0]
        Q=q+hq*z[1]
        B=b+r*hb*z[3]/R
        A=a+r*ha*z[2]/R
        phi=.015*z[4]
        beta=.0045*z[5]
        gaps=[[abs(Z*(1+phi)-beta/(2*mass)-u) for Z,m in ends for u in [Q if j==0 else R*(m+B)/60]] for j in range(2)]
        return dict(band=e/1000,witness=dict(zip(KEYS,[R,Q,A,B])),flow_error=phi,drift_mmol_bed=beta,
                    min_cost=dot(z,z),capacity_gap_mmolg=max(gaps[0]),rate_gap_mmolg=max(gaps[1]))
    return eq,rows,event


def face(eq,rows,e):
    # A multiplier certificate at one point determines an entire interval.
    planes=[(a,b+w*e) for a,b,w,k in rows]
    z=projection(eq,planes)
    assert z is not None
    active=[i for i,(a,b) in enumerate(planes) if abs(dot(a,z)-b)<1e-8]
    for n in range(min(5,len(active)),-1,-1):
        for ix in combinations(active,n):
            A=[eq[0]]+[rows[i][0] for i in ix]
            # Orthonormalize the chosen rows to avoid a squared condition number.
            basis=[]
            R=[]
            for u in A:
                v=list(u)
                r=[]
                for w in basis:
                    r.append(dot(v,w))
                    v=[a-r[-1]*b for a,b in zip(v,w)]
                norm=dot(v,v)**.5
                if norm<1e-10:break
                basis.append([a/norm for a in v])
                R.append(r+[norm])
            if len(basis)!=len(A):continue
            def coefficients(b):
                y=[]
                for a,t in zip(R,b):y.append((t-dot(a,y))/a[-1])
                x=[dot(y,w) for w in zip(*basis)]
                lam=[0.]*len(b)
                for j in reversed(range(len(b))):
                    lam[j]=(-y[j]-sum(R[i][j]*lam[i] for i in range(j+1,len(b))))/R[j][j]
                return x,lam[1:]
            p,mu=coefficients([eq[1]]+[rows[i][1] for i in ix])
            t,nu=coefficients([0.]+[rows[i][2] for i in ix])
            tests=[(b-dot(a,p),d-dot(a,t)) for a,b,d,k in rows]+list(zip(mu,nu))
            if min(x+y*e for x,y in tests)<-2e-8:continue
            l,r=0.,LAST
            for x,y in tests:
                if y>1e-9:l=max(l,-x/y)
                if y< -1e-9:r=min(r,-x/y)
            if l-1e-8<=e<=r+1e-8 and r-l>1e-9:
                return l,r,p,t
    raise ArithmeticError('unresolved active set')


def path(row,windows,mass,mode,pair):
    eq,rows,report=make(row,windows,mass,mode,pair)
    u,t=eq
    system=[(a+[-w],b) for a,b,w,k in rows]+[(u+[0.],t),([-x for x in u]+[0.],-t)]
    floor=eliminate(system)
    if floor is None or floor*1000>LAST:return None
    start=1000*floor
    def cover(l,h):
        if h-l<2e-8:return []
        a,b,p,v=face(eq,rows,(l+h)/2)
        assert b-a>1e-9 and b>l and a<h
        return cover(l,a)+[(max(l,a),min(b,h),p,v)]+cover(b,h)
    intervals=cover(start,LAST)
    nodes=[]
    pieces=[]
    for l,h,p,v in intervals:
        def z(e):return [x+e*y for x,y in zip(p,v)]
        m=(l+h)/2
        zs=z(m)
        active=[k for a,b,d,k in rows if abs(dot(a,zs)-b-m*d)<1e-8]
        nodes.append(report(z(l),l))
        pieces.append(dict(active=active,mid_cost=dot(zs,zs)))
    nodes.append(report(z(LAST),LAST))
    probes=[]
    for band in [(.00970,.00974,.010),(.00190,.00328,.00335)][mode]:
        x=projection(eq,[(a,b+1000*band*w) for a,b,w,k in rows])
        probes.append(dot(x,x) if x is not None else None)
    return dict(nodes=nodes,pieces=pieces,probes=probes)


def solve(row,clock,ci,mass):
    gap=max(ci['capacity_gap_mmolg'],ci['rate_gap_mmolg'])
    result=dict(nominal_floor=gap,nominal_pass=[int(gap<=e) for e in (.00970,.00974,.010)])
    for i,mode in enumerate(('standard','ambient')):
        result[mode]={k:path(row,clock['slices'],mass,i,pair) for k,pair in DOMAIN.items()}
    return result
