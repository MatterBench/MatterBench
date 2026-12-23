"""Primal calibration by separation, with a separate global relaxation in phase."""
from math import fsum,inf
from bisect import bisect_right
from functools import lru_cache

BANDS={'standard':(.0082,.0085,.010),'ambient':(.0028,.00295,.0031,.004)}


def profile(inputs,unit,d=None,x=None):
    """Sweep normalized x=30*tau or d=phase/W. Each moving end is a linear
    function with positive slope. Each crossing changes one second derivative."""
    f,beds=inputs
    q=g=m=0.
    changes=[]
    for k,t,c,h,e,dt,val,integ in beds:
        for j,(w,r) in enumerate(zip(h,e)):
            age=43+4*j/(len(h)-1)
            bounds=[]
            for z,s,coef in [(r-w,(age-w/2)/30,-k),(r,(age+w/2)/30,k)]:
                if d is not None:
                    z+=unit*d
                else:
                    z+=x*s
                    s=unit
                p=z-s
                i=bisect_right(t,p)
                assert i and z+s<t[-1]
                bounds.append(p)
                g+=coef*s*(f-val(p))
                old=coef*s*s*(c[i-1]-c[i])/(t[i]-t[i-1])
                m+=old
                for a in range(i,bisect_right(t,z+s)):
                    new=coef*s*s*(c[a]-c[a+1])/(t[a+1]-t[a])
                    changes.append(((t[a]-z)/s,new-old))
                    old=new
            q+=k*integ(*bounds,f)
    l=-1.
    result=[]
    for u,jump in sorted(changes)+[(1.,0.)]:
        u=min(1.,max(-1.,u))
        if u>l:result.append((l,u,q,g,m))
        h=u-l
        q+=h*(g+m*h/2)
        g+=h*m
        m+=jump
        l=u
    return result


def extreme(pieces,a,b,sign,low=-1.,high=1.):
    # maximize sign*(I(x)-a-b*x) including all smooth stationary points
    best=-inf
    start=0 if low<=-1. else max(0,bisect_right(pieces,(low,inf))-1)
    for i in range(start,len(pieces)):
        p,q,f,d,m=pieces[i]
        if p>high:break
        u,v=max(low,p),min(high,q)
        if u>v:continue
        xs=[u,v]
        if sign*m<0:
            z=p+(b-d)/m
            if u<z<v:xs.append(z)
        for x in xs:
            t=x-p
            I=f+t*(d+t*m/2)
            val=sign*(I-a-b*x)
            if val>best:
                best=val
                point=x
                area=I
    return best,point,area


def pair(U,L,b,eps):
    # Relax to one upper and one lower exposure. The inequalities in f,z
    # are  A*(1+.04*f)-b*z <= target+eps and C*(1+.04*f)-b*z >= target-eps.
    A,t=U
    C,r=L
    if eps is None:
        # Minimax over the unit square. Profile over f, clipping z.
        options=[-1.,1.]
        for h in [-b,b]:
            x=((t+r+2*h)/(A+C)-1)/.04
            if -1<x<1:options.append(x)
        def floor(f):
            a=A*(1+.04*f)-t
            c=r-C*(1+.04*f)
            z=max(-1.,min(1.,(a-c)/(2*b)))
            return max(a-b*z,c+b*z),f,z
        return min(map(floor,options))
    planes=[(.04*A,-b,eps+t-A),(-.04*C,b,eps+C-r),
            (1.,0.,1.),(-1.,0.,1.),(0.,1.,1.),(0.,-1.,1.)]
    pts=[(0.,0.)]
    for i,(u,v,w) in enumerate(planes):
        k=w/(u*u+v*v)
        pts.append((k*u,k*v))
        for a,c,s in planes[:i]:
            det=u*c-v*a
            if det:pts.append(((w*c-v*s)/det,(s*u-w*a)/det))
    return min(((x*x+y*y,x,y) for x,y in pts if all(u*x+v*y<=w+1e-13 for u,v,w in planes)),
               default=(inf,0.,0.))


