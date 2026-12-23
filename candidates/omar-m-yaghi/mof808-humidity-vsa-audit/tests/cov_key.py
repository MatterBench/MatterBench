"""Construct the entire box-constrained log-gain path by orthogonal projections."""
from math import log,sqrt,exp,fsum
from itertools import product

AXES=('u4','u15','u4w','u15w')
SCALE=(.04,.12,.06,.08)
LIMIT=(1.,3.5,2.5,1.)
A=(-.04,.12,.06,-.08)
LO,HI=-.31,.94


def target(row):
    x,y,u,v=[float(row[k]) for k in AXES]
    return log(x/y)+log(v/u)


def faces(target_value):
    for state in product(('lower','free','upper'),repeat=4):
        free=[j for j,k in enumerate(state) if k=='free']
        if not free:continue
        p=[c*{'lower':-1,'upper':1,'free':0}[k] for c,k in zip(LIMIT,state)]
        normal=sum(A[i]**2 for i in free)
        b=(target_value-fsum(v*w for v,w in zip(p,A)))/normal
        for i in free:p[i]=A[i]*b
        # w = projection of ones onto the tangent space of the face.
        k=fsum(A[i] for i in free)/normal
        w=[(1-k*x if j in free else 0.) for j,x in enumerate(A)]
        d=3-fsum(t*t for t in w)
        S=fsum(p)
        q=[d*v+S*t for v,t in zip(p,w)]
        def conditions(t):
            den=1+d*t
            lam=b*den-S*k*t
            for i,s in enumerate(state):
                x=p[i]+q[i]*t
                if s=='free':
                    yield LIMIT[i]*den+x
                    yield LIMIT[i]*den-x
                else:
                    residual=x-S*t-lam*A[i]
                    yield residual if s=='lower' else -residual
        # Positive denominator throughout. Each signed KKT slack is affine.
        l,h=LO,HI
        for a,z in zip(conditions(LO),conditions(HI)):
            if min(a,z)>=-1e-13:continue
            if max(a,z)<0:
                l=HI
                break
            root=(LO*z-HI*a)/(z-a)
            if a<0:l=max(l,root)
            else:h=min(h,root)
        if l<h-1e-11:
            yield l,h,dict(active=list(state),p=p,q=q,d=d)


def roots(a,b,c):
    if abs(a)<1e-14:
        if abs(b)>1e-14:yield -c/b
    elif b*b>=4*a*c:
        v=sqrt(b*b-4*a*c)
        yield (-b-v)/(2*a)
        yield (-b+v)/(2*a)


def radius(z,t):
    common=fsum(z)*t/(1+3*t)
    inv=[(x-common)/(1-t) for x in z]
    r=sqrt(max(0.,fsum(v*w for v,w in zip(z,inv))))
    return r,(fsum(x*x for x in inv)-fsum(inv)**2)/(2*r) if r else 0.


def point(branch,t):
    d=branch['d']
    den=1+t*d
    z=[(p+t*q)/den for p,q in zip(branch['p'],branch['q'])]
    dz=[(q-x*d)/den for q,x in zip(branch['q'],z)]
    r,dr=radius(z,t)
    return z,r,dict(dz=dz,dr=dr)


def derive(row):
    b=target(row)
    if abs(b)>sum(x*abs(y) for x,y in zip(LIMIT,A)):return None
    if abs(b)<1e-14:b=0.
    intervals=sorted(faces(b))
    assert intervals[0][0]==LO and intervals[-1][1]==HI
    assert all(abs(i[1]-j[0])<1e-11 for i,j in zip(intervals,intervals[1:]))
    crit=[h for l,h,br in intervals[:-1]]
    stat=[]
    for l,h,br in intervals:
        x=sum(v*v for v in br['p'])
        y=sum(br['p'])**2
        d=br['d']
        # The squared objective on this face is (x-y*t/(1+d*t))/(1-t).
        stat.extend(r for r in roots(x*d*d-y*d,2*x*d,x-y) if l<r<h)
    events=[]
    for t in sorted([LO,HI]+crit+stat):
        j=sum(c<t for c in crit)
        z,r,left=point(intervals[j][2],t)
        right=point(intervals[j+int(t in crit)][2],t)[2]
        witness={key:float(row[key])*exp(x*s) for key,x,s in zip(AXES,z,SCALE)}
        events.append(dict(rho=t,radius=r,z=z,witness=witness,left=left if t>LO else None,
                           right=right if t<HI else None))
    return dict(critical=crit,stationary=stat,branches=[br for l,h,br in intervals],events=events)
