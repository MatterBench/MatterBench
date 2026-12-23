"""Independent minimax key, with cuts taken along slanted scale/phase lines."""
from timing7 import line,direct
from functools import lru_cache
from bisect import bisect_right
from math import inf,fsum
BANDS={'standard':[.0082,.0085,.010],'ambient':[.0028,.00295,.0031,.004]}


def model(arms,rows,row):
    W=min(a[1] for a in arms)
    op=rows['operating']
    flow=float(op['pressure_atm'])*float(op['flow_mL_min'])/float(rows['column']['through_bed_sccm'])
    temp=[273.15+float(t) for t in op['T_C'].split('-')]
    Z=.0045/(2*float(rows['column']['mass_g']))
    widths=arms[1][-1]
    rate=float(row['rate'])/60
    m=fsum(widths)/len(widths)
    b=float(row['t_regen'])
    targets=[(float(row['si_capacity']),0.),(rate*(b+m),rate*m)]
    def factors(mode):
        return [(273.15,1.)]*2 if mode=='standard' else [(T,flow*273.15/T) for T in temp]

    @lru_cache(128)
    def sweep(d):
        pieces=line(arms,d*W,0.,0.,1.,-1/30,1/30)
        # Keep domain endpoints and every piece where a stationary
        # point for any admissible flow and target could lie.
        limit=rate*m/(.96*min(1.,flow*273.15/max(temp)))
        lower=rate*m/(1.04*max(1.,flow*273.15/min(temp)))
        critical=[pieces[0],pieces[-1]]
        for p in pieces:
            l,r=2*p[2]*p[0]+p[3],2*p[2]*p[1]+p[3]
            if l>r:l,r=r,l
            if l<=0<=r or l<=limit and r>=lower:critical.append(p)
        return critical

    def wall(mode,d,F,sign,j):
        T,scale=factors(mode)[sign<0]
        multiplier=scale*(1+.04*F)
        u,v=targets[j]
        ans=-inf
        for l,h,A,B,C in sweep(d):
            slope=B-v/multiplier
            candidates=[l,h]
            if A*sign<0 and l<-slope/(2*A)<h:candidates.append(-slope/(2*A))
            for t in candidates:
                y=scale*((A*t+B)*t+C)
                gap=sign*(y*(1+.04*F)-u-t*v)
                if gap>ans:
                    ans=gap
                    result=(gap,t,j,T,y)
        return result

    def worst(mode,d,F,B,j):
        candidates=[]
        for s in (-1,1):
            z,t,_,T,y=wall(mode,d,F,s,j)
            candidates.append(dict(tau=t,temperature_K=T,mean=y*(1+.04*F)-Z*B,
                                   elapsed_min=len(widths)*(b+m*(1+t)),gap=z-s*Z*B))
        return max(candidates,key=lambda a:a['gap'])

    def support(mode,d,F,s):
        if targets[0][0]>targets[1][0]+targets[1][1]/30:
            return wall(mode,d,F,s,int(s==1))
        return max(wall(mode,d,F,s,j) for j in [0,1])

    def adaptive(mode):
        delta=max(abs(targets[0][0]-targets[1][0]+x*rate*m/30)/2 for x in (-1,1))
        return max(delta,support(mode,0.,-1.,1)[0],support(mode,0.,1.,-1)[0])
    return W,Z,targets,factors,support,worst,adaptive


def project(U,L,z,eps):
    # two signed affine residuals c+a*f-z*b, h-k*f+z*b
    c,a=U
    h,k=L
    if eps is None:
        # The reduced objective is max of three scalar affine functions.
        pieces=[(c-z,a),(h-z,-k),((c+h)/2,(a-k)/2)]
        pts=[1.,-1.]
        for i,(d,e) in enumerate(pieces):
            for p,q in pieces[:i]:
                if e!=q and -1<(x:=(p-d)/(e-q))<1:pts.append(x)
        val,x=min((max(d+e*x for d,e in pieces),x) for x in pts)
        y=min(1.,max(-1.,((c-h)+(a+k)*x)/(2*z)))
        return val,x,y
    lo,hi=-1.,1.
    # Eliminate drift. Recover the closest point to zero on every vertical slice.
    for u,v in ((a,eps+z-c),(-k,eps+z-h),(a-k,2*eps-c-h)):
        if u>0:hi=min(hi,v/u)
        elif u<0:lo=max(lo,v/u)
        elif v<0:return inf,0.,0.
    if lo>hi+1e-12:return inf,0.,0.
    def at(x):
        x=max(lo,min(x,hi))
        y=min((eps-h+k*x)/z,max(0.,(c-eps+a*x)/z))
        return x*x+y*y,x,y
    return min(map(at,[lo,hi,0.,a*(eps-c)/(z*z+a*a),k*(h-eps)/(z*z+k*k)]))


