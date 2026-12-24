"""Independent inversion by projecting out the common offset and bounding
all pairs of lower/upper flow constraints on pixel intervals."""
import math, itertools, heapq
import atlas_key,timing7
from bisect import bisect_right
from functools import lru_cache

SCANS=[(2,0,0,.010),(1.85,25,0,.001),(2.2,50,0,.0006),(2.15,33,12,.0006),(1.75,5,0,.010)]
MODES=('standard','ambient')
MOTIFS=['F','B','A','Q','H','BA']


def half(s):
    return .5*10**(-len(s.partition('.')[2]))


def setup(rows,record):
    op=rows['operating']
    col=rows['column']
    src=rows['correction']['mean_CO2_mmol_bed_cycle']
    raw=[record[k] for k in ('rate','si_capacity','t_ads','t_regen')]
    return dict(feed=float(col['CO2_pct'])/100,mass=float(col['mass_g']),flow=float(col['through_bed_sccm']),
                blank=float(src),blank_half=half(src),centers=list(map(float,raw)),half=list(map(half,raw)),
                eq=[float(record[k]) for k in ('u4','u15','u4w','u15w')],
                ambient=float(op['pressure_atm'])*float(op['flow_mL_min'])/float(col['through_bed_sccm']),
                temperatures=[273.15+float(x) for x in op['T_C'].split('-')])


def limits(data,band,hours,mode,scales=None,temp=None):
    mass=data['mass']
    r,q,a,b=data['centers']
    c=data['blank']/mass
    s=data['blank_half']/mass
    w=s+data['half'][1]*(scales[1] if scales else 1.)
    if mode=='standard':lo=hi=273.15;ratio=1.
    else:
        lo,hi=data['temperatures'] if temp is None else (temp,temp)
        ratio=data['ambient']
    fmin=.96*273.15*ratio/hi
    fmax=1.04*273.15*ratio/lo
    # Effective flow bounds are each a numerator over an axis, plus or
    # minus expansion times slope over the same axis.
    boxes=[(fmin,fmax,0,0),(c-s,c+s+.24/mass,1,1),(c+q-w,c+q+w+.24/mass,1,2),
           (q-band,q+band,1,3),(r*hours-band,r*hours+band,1,3),(q-w-s,q+w+s,2,3)]
    return boxes,(lo,hi,ratio)


def identities():
    for i in range(1,5):
        for group in itertools.combinations('BAQH',i):
            yield ''.join(group)


def functions(boxes,group):
    ids=[i for i,n in enumerate(MOTIFS) if i==0 or set(n)<=set(group)]
    return [(i,j) for i in ids for j in ids if i!=j]


def cost(axes,boxes,pairs):
    def demand(i,j):
        l,_,a,n=boxes[i]
        _,r,b,m=boxes[j]
        return (l*axes[m]-r*axes[n])/(a*axes[m]+b*axes[n])
    return max([(0.,None)]+[(demand(i,j),(i,j)) for i,j in pairs if demand(i,j)>0])


def fixed(axes,boxes):
    bad=[]
    for mask in identities():
        if any(set(x)<=set(mask) for x in bad):continue
        if cost(axes,boxes,functions(boxes,mask))[0]>1e-11:bad.append(mask)
    return bad,cost(axes,boxes,functions(boxes,'BAQH'))[0]


def signals(arms,feed,theta,D):
    cuts={-45.,45.}
    points=[]
    for arm,raw in zip(arms,atlas_key.channels(arms,feed)):
        k,dt,y,p,ref,h=arm
        seq=[l for l,r in atlas_key.crossings(raw,theta) if r-l>=D-1e-8]
        assert len(seq)==len(ref)
        group=[]
        for j,(x,w) in enumerate(zip(seq,h)):
            scale=(2*j/(len(seq)-1)-1)/(60*dt)
            end=(x+D)/(60*dt)
            start=end-w/dt
            group.append((start,end,scale))
            if scale:
                for t in [start,end]:
                    for pixel in range(int(t-45*abs(scale))+1,int(t+45*abs(scale))+1):
                        g=(pixel-t)/scale
                        if -45<g<45:cuts.add(g)
        points.append((abs(k),y,p,group))
    def measure(g):
        return [k*math.fsum(timing7.primitive(y,p,b+g*s)-timing7.primitive(y,p,a+g*s)
                            for a,b,s in group) for k,y,p,group in points]
    sections=[]
    cuts=sorted(cuts)
    x=measure(cuts[0])
    for l,r in zip(cuts,cuts[1:]):
        y=measure((l+r)/2)
        z=measure(r)
        cols=[(1.,0.,0.)]
        for a,b,c in zip(x,y,z):
            q=2*(a-2*b+c)
            cols.append((a,c-a-q,q))
        cols.append(tuple(v-u for u,v in zip(cols[1],cols[2])))
        sections.append((l,r,cols))
        x=z
    return sections


