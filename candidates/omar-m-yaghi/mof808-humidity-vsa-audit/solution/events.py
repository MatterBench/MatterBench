"""Crossing tracks and the persistence diagram, from the calibrated pixel knots."""
import csv
from math import fsum,floor
from bisect import bisect_right
from collections import defaultdict

LO,HI,LIMIT=1.65,2.25,55.
R=.08205736608


def panels(folder,obs):
    col=obs['column']
    feed=float(col['CO2_pct'])/100
    flow=float(col['through_bed_sccm'])/(R*273.15*(1-feed))
    result=[]
    for arm in ('control','sample'):
        a=obs[arm+'_axes']
        def read(file,key):
            with (folder/file).open(encoding='ascii') as f:
                return sorted([r for r in csv.DictReader(f) if r['series']==a['series']],key=lambda p:int(p[key]))
        z=int(a['y_zero'])
        y=[(z-int(r['edge_y_px']))*int(a['outlet_tick_pct'])/(z-int(a['y_tick']))
            for r in read('outlet.csv','x_px')]
        dt=60*float(a['t_tick_min'])/(int(a['x_tick'])-int(a['x_zero']))
        h=[(z-float(r['center_y_px']))*60*float(a['marker_tick_min'])/(z-int(a['marker_tick_y']))
           for r in read('clocks.csv','cycle')]
        result.append((dt,y,h))
    return result,feed,flow,float(col['mass_g'])


def spans(y,dt,q):
    start=None
    out=[]
    for j,(l,r) in enumerate(zip(y,y[1:])):
        if l<q<=r:start=(j+(q-l)/(r-l))*dt
        if l>=q>r and start is not None:
            out.append((start,(j+(q-l)/(r-l))*dt))
            start=None
    return out


def tracks(panel):
    dt,y,h=panel
    refs=[s for s,t in spans(y,dt,2.)]
    assert len(refs)==len(h)
    out=[]
    for left,right in spans(y,dt,LO):
        # The data have separate lobes down to LO. Track the same lobe
        # over all higher thresholds for which it exists.
        a,b=int(left/dt)-1,int(right/dt)+2
        crop=y[a:b+1]
        upper=min(HI,max(crop))
        pts=[]
        for q in sorted({LO,upper}|{u for u in crop if LO<u<upper}):
            [(s,t)]=spans(crop,dt,q)
            s+=a*dt
            t+=a*dt
            idx=min(range(len(refs)),key=lambda k:abs(refs[k]-s))
            if pts:assert j==idx
            j=idx
            if len(pts)>=2:
                u,x,w=pts[-2]
                p,y0,z=pts[-1]
                f=(p-u)/(q-u)
                if max(abs(x+f*(s-x)-y0),abs(w+f*(t-s-w)-z))<1e-8:pts.pop()
            pts.append([q,s,t-s])
        out.append(dict(anchor=j+1,knots=pts))
    return out


def pair(track,q):
    knots=track['knots']
    for a,b in zip(knots,knots[1:]):
        if q<=b[0]+1e-12:
            u=(q-a[0])/(b[0]-a[0])
            return a[1]+u*(b[1]-a[1]),a[2]+u*(b[2]-a[2])
    raise ArithmeticError


def primitive(panel,feed,flow):
    dt,y,h=panel
    flux=[flow*(feed-t/100)/60 for t in y]
    acc=[0.]
    for a,b in zip(flux,flux[1:]):acc.append(acc[-1]+dt*(a+b)/2)
    def P(s):
        i=int(s/dt)
        v=s/dt-i
        return acc[i]+v*dt*(flux[i]+v*(flux[i+1]-flux[i])/2)
    return lambda s,j:P(s)-P(s-h[j-1])


def polynomial(lo,hi,values):
    a,b,c=values
    v=2*(a+c-2*b)
    w=c-a-v
    points=[(a,0.),(c,1.)]
    if v and 0<(s:=-w/(2*v))<1:points.append((a+s*(w+s*v),s))
    lower,upper=min(points),max(points)
    return [lo,hi,a,w,v,lower[0]-3e-11,upper[0]+3e-11],lower,upper


