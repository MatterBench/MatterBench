"""Independent Decimal bounds on the four common-budget minima.

On every edge of the dry box the positive required distance is a
quadratic divided by a norm. Bound the norm from above by its secant.
This checks optimality without relying on a grid or local derivatives.
"""
from decimal import Decimal as D
from itertools import product


def bounded_positive_ratio(X,Y,numerator,z):
    # The numerator is linear plus homogeneous quadratic in x,y. Scaling
    # a point along its ray makes the quotient affine in the scale.
    # Hence the four box edges cover at least one global minimizer.
    def price(x,y):
        return numerator(x,y)/z(x,y),x,y
    best=min(price(x,y) for x,y in product(X,Y))
    assert best[0]>0
    for fixed,free,x_free in [(y,X,True) for y in Y]+[(x,Y,False) for x in X]:
        def pair(q):
            return (q,fixed) if x_free else (fixed,q)
        todo=[free]
        while todo:
            left,right=todo.pop()
            mid=(left+right)/2
            best=min(best,price(*pair(mid)))
            r=best[0]
            a,b,c=[pair(t) for t in (left,mid,right)]
            nl,nm,nr=[numerator(*pt) for pt in (a,b,c)]
            zl,zr=z(*a),z(*c)
            # In normalized edge position t in [0,1], n(t)-r*chord(z)
            # is an exactly known quadratic. Its minimum bounds n-r*z.
            A=2*(nl+nr-2*nm)
            B=nr-nl-A-r*(zr-zl)
            C=nl-r*zl
            lower=min(C,nr-r*zr)
            if A>0 and -2*A<B<0:
                lower=min(lower,C-B*B/(4*A))
            # z >= free_lower * sqrt(1-rho^2) > 0.3*free_lower
            # for either prescribed shape. Bound on the radius gap < 1e-22.
            if lower < -D('3e-23')*free[0]:
                todo.extend([(left,mid),(mid,right)])
    return best


def derive_shared(box,independent):
    X,U,Y,V=box
    cap=min(U[0],V[0])

    def solve(event,rho):
        if independent[event+'_radius_mmolg']==0:
            return dict(radius_mmolg=0.,delta_mmolg=[0.,0.],
                        witness=independent[event+'_witness'].copy())
        tie=event=='tie'
        def distance(x,y,u,v):
            return u/x-v/y if tie else (v-y)/x-(u-x)/y
        def normal(x,y):
            return (1/x,-1/y) if tie else (-1/y,1/x)
        # Use unit-ball coordinates delta=(p, rho*p + sqrt(1-rho^2)*q).
        # Select the closest wet corner by evaluating the signed gap.
        s=1 if distance(X[0],Y[0],U[0],V[0])>0 else -1
        u,v=min(product(U,V),key=lambda w:s*distance(X[0],Y[0],*w))
        root=(1-rho*rho).sqrt()
        def numerator(x,y):
            return x*y*(s*distance(x,y,u,v)-(D('.01') if tie else 0))
        def support(x,y):
            a,b=normal(x,y)
            return a+rho*b,root*b
        def z(x,y):
            return ((x-rho*y)**2+(root*y)**2).sqrt()
        r,x,y=bounded_positive_ratio(X,Y,numerator,z)
        if r>cap+D('1e-22'):
            return None
        k,l=support(x,y)
        m=-s*r/(k*k+l*l).sqrt()
        p,q=m*k,m*l
        du,dv=p,rho*p+root*q
        wet1,wet2=max(D(0),u+du),max(D(0),v+dv)
        return dict(radius_mmolg=float(r),delta_mmolg=[float(du),float(dv)],
                    witness=dict(u4=float(x),u15=float(y),u4w=float(wet1),u15w=float(wet2)))
    return {kind+'_'+event:solve(event,rho) for event in ('tie','parity')
            for kind,rho in [('circle',D(0)),('ellipse',D('0.925'))]}