def axes_at(cols,x):
    return [a+x*(b+x*c) for a,b,c in cols]


def roots_bound(p,l,r):
    a,b,c=p
    values=[a+l*(b+c*l),a+r*(b+c*r)]
    if c and l<-.5*b/c<r:values.append(a-.25*b*b/c)
    return min(values),max(values)


def product(cols,boxes,pair,z):
    i,j=pair
    l,_,a,n=boxes[i]
    _,r,b,m=boxes[j]
    return tuple((l-a*z)*v-(r+b*z)*u for u,v in zip(cols[n],cols[m]))


def feasible(sections,boxes,mask):
    pairs=functions(boxes,mask)
    # Each inequality restricts u to a union of closed intervals. Intersect
    # all, retaining isolated points.
    for l,h,cols in sections:
        poly=[]
        for pair in pairs:
            p=product(cols,boxes,pair,0.)
            lower,upper=roots_bound(p,0,1)
            if lower>1e-14:break
            if upper>1e-14:poly.append(p)
        else:
            xs=[0.,1.]
            for a,b,c in poly:
                if not c:
                    if b:xs.append(-a/b)
                else:
                    d=math.sqrt(max(0.,b*b-4*a*c))
                    t=-.5*(b+math.copysign(d,b))
                    if t:xs.extend([t/c,a/t])
            for x in xs:
                if 0<=x<=1 and all(a+x*(b+x*c)<=1e-14 for a,b,c in poly):return True
    return False


def optimize(sections,boxes):
    pairs=functions(boxes,'BAQH')
    best,loc=math.inf,None
    # Interval pruning on cross-products at the incumbent. Explore both
    # subintervals until the global objective bracket is below 2e-10.
    for l,h,cols in sections:
        stack=[(0.,1.)]
        while stack:
            a,b=stack.pop()
            m=(a+b)*.5
            axes=axes_at(cols,m)
            z,pair=cost(axes,boxes,pairs)
            if z<best:
                best,loc=z,(l+(h-l)*m,axes)
                if best==0:return best,loc
            # The active pair at m proves a lower bound on this entire box.
            if roots_bound(product(cols,boxes,pair,best-1e-10),a,b)[0]>0:continue
            stack.extend([(a,m),(m,b)])
    return best,loc


def proof(sections,boxes,z):
    if z<=2e-7:return []
    pairs=functions(boxes,'BAQH')
    result=[]
    for l,h,cols in sections:
        def recurse(a,b):
            m=(a+b)/2
            pair=cost(axes_at(cols,m),boxes,pairs)[1]
            if roots_bound(product(cols,boxes,pair,z-2e-7),a,b)[0]<=0:
                recurse(a,m)
                recurse(m,b)
                return
            labels=[MOTIFS[i] for i in pair]
            if result and result[-1][2:]==labels:result[-1][1]=l+(h-l)*b
            else:result.append([l+(h-l)*a,l+(h-l)*b,*labels])
        recurse(0.,1.)
    return result


def derive(arms,rows,rec):
    data=setup(rows,rec)
    out={}
    for idx,(theta,d,pause,band) in enumerate(SCANS):
        sections=signals(arms,data['feed'],theta,d)
        hours=(math.fsum(arms[1][-1])/len(arms[1][-1])+data['centers'][3]+pause/60)/60
        out[str(idx+1)]={}
        for mode in MODES:
            boxes,(lo,hi,ratio)=limits(data,band,hours,mode)
            bad=[]
            for mask in identities():
                if any(set(x)<=set(mask) for x in bad):continue
                if not feasible(sections,boxes,mask):bad.append(mask)
            z,(g,axes)=optimize(sections,boxes)
            k=min((u+b*z)/axes[m] for _,u,b,m in boxes)
            dead=min(.24/data['mass'],*[k*axes[j]-boxes[j][0]+z for j in (1,2)])
            T=max(lo,273.15*ratio*.96/k)
            out[str(idx+1)][mode]=dict(conflicts=bad,relaxation=z,clock_s=g,temperature_K=T,
                           flow_error=k*T/(273.15*ratio)-1,dead_mmol=dead*data['mass'],
                           corrected=[k*axes[1]-dead,k*axes[2]-dead,k*axes[3]],exclusions=proof(sections,boxes,z))
    return out
