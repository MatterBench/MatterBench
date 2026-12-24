"""Independent one-dimensional continuation with a derivative sign certificate."""
from decimal import Decimal as D,localcontext
from expected import wet_box,margin_extrema


def bisect(fun,l,h):
    sign=fun(l)>0
    for _ in range(120):
        m=(l+h)/2
        if (fun(m)>0)==sign:l=m
        else:h=m
    return (l+h)/2


def continuation(record,fit,queries=None):
    with localcontext() as ctx:
        ctx.prec=48
        l,h=D('.91'),D('.95')
        if fit['parity_radius_mmolg']==0:
            return dict(critical=[],branches=[],nodes=[])
        box=wet_box(record)
        swap=margin_extrema(box)[1][0]<0
        X,U,Y,V=box[2:]+box[:2] if swap else box
        low,high=('u15','u4') if swap else ('u4','u15')
        u,y,v=U[1],Y[1],V[0]
        def gap(x):
            return y*(v-y)-x*(u-x)
        def square(x,rho):
            return (y-x)**2+2*x*y*(1-rho)
        def derivative(x,rho):
            return (2*x-u)*square(x,rho)-gap(x)*(x-y*rho)
        def point(rho):
            if derivative(X[0],rho)>=0:return X[0],'lower'
            if derivative(X[1],rho)<=0:return X[1],'upper'
            return bisect(lambda x:derivative(x,rho),*X),'free'
        # Certify the decreasing direction in the second dry coordinate
        # and strict increase of the first derivative numerator in x.
        assert Y[0]>h*X[1] and 2*Y[0]>v
        min_sq=(y-X[1])**2+2*X[0]*y*(1-h)
        product_lo=min((2*x-u)*(b-r*y) for x in X for b in X for r in (l,h))
        assert 2*min_sq+product_lo-max(map(gap,X))>0
        a=point(l)[0]
        if gap(a)/square(a,l).sqrt()>min(U[0],V[0]):
            return None
        cuts=[l,h]
        for x in X:
            if derivative(x,l)*derivative(x,h)<0:
                cuts.append(bisect(lambda t:derivative(x,t),l,h))
        cuts.sort()
        groups=[]
        query=[l]
        for start,end in zip(cuts,cuts[1:]):
            state=point((start+end)/2)[1]
            groups.append({low:state,high:'upper',low+'w':'upper',high+'w':'lower'})
            query.extend(start+(end-start)*i/4 for i in range(1,5))
        if queries is not None:
            query=[D(str(r)) for r in queries]
        data=[]
        for rho in query:
            x=point(rho)[0]
            q=square(x,rho)
            z=gap(x)/q
            r=z*q.sqrt()
            du,dv=z*(x-rho*y),z*(rho*x-y)
            w={low:float(x),high:float(y),low+'w':float(u+du),high+'w':float(v+dv)}
            data.append(dict(rho=float(rho),radius_mmolg=float(r),delta_mmolg=list(map(float,(dv,du) if swap else (du,dv))),
                             slope_mmolg=float(r*x*y/q),witness=w))
        return dict(critical=list(map(float,cuts[1:-1])),branches=groups,nodes=data)
