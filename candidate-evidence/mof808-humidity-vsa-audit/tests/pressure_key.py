"""Log-pressure response. Primal construction and a global separating plane."""
from math import log,exp,sqrt,fsum,hypot
from cal_key import dot

KEYS=('u4','u15','u4w','u15w')
S=(.04,.12,.06,.08)
PAIRS=[(0.,0.),(.02,.05),(.10,.10)]


def model(record):
    y=[log(float(record[k])) for k in KEYS]
    d=(y[1]-y[0])/log(15/4)
    w=(y[3]-y[2])/log(15/4)
    columns=[[.02*d,.02*d,.02*w,.02*w],[-.01*d,.01*d,-.01*w,.01*w]]
    return y,columns


def physical(row,p,z):
    b,(a,c)=model(row)
    return [exp(x+p[0]*u+p[1]*v+s*q) for x,u,v,s,q in zip(b,a,c,S,z)]


def results(vals):
    x,y,u,v=vals
    return 100*(u/x-v/y),100*((v-y)/x-(u-x)/y)


def curves(w,k,j):
    t=exp(-w)
    # High-pressure gain at simultaneous equality and its derivative.
    f=(k*t*t+j*t)/(1-t*t)
    h=(2*k*t*t+j*t*(1+t*t))/(1-t*t)**2
    return log(1-k-f),log(1-f),h/(1-k-f),h/(1-f)


def solve(record,k,j,cap):
    b,cols=model(record)
    w0=log((j+sqrt(j*j+4*(1-k)))/(2*(1-k)))+1e-8
    # Alternate exact tangential stationarity and the pressure direction.
    # Convergence alone is insufficient. The lower bound below certifies it.
    p=[0.,0.]
    for _ in range(60):
        base=[x+p[0]*a+p[1]*d for x,a,d in zip(b,*cols)]
        lo,hi=w0,3.
        for _ in range(62):
            w=(lo+hi)/2
            u,v,g,h=curves(w,k,j)
            shifts=[0.,w,u,w+v]
            x=fsum((y-z)/s**2 for y,z,s in zip(base,shifts,S))/sum(1/s**2 for s in S)
            y=[t+x for t in shifts]
            z=[(t-d)/s for t,d,s in zip(y,base,S)]
            normal=[-q/s for q,s in zip(z,S)]
            if dot(normal,[0.,1.,g,1+h])>0:lo=w
            else:hi=w
        d=[-dot(normal,a) for a in cols]
        q=[cap*x/hypot(*d) for x in d]
        if hypot(p[0]-q[0],p[1]-q[1])<1e-13:break
        p=q
    # A feasible log vector must satisfy U-X <= log(exp(V-Y)-k)
    # and V-Y <= v(Y-X). Both right sides are concave. Combine their
    # tangents at the candidate using the following nonnegative weights.
    gamma=exp(v-u)
    l=normal[2]
    m=normal[3]+l*gamma
    assert l>=0 and m>=0
    n1=[-1,gamma,1,-gamma]
    n2=[h,-1-h,0,1]
    n=[l*f+m*g for f,g in zip(n1,n2)]
    intercept=l*(u-gamma*v)+m*(v-h*w)
    length=hypot(*(s*r for s,r in zip(S,n)))
    slope=-hypot(*(dot(n,t) for t in cols))/length
    lower=(dot(n,b)-intercept)/length+cap*slope
    realized=hypot(*z)
    assert abs(lower-realized)<1e-9
    vals=physical(record,p,z)
    assert vals[1]>vals[0] and max(abs(x+100*y) for x,y in zip(results(vals),(k,j)))<1e-9
    return dict(radius=realized,lower=lower-1e-11,slope=slope,z=z,pressure=p,witness=dict(zip(KEYS,vals)))


def derive(row):
    b,_=model(row)
    if not (b[0]<b[1] and b[2]<b[3] and b[2]-b[0]>b[3]-b[1]>0):return None
    trials=[]
    for k,j in PAIRS:
        series=[solve(row,k,j,i) for i in (0.,1.,2.)]
        y=(series[0]['radius']+series[2]['radius'])/2
        lo,hi=0.,2.
        for _ in range(40):
            mid=(lo+hi)/2
            ans=solve(row,k,j,mid)
            if ans['radius']>y:lo=mid
            else:hi=mid
        trials.append(dict(points=series,inverse=ans,inverse_budget=mid))
    gain=[1.,-2.7,-1.4,1.8]
    margin=[0.,0.,0.,-1.]
    assert results(physical(row,[0.,0.],gain))[0]<-2
    assert results(physical(row,[0.,0.],margin))[1]<-5
    return dict(trials=trials,gain_only=gain,margin_only=margin,joint_at_four='no',both_positive='impossible')
