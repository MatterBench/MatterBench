"""Pixel-domain reduction. All lengths for integration are in minutes."""
import csv,math,heapq
from bisect import bisect_right
from functools import lru_cache
from itertools import product


def read(folder,rows):
    def get(file,axis,key):
        with (folder/file).open(encoding='ascii') as f:
            return sorted([p for p in csv.DictReader(f) if p['series']==axis['series']],key=lambda p:int(p[key]))
    base=rows['column']
    f=float(base['CO2_pct'])/100
    coeff=float(base['through_bed_sccm'])/(.08205736608*273.15*float(base['mass_g'])*(1-f))
    arms=[]
    for role,s in [('control',-1),('sample',1)]:
        a=rows[role+'_axes']
        step=float(a['t_tick_min'])/(int(a['x_tick'])-int(a['x_zero']))
        origin=float(a['y_zero'])
        slope=float(a['outlet_tick_pct'])/(origin-float(a['y_tick']))/100
        height=float(a['marker_tick_min'])/(origin-float(a['marker_tick_y']))
        widths=[(origin-float(p['center_y_px']))*height for p in get('clocks.csv',a,'cycle')]
        y=[f-(origin-float(p['edge_y_px']))*slope for p in get('outlet.csv',a,'x_px')]
        cut=f-float(rows[role+'_schedule']['switch_CO2_pct'])/100
        end=[i+(l-cut)/(l-r) for i,(l,r) in enumerate(zip(y,y[1:])) if l>cut>=r]
        assert len(end)==len(widths)
        prefix=[0.]
        for a,b in zip(y,y[1:]):prefix.append(prefix[-1]+(a+b)/2)
        arms.append((s*coeff*step/len(end),step,y,prefix,end,widths))
    return arms


def primitive(y,p,t):
    i=int(t)
    d=t-i
    return p[i]+d*(y[i]+d*(y[i+1]-y[i])/2)


def direct(arms,a,b,tau=0.):
    result=[]
    for k,step,y,p,end,width in arms:
        for j,(r,w) in enumerate(zip(end,width)):
            v=j/(len(end)-1)
            offset=((1-v)*a+v*b)/60+(43+4*v)*tau
            l=r+(offset-w*(1+tau/2))/step
            h=r+(offset+w*tau/2)/step
            assert 0<l<h<len(y)-1
            result.append(k*(primitive(y,p,h)-primitive(y,p,l)))
    return math.fsum(result)


def line(arms,phase,phase_slope,tau,tau_slope,lo=-1.,hi=1.):
    """Break an affine line through (phase in minutes, fractional scale)
    into univariate quadratics. Build independent global-power coefficients
    from the antiderivative on each pixel. Jump terms telescope."""
    jumps=[]
    A=B=C=0.
    for k,step,y,p,end,width in arms:
        for j,(r,w) in enumerate(zip(end,width)):
            age=43+4*j/(len(end)-1)
            for side in (-1,1):
                duration=age+side*w/2
                z=r+(phase+duration*tau-(w if side<0 else 0))/step
                h=(phase_slope+duration*tau_slope)/step
                l,u=sorted([z+lo*h,z+hi*h])
                assert 0<l and u<len(y)-1
                a,b=int(l),int(u)
                if h<0:a,b=b,a
                prev=None
                direction=1 if h>=0 else -1
                for i in range(a,b+direction,direction):
                    m=side*k*(y[i+1]-y[i])/2
                    q=side*k*y[i]
                    d=z-i
                    v=(m*h*h,(q+2*m*d)*h,side*k*p[i]+d*(q+m*d))
                    if prev is None:
                        A+=v[0]
                        B+=v[1]
                        C+=v[2]
                    else:
                        point=(i+(direction<0)-z)/h
                        jumps.append((point,v[0]-prev[0],v[1]-prev[1],v[2]-prev[2]))
                    prev=v
    output=[]
    for t,a,b,c in sorted(jumps)+[(hi,0.,0.,0.)]:
        t=min(t,hi)
        if t>lo:
            output.append((lo,t,A,B,C))
            lo=t
        A+=a
        B+=b
        C+=c
    return output


def turns(arms):
    pieces=line(arms,0.,1/60,0.,0.,-45.,90.)
    result=[]
    for l,h,a,b,c in pieces:
        if a and l<-b/(2*a)<h:
            s=-b/(2*a)
            result.append(dict(shift_s=s,mean=direct(arms,s,s),kind='max' if a<0 else 'min'))
    return result


def lag(arms):
    # Lower curvature bounds on each coordinate imply a bilinear interpolation
    # error bound, including rectangles crossing interpolation knots.
    sides={}
    for sign in (1,-1):
        out=[0.,0.]
        for k,step,y,p,end,width in arms:
            for j,(r,w) in enumerate(zip(end,width)):
                v=j/(len(end)-1)
                for t,s in ((r,1),(r-w/step,-1)):
                    m=min(0.,min(sign*s*k*(y[i+1]-y[i])/(60*step)**2
                             for i in range(int(t-.75/step),int(t+1.5/step)+1)))
                    out[0]+=m*(1-v)**2
                    out[1]+=m*v*v
        sides[sign]=out
    @lru_cache(None)
    def sample(a,b):return direct(arms,a,b)
    def enclose(x,y,sign):
        queue=[]
        best=(float('inf'),0.,0.)
        K=sum(sides[sign])/8
        def visit(x,y,side):
            nonlocal best
            local=min((sign*sample(a,b),a,b) for a,b in product((x,x+side),(y,y+side)))
            best=min(local,best)
            lower=local[0]+K*side*side
            if lower<best[0]:heapq.heappush(queue,(lower,x,y,side))
        visit(x,y,45.)
        while queue and queue[0][0]<best[0]-2e-11:
            _,x,y,s=heapq.heappop(queue)
            for u,v in product((x,x+s/2),(y,y+s/2)):visit(u,v,s/2)
        q,x,y=best
        return dict(first_s=x,last_s=y,mean=sign*q,outer=sign*(q-2.1e-11))
    return dict(cells=[{'min':enclose(a,b,1),'max':enclose(a,b,-1)}
                       for a,b in product((-45.,0.,45.),repeat=2)],
                turns=turns(arms))
