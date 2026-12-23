"""Exact equal gains with four multiplicative uptake errors."""
from itertools import product
from math import sqrt,log,exp,fsum

ORDER=('u4','u15','u4w','u15w')
SIGMA=[.04,.12,.06,.08]
CAP=[1.,3.5,2.5,1.]
DOMAIN=(-.31,.94)


def pieces(B):
    # Write the stationarity equations as a common offset plus a multiple
    # of the log-gain normal, clipped to the four coordinate boxes.
    a=[-.04,.12,.06,-.08]
    for status in product([0,-1,1],repeat=4):
        fixed=[i for i,x in enumerate(status) if x]
        free=[i for i,x in enumerate(status) if not x]
        if not free:continue
        D=sum(status[i]*CAP[i] for i in fixed)
        E=B-sum(status[i]*CAP[i]*a[i] for i in fixed)
        S=sum(a[i] for i in free)
        Q=sum(a[i]**2 for i in free)
        h=3-len(free)
        d=Q*h+S*S
        p=[E*v for v in a]
        q=[(E*h-S*D)*v+Q*D+S*E for v in a]
        low,high=DOMAIN
        for i,k in enumerate(status):
            for side in ([k] if k else [-1,1]):
                sign=1 if k else -1
                f0=sign*(side*p[i]-CAP[i]*Q)
                f1=sign*(side*q[i]-CAP[i]*d)
                if f1>0:low=max(low,-f0/f1)
                elif f1<0:high=min(high,-f0/f1)
                elif f0<-1e-13:low=2
            if k:p[i],q[i]=k*CAP[i]*Q,k*CAP[i]*d
        if high>low+1e-12:
            yield low,high,dict(active=[['free','upper','lower'][k] for k in status],
                                p=[v/Q for v in p],q=[v/Q for v in q],d=d/Q)


def point(branch,rho):
    d=branch['d']
    den=1+rho*d
    z=[(p+rho*q)/den for p,q in zip(branch['p'],branch['q'])]
    dz=[(q-d*p)/den**2 for p,q in zip(branch['p'],branch['q'])]
    s=fsum(z)**2/4
    u=fsum(x*x for x in z)-s
    radius=sqrt(u/(1-rho)+s/(1+3*rho))
    dr=(u/(1-rho)**2-3*s/(1+3*rho)**2)/(2*radius) if radius else 0.
    return z,radius,dict(dz=dz,dr=dr)


def solve(row):
    x,y,u,v=base=[float(row[k]) for k in ORDER]
    B=log((x*v)/(y*u))
    if abs(B)>sum(c*s for c,s in zip(CAP,SIGMA)):return None
    if abs(B)<1e-15:B=0.
    intervals=sorted(pieces(B))
    critical=[t[0] for t in intervals[1:]]
    stationary=[]
    for l,h,br in intervals:
        if point(br,l)[2]['dr']<0<point(br,h)[2]['dr']:
            for _ in range(65):
                m=(l+h)/2
                if point(br,m)[2]['dr']<0:l=m
                else:h=m
            stationary.append((l+h)/2)
    events=[]
    for rho in sorted([*DOMAIN,*critical,*stationary]):
        adjacent=[br for l,h,br in intervals if l-1e-11<=rho<=h+1e-11]
        z,radius,dl=point(adjacent[0],rho)
        dr=point(adjacent[-1],rho)[2]
        witness={k:b*exp(s*w) for k,b,s,w in zip(ORDER,base,SIGMA,z)}
        events.append(dict(rho=rho,z=z,radius=radius,witness=witness,
            left=dl if rho>DOMAIN[0] else None,right=dr if rho<DOMAIN[1] else None))
    return dict(critical=critical,stationary=stationary,branches=[t[2] for t in intervals],events=events)