def quadratic_range(pieces,u,v,alpha,beta,gamma):
    best=inf
    start=max(0,bisect_right(pieces,(u,inf))-1)
    for i in range(start,len(pieces)):
        l,h,A,B,C=pieces[i]
        if l>v:break
        l,h=max(l,u),min(h,v)
        if l>h:continue
        a,b,c=alpha*A,alpha*B+beta,alpha*C+gamma
        t=min(h,max(l,-b/(2*a))) if a>0 else l
        best=min(best,(a*t+b)*t+c,(a*h+b)*h+c)
    return best


def derive(arms,rows,row):
    W,Z,targets,factors,support,worst,adaptive=model(arms,rows,row)
    def task(mode,eps):
        @lru_cache(None)
        def fit(d):
            F=0.
            for _ in range(12):
                cuts=[]
                for s in (1,-1):
                    val,t,j,T,A=support(mode,d,F,s)
                    cuts.append((val-s*.04*A*F,.04*A))
                val,x,y=project(*cuts,Z,eps)
                if val==inf:return inf,d,0.,0.
                if abs(x-F)<1e-10:break
                F=x
            return val+(d*d if eps is not None else 0.),d,x,y

        samples=[fit(t/4) for t in range(-4,5)]
        if eps is not None:
            _,center,_,_=min(samples)
            lo,hi=max(center-.25,-1.),min(center+.25,1.)
            for _ in range(30):
                left,right=(2*lo+hi)/3,(lo+2*hi)/3
                u,v=fit(left),fit(right)
                samples.extend([u,v])
                if u<v:hi=right
                else:lo=left
        val,d,x,y=min(samples)
        assert val<inf
        cap,mark=[worst(mode,d,x,y,j) for j in [0,1]]
        if eps is None:val=max(cap['gap'],mark['gap'])
        else:assert max(cap['gap'],mark['gap'])<eps+1e-10
        # Every phase in the entire box admits the following two adversary
        # choices. They need not be worst cases away from the optimizer.
        # Their slopes keep the middle marker near the same pressure trace.
        curves=[]
        for s,(_,factor) in zip((1,-1),factors(mode)):
            _,t,j,_,_=support(mode,d,x,s)
            dt=-W/45 if abs(t)<.032 else 0.
            t0=t-d*dt
            if abs(t0)+abs(dt)>1/30:dt,t0=0.,t
            pieces=line(arms,0.,W,t0,dt)
            a,b=targets[j]
            curves.append((pieces,s*factor,-s*b*dt,-s*(a+b*t0)))
        pad=1e-10 if eps is None else 3e-7
        todo=[(-1.,1.)]
        while todo:
            l,h=todo.pop()
            extra=(0. if eps is None or l<=0<=h else min(l*l,h*h))
            if extra>=val-pad:continue
            cuts=[]
            for p,m,b,c in curves:
                # The pointwise minimum over phase is concave in flow, so
                # its chord between both physical limits is a lower bound.
                left,right=[quadratic_range(p,l,h,m*f,b,c) for f in (.96,1.04)]
                cuts.append(((left+right)/2,abs(right-left)/2))
            bound=project(*cuts,Z,eps)[0]+extra
            if bound<val-pad:
                assert h-l>1e-12,(mode,eps,val,bound,l,h)
                mid=(l+h)/2
                todo.extend(((l,mid),(mid,h)))
        return dict(value=val,lower=val-pad,phase_s=d*W*60,flow_error=x*.04,
                    drift=y*.0045,capacity=cap,marker=mark)

    out={}
    for mode,probes in BANDS.items():
        floor=task(mode,None)
        out[mode]=dict(floor=floor,trials=[task(mode,b) if floor['value']<=b else None for b in probes],
                       adaptive_floor=adaptive(mode))
    return out