def solve(inputs,rows,row):
    unit=min(b[5] for b in inputs[1])
    op=rows['operating']
    factor=float(op['flow_mL_min'])*float(op['pressure_atm'])/float(rows['column']['through_bed_sccm'])
    cold,warm=[273.15+float(t) for t in op['T_C'].split('-')]
    m=float(rows['column']['mass_g'])
    blank=.0045/(2*m)
    h=inputs[1][0][3]
    marker=fsum(h)/len(h)
    regen=float(row['t_regen'])
    rate=float(row['rate'])/60
    targets=[(float(row['si_capacity']),0.),(rate*(marker+regen),rate*marker/30)]
    @lru_cache(96)
    def sweep(d):
        # C1 over the entire sweep. Interior extrema must have derivative
        # between the two extreme target slopes (in equivalent units).
        allpieces=profile(inputs,unit,d=d)
        upper=abs(targets[1][1])/(.95*min(1.,factor*273.15/warm))
        lower=abs(targets[1][1])/(1.05*max(1.,factor*273.15/cold))
        crit=[allpieces[0]]
        for p in allpieces[1:-1]:
            a,b=p[3],p[3]+p[4]*(p[1]-p[0])
            if a*b<=0 or min(a,b)<=upper and max(a,b)>=lower:crit.append(p)
        return crit+[allpieces[-1]]
    @lru_cache(128)
    def split(x):return profile(inputs,unit,x=x)
    output={}
    for mode,bands in BANDS.items():
        levels=[(273.15,1.)]*2 if mode=='standard' else [(cold,273.15*factor/cold),(warm,273.15*factor/warm)]

        def wall(d,f,sign,j):
            temp,F=levels[0 if sign>0 else 1]
            k=F*(1+.04*f)
            a,b=targets[j]
            delta,x,area=extreme(sweep(d),a/k,b/k,sign)
            return delta*k,x,F*area,a+b*x,temp

        def exposure(d,f,sign):
            if targets[0][0]>=targets[1][0]+targets[1][1]:
                return wall(d,f,sign,int(sign==1))
            return max(wall(d,f,sign,j) for j in [0,1])

        def worst(d,f,z,j):
            best=(-inf,None)
            for sign in (1,-1):
                v,x,I,T,temp=wall(d,f,sign,j)
                gap=v-sign*blank*z
                if gap>best[0]:
                    best=gap,dict(tau=x/30,temperature_K=temp,mean=I*(1+.04*f)-blank*z,
                                  elapsed_min=len(h)*(marker*(1+x/30)+regen),gap=gap)
            return best[1]

        def calibrate(eps):
            @lru_cache(None)
            def fit(d):
                f=-1.
                for _ in range(12):
                    u=exposure(d,f,1)
                    l=exposure(d,f,-1)
                    cost,g,z=pair(u[2:4],l[2:4],blank,eps)
                    if cost==inf:return inf,d,g,z
                    if abs(f-g)<5e-10:break
                    f=g
                return cost+(0 if eps is None else d*d),d,g,z
            # Search for feasible witnesses, subsequently certified over ALL d.
            candidates=[fit(t) for t in (-1.,0.,1.)]
            lo,hi=-1.,1.
            if eps is not None:
                c=(3-5**.5)/2
                l,r=lo+c*(hi-lo),hi-c*(hi-lo)
                for _ in range(25):
                    p,q=fit(l),fit(r)
                    candidates.extend((p,q))
                    if p[0]<=q[0]:hi,r,l=r,l,lo+c*(r-lo)
                    else:lo,l,r=l,r,hi-c*(hi-l)
            cost,d,f,z=min(candidates)
            assert cost<inf
            A=worst(d,f,z,0)
            B=worst(d,f,z,1)
            residual=max(A['gap'],B['gap'])
            if eps is None:cost=residual
            else:assert residual<=eps+5e-11
            # Cover the phase domain. For each box, pick any valid pair
            # of scale constraints. Relax by the best independent responses
            # over phase before projecting onto the remaining square.
            tol=6e-10 if eps is None else 1.2e-6
            main=[exposure(d,f,sign) for sign in (1,-1)]
            stack=[(-1.,1.)]
            count=0
            while stack:
                lo,hi=stack.pop()
                center=(lo+hi)/2
                est=0. if lo<=0<=hi else min(lo*lo,hi*hi)
                if eps is not None and est>=cost-tol:continue
                count+=1
                assert count<20000,(mode,eps,lo,hi,cost,d)
                for loc in [d,round(center*128)/128]:
                    cuts=[]
                    for sign,(_,F),(_,x,_,target,_) in zip([1,-1],levels,main):
                        if loc!=d and abs(x)<.99999:
                            y=max(-1.,min(1.,x+(d-loc)*unit*30/45))
                            if abs(target-targets[0][0])>1e-9:
                                target+=(y-x)*targets[1][1]
                            x=y
                        _,_,amount=extreme(split(x),0.,0.,-sign,lo,hi)
                        cuts.append((amount*F,target))
                    lb=pair(*cuts,blank,eps)[0]
                    if lb+(0 if eps is None else est)>=cost-tol:break
                else:
                    assert hi-lo>1e-12,(cost,lo,hi,lb)
                    stack.extend([(lo,center),(center,hi)])
            return dict(value=cost,lower=cost-tol,phase_s=d*unit*60,flow_error=.04*f,
                        drift=.0045*z,capacity=A,marker=B)

        floor=calibrate(None)
        trials=[calibrate(e) if e>=floor['value'] else None for e in bands]
        # With unlocked flow the target intervals must overlap the accessible
        # flow interval and one another, at every scale and temperature.
        adaptive=max(exposure(0.,-1.,1)[0],exposure(0.,1.,-1)[0],
                     max(abs(targets[0][0]-targets[1][0]-s*targets[1][1])/2 for s in (-1.,1.)))
        output[mode]=dict(floor=floor,trials=trials,adaptive_floor=adaptive)
    return output