def solve(model):
    beds,feed,flow,mass=model
    curves=[tracks(bed) for bed in beds]
    integrals=[primitive(bed,feed,flow) for bed in beds]
    cuts={LO,HI}
    for (dt,y,h),bank in zip(beds,curves):
        for t in bank:
            width=h[t['anchor']-1]
            for (q,x,_),(r,z,_) in zip(t['knots'],t['knots'][1:]):
                cuts.update((q,r))
                for origin in (0.,width):
                    for i in range(floor((x-origin)/dt)+1,floor((z-origin)/dt)+1):
                        u=(i*dt+origin-x)/(z-x)
                        if 1e-9<u<1-1e-9:cuts.add(q+(r-q)*u)
    regions={}
    def unique(arr):
        out=[]
        for x in sorted(arr):
            if not out or x-out[-1]>1e-11:out.append(x)
        return out
    cuts=unique(cuts)
    for lo,hi in zip(cuts,cuts[1:]):
        lines=[(LIMIT,0.)]
        all_pulses=[]
        for arm,bank in enumerate(curves):
            for track in bank:
                if track['knots'][-1][0]<hi-1e-11:continue
                s,w=pair(track,lo)
                t,u=pair(track,hi)
                lines.append((w,u-w))
                all_pulses.append((arm,track['anchor'],s,t-s))
        split=[0.,1.]
        for i,(x,k) in enumerate(lines):
            if min(x,x+k)>LIMIT+1e-9:continue
            for y,z in lines[:i]:
                if abs(k-z)<1e-11:continue
                u=(y-x)/(k-z)
                if 0<u<1 and x+k*u<LIMIT+1e-9:split.append(u)
        points=unique(split)
        for l,r in zip(points,points[1:]):
            if (r-l)*(hi-lo)<1.e-11:continue
            mid=(l+r)/2
            levels=sorted([(0.,0.,0.)]+[(s+mid*t,s,t) for s,t in lines if s+mid*t<LIMIT]+[(LIMIT,LIMIT,0.)])
            for (left,x,v),(right,y,z) in zip(levels,levels[1:]):
                if right-left<1e-9:continue
                groups=[[[] for a in panel[2]] for panel in beds]
                for pulse,(w,k) in zip(all_pulses,lines[1:]):
                    if w+k*mid>=(left+right)*.5:
                        arm,j,s,t=pulse
                        groups[arm][j-1].append((s,t))
                exclude=tuple(tuple(i+1 for i,g in enumerate(family) if cond(len(g)))
                              for family in groups for cond in (lambda n:n==0,lambda n:n>1))
                keep=[[(i+1,b[0]) for i,b in enumerate(group) if len(b)==1] for group in groups]
                def at(u):
                    sums=[]
                    for fun,values in zip(integrals,keep):
                        sums.append(fsum(fun(s+u*t,j) for j,(s,t) in values)/len(values))
                    return (sums[1]-sums[0])/mass
                L,H=lo+l*(hi-lo),lo+r*(hi-lo)
                tile,mi,ma=polynomial(L,H,[at(a) for a in [l,mid,r]])
                def witness(p,sign):
                    q,k=p
                    a=l+(r-l)*k
                    return dict(theta=lo+a*(hi-lo),dwell_s=(x+y+(v+z)*a)/2,mean=q,outer=q+sign*5e-11)
                if exclude not in regions:
                    regions[exclude]=dict(excluded=list(map(list,exclude)),tiles=[],
                                          low=witness(mi,-1),high=witness(ma,1))
                region=regions[exclude]
                region['tiles'].append(tile)
                if mi[0]<region['low']['mean']:region['low']=witness(mi,-1)
                if ma[0]>region['high']['mean']:region['high']=witness(ma,1)
    return dict(control=curves[0],sample=curves[1],regions=list(regions.values()))
