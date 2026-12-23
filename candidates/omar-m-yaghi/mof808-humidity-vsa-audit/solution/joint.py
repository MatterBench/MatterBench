"""Common wet-error budgets on a rounded uptake box."""
from itertools import product
from math import sqrt, hypot, copysign

NAMES = ('u4','u15','u4w','u15w')


def edge_candidates(a,b,c,f,rho,lo,hi):
    """Stationary distances along a dry edge, including multiple roots.

    n(t) = a*t^2 + b*t + c. The scaled distance is n(t) / z(t)
    where z^2 = (t-rho*f)^2 + (1-rho^2)*f^2. The sign of its
    derivative is that of n' z^2 - n(t-rho*f), a cubic or linear.
    Partition at the quadratic critical points before isolating roots.
    """
    p,q,r,s = a, -3*a*rho*f, 2*a*f*f-b*rho*f-c, b*f*f+c*rho*f
    def derivative(t):
        return ((p*t+q)*t+r)*t+s
    cuts=[lo,hi]
    if p:
        disc=q*q-3*p*r
        if disc>=0:
            k=-q-copysign(sqrt(disc),q)
            for t in ((k/(3*p),r/k) if k else (0.,)):
                if lo<t<hi:
                    cuts.append(t)
    cuts.sort()
    yield from cuts
    for left,right in zip(cuts,cuts[1:]):
        dl,dr=derivative(left),derivative(right)
        if dl*dr>=0:
            continue
        for _ in range(76):
            mid=(left+right)/2
            val=derivative(mid)
            if dl*val<=0:
                right=mid
            else:
                left=mid
        yield (left+right)/2


def shared(box,independent,shapes=(('circle',0.),('ellipse',.925))):
    """Optimize each event separately. The wet coordinates in a witness
    are final values and must back out to the original rounded intervals.
    """
    X,Y,U,V=[tuple(map(float,pair)) for pair in box]
    cap=min(U[0],V[0])

    def one(event,rho):
        old=independent[event+'_radius_mmolg']
        if old is None:
            # Component magnitudes cannot exceed the common radius.
            return None
        if not old:
            return dict(radius_mmolg=0.,delta_mmolg=[0.,0.],
                        witness=independent[event+'_witness'].copy())
        tie=event=='tie'
        # Since rounding alone cannot reach the target, every point
        # is on the same side. Choose the nearer wet corner for that side.
        x,y,u,v=X[0],Y[0],U[0],V[0]
        raw=y*u-x*v if tie else x*x-y*y-x*u+y*v
        sign=1 if raw>0 else -1
        u,v=(U[0],V[1]) if (sign>0)==tie else (U[1],V[0])

        def candidate(x,y):
            c,d=(y,-x) if tie else (-x,y)
            e=c+rho*d
            g=d+rho*c
            h=hypot(x-rho*y,y*sqrt(1-rho*rho))
            n=sign*(c*u+d*v+(0 if tie else x*x-y*y))-(.01*x*y if tie else 0)
            return n/h,x,y,-sign*e/h,-sign*g/h

        # On a ray through the dry rectangle the signed distance
        # is affine in scale. At least one minimizer lies on an edge.
        options=[]
        for y in Y:
            abc=(0.,-sign*v-.01*y,sign*y*u) if tie else (sign,-sign*u,sign*y*(v-y))
            options.extend(candidate(x,y) for x in edge_candidates(*abc,y,rho,*X))
        for x in X:
            abc=(0.,sign*u-.01*x,-sign*x*v) if tie else (-sign,sign*v,sign*x*(x-u))
            options.extend(candidate(x,y) for y in edge_candidates(*abc,x,rho,*Y))
        r,x,y,du,dv=min(options)
        if r>cap+1e-14:
            return None
        p,q=du*r,dv*r
        return dict(radius_mmolg=r,delta_mmolg=[p,q],
                    witness=dict(zip(NAMES,(x,y,max(0.,u+p),max(0.,v+q)))))

    return {label+'_'+event:one(event,rho) for label,rho in shapes
            for event in ('tie','parity')}

def path(box,fit):
    """Critical correlations via contact of the edge stationary point with
    each box endpoint. Re-evaluate the full common-budget optimization at
    every requested node, including both sides of each switch.
    """
    X,Y,U,V=[tuple(map(float,t)) for t in box]
    left,right=.91,.95
    def parity(rho):
        return shared(box,fit,[('trial',rho)])['trial_parity']
    first=parity(left)
    if first is None:
        return None
    if first['radius_mmolg']==0:
        return dict(critical=[],branches=[],nodes=[])
    # Include all dry vertex contacts, then discard inactive ones.
    candidates=set()
    for x,y,u,v in product(X,Y,U,V):
        gap=x*x-y*y-x*u+y*v
        for dp,k,b in [(2*x-u,x,y),(v-2*y,y,x)]:
            den=gap*b-2*dp*x*y
            if den:
                root=(gap*k-dp*(x*x+y*y))/den
                if left<root<right:candidates.add(root)
    def active(rho):
        ans=parity(rho)
        w=ans['witness']
        du,dv=ans['delta_mmolg']
        p=[w['u4'],w['u15'],w['u4w']-du,w['u15w']-dv]
        return {key:('lower' if abs(t-l)<1e-10 else 'upper' if abs(t-h)<1e-10 else 'free')
                for key,t,(l,h) in zip(NAMES,p,[X,Y,U,V])}
    branches=[]
    critical=[]
    cuts=[left]+sorted(candidates)+[right]
    for a,b in zip(cuts,cuts[1:]):
        law=active((a+b)/2)
        if branches and law==branches[-1]:
            continue
        if branches:critical.append(a)
        branches.append(law)
    cuts=[left]+critical+[right]
    points=[a+(b-a)*i/4 for a,b in zip(cuts,cuts[1:]) for i in range(4)]+[right]
    nodes=[]
    for rho in points:
        z=parity(rho)
        x,y=z['witness']['u4'],z['witness']['u15']
        slope=z['radius_mmolg']*x*y/(x*x+y*y-2*rho*x*y)
        nodes.append(dict(rho=rho,slope_mmolg=slope,**z))
    return dict(critical=critical,branches=branches,nodes=nodes)
