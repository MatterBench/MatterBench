"""Joint pressure transfer and log-fit error under two simultaneous reversals."""
from math import exp,log,sqrt,sinh,cosh,hypot,fsum
from calibrate import dot

AXES=('u4','u15','u4w','u15w')
SIGMA=(.04,.12,.06,.08)
TARGETS=((0.,0.),(.02,.05),(.10,.10))


def caps(w,k,j):
    t=exp(w)
    f=(k+j*t)/(t*t-1)
    df=-(2*k*t*t+j*t*(1+t*t))/(t*t-1)**2
    return [(log(1-d-f),-df/(1-d-f)) for d in (k,0.)]


def model(row):
    y=list(map(lambda k:log(float(row[k])),AXES))
    m,n=[(y[i+1]-y[i])/log(15/4) for i in (0,2)]
    return y,[[.02*u,.01*v*u] for u,v in ((m,-1),(m,1),(n,-1),(n,1))]


def solve_one(row,k,j,P):
    base,A=model(row)
    h=[1/s**2 for s in SIGMA]
    mean=lambda v:dot(h,v)/sum(h)
    def center(v):
        c=mean(v)
        return [x-c for x in v]
    col=[center(v) for v in zip(*A)]
    def mul(x,y):return fsum(a*b*c for a,b,c in zip(x,y,h))
    aa,ab,bb=mul(*[col[0]]*2),mul(*col),mul(*[col[1]]*2)
    def profile(w):
        (g,dg),(f,df)=caps(w,k,j)
        V=[u-b for u,b in zip((0.,w,g,w+f),base)]
        l,r=map(lambda v:mul(v,center(V)),col)
        def trust(lam):
            det=(aa+lam)*(bb+lam)-ab**2
            return [((bb+lam)*l-ab*r)/det,((aa+lam)*r-ab*l)/det]
        if P==0:p=[0.,0.]
        else:
            p=trust(0.)
            if hypot(*p)>P:
                lo,hi=0.,1.
                while hypot(*trust(hi))>P:hi*=2
                for _ in range(65):
                    v=(lo+hi)/2
                    if hypot(*trust(v))>P:lo=v
                    else:hi=v
                p=trust(hi)
        delta=[v-dot(t,p) for v,t in zip(V,A)]
        X=-mean(delta)
        z=[(v+X)/s for v,s in zip(delta,SIGMA)]
        grad=dot([v/s for v,s in zip(z,SIGMA)],[0,1,dg,1+df])
        return grad,z,p,[X,X+w,X+g,X+w+f]
    lo=log((j+sqrt(j*j+4*(1-k)))/(2*(1-k)))+1e-8
    hi=3.
    assert profile(lo)[0]<0<profile(hi)[0]
    for _ in range(76):
        w=(lo+hi)/2
        if profile(w)[0]<0:lo=w
        else:hi=w
    w=(lo+hi)/2
    _,z,p,Y=profile(w)
    (g,dg),(f,df)=caps(w,k,j)
    l,r=-z[2]/SIGMA[2],-z[3]/SIGMA[3]
    # Use the log gain comparison as one supporting plane. Its wet
    # components have opposite signs. The other plane caps the high gain.
    assert min(l,r+l*exp(f-g))>0
    slope=l*dg+r*df
    normal=[-l+slope,-r-slope,l,r]
    cost=sqrt(dot(z,z))
    norm=sqrt(sum((s*v)**2 for s,v in zip(SIGMA,normal)))
    pressure=hypot(*(dot(v,normal) for v in zip(*A)))
    bound=(dot(normal,base)-l*g-r*f+slope*w-P*pressure)/norm
    assert abs(cost-bound)<1e-9
    return dict(radius=cost,lower=bound-1e-10,pressure=p,z=z,
        witness=dict(zip(AXES,map(exp,Y))),slope=-pressure/norm)


def solve(row):
    y,_=model(row)
    if not (y[0]<y[1] and y[2]<y[3] and y[2]-y[0]>y[3]-y[1]>0):return None
    trials=[]
    for k,j in TARGETS:
        points=[solve_one(row,k,j,p) for p in (0.,1.,2.)]
        target=(points[0]['radius']+points[2]['radius'])/2
        p=1.
        for _ in range(8):
            z=solve_one(row,k,j,p)
            err=z['radius']-target
            if abs(err)<1e-12:break
            p-=err/z['slope']
        trials.append(dict(points=points,inverse_budget=p,inverse=z))
    # Standalone witnesses for the middle target on the original dry order.
    direction=[s*d for s,d in zip(SIGMA,(1,-1,-1,1))]
    gain=[3.8*v/hypot(*direction) for v in direction]
    x,Y,u,v=[exp(a) for a in y]
    change=log((Y+x*((u-x)/Y-.06))/v)/SIGMA[-1]
    return dict(trials=trials,gain_only=gain,margin_only=[0.,0.,0.,change],
                joint_at_four='no',both_positive='impossible')
