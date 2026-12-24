"""Independent integration and certified global enclosures for the affine clock."""
from math import fsum
from bisect import bisect_right
import csv, heapq
from itertools import count


def read_clock(folder,rows,stretch=0.,stats=None):
    def fetch(name,series,key):
        with (folder/name).open(encoding='ascii') as f:
            return sorted([p for p in csv.DictReader(f) if p['series']==series],key=lambda p:int(p[key]))
    def scale(a):
        return float(a['t_tick_min'])/(int(a['x_tick'])-int(a['x_zero']))
    base=rows['column']
    setting=rows['operating']
    limit=min(scale(rows[r+'_axes']) for r in ['sample','control'])
    ratio=float(setting['flow_mL_min'])*float(setting['pressure_atm'])/float(base['through_bed_sccm'])
    feed=float(base['CO2_pct'])/100
    z=float(base['through_bed_sccm'])/(.08205736608*273.15*float(base['mass_g'])*(1-feed))
    events=[]
    for arm,sign in [('control',-1),('sample',1)]:
        a=rows[arm+'_axes']
        dx=scale(a)
        ratio_px=limit/dx
        origin=float(a['y_zero'])
        factor=float(a['outlet_tick_pct'])/(origin-float(a['y_tick']))/100
        tick=float(a['marker_tick_min'])/(origin-float(a['marker_tick_y']))
        trace=[factor*(origin-int(r['edge_y_px'])) for r in fetch('outlet.csv',a['series'],'x_px')]
        widths=[tick*(origin-float(r['center_y_px']))/dx for r in fetch('clocks.csv',a['series'],'cycle')]
        cut=float(rows[arm+'_schedule']['switch_CO2_pct'])/100
        end=[i+(cut-l)/(r-l) for i,(l,r) in enumerate(zip(trace,trace[1:])) if l<cut<=r]
        assert len(widths)==len(end)
        def val(p):
            j=int(p)
            return trace[j]+(p-j)*(trace[j+1]-trace[j])
        for j,(r,w) in enumerate(zip(end,widths)):
            left=r-w
            weight=sign*z/len(widths)
            if stats is not None:
                stats.setdefault(arm,[]).append(w*dx*(1+stretch))
                for point in [left,r]:
                    span=ratio_px+w/60
                    l,h=point-span,point+span
                    assert l>0 and h<len(trace)-1
                    candidates=[val(l),val(h)]+trace[int(l)+1:int(h)+1]
                    stats['slope']=stats.get('slope',0.)+min(weight*(feed-y) for y in candidates)*w*dx/2
            left-=w*stretch/2
            r+=w*stretch/2
            assert 0<left-ratio_px and r+ratio_px<len(trace)-1
            v=j/(len(widths)-1)
            knots={-1.,1.}
            for p in (left,r):
                knots.update((m-p)/ratio_px for m in range(int(p-ratio_px)+1,int(p+ratio_px)+1)
                             if abs(m-p)<ratio_px-1e-13)
            knots=sorted(knots)
            points=[left-ratio_px]+list(range(int(left-ratio_px)+1,int(r-ratio_px)+1))+[r-ratio_px]
            start=weight*dx*fsum((b-a)*(feed-val((a+b)/2)) for a,b in zip(points,points[1:]))
            deriv=[weight*limit*(val(left+t*ratio_px)-val(r+t*ratio_px)) for t in knots]
            seg=[]
            for i,(p,q) in enumerate(zip(knots,knots[1:])):
                k=(deriv[i+1]-deriv[i])/(q-p)
                seg.append((p,start,deriv[i],k))
                start+=(q-p)*(deriv[i]+deriv[i+1])/2
            events.append((1-v,v,knots[1:-1],seg))
    low,high=[float(t)+273.15 for t in setting['T_C'].split('-')]
    return events,60*limit,ratio,low,high


def evaluate(events,x,y,h=0.,direction=1):
    net=gx=gy=tail=0.
    for u,v,knots,seg in events:
        s=u*x+v*y
        j=bisect_right(knots,s)
        p,f,d,k=seg[j]
        t=s-p
        net+=f+t*(d+.5*t*k)
        gx+=u*(d+t*k)
        gy+=v*(d+t*k)
        if h:
            least=0.
            for idx in range(bisect_right(knots,s-h-1e-14),bisect_right(knots,s+h+1e-14)+1):
                least=min(least,direction*seg[idx][3])
            tail+=least
    return net,gx,gy,.5*h*h*tail


def certify(events,sign):
    """For either objective direction bound the Taylor remainder on each
    square using every traversed window curvature. The normalized per-cycle
    coordinate is a convex combination of the two endpoint coordinates.
    """
    heap=[]
    counter=count()
    best=(float('inf'),0.,0.)
    def place(x,y,h):
        nonlocal best
        q,gx,gy,tail=evaluate(events,x,y,h,sign)
        lower=sign*q-h*(abs(gx)+abs(gy))+tail
        best=min(best,(sign*q,x,y))
        if lower<=best[0]:
            heapq.heappush(heap,(lower,next(counter),x,y,h))
    place(0.,0.,1.)
    for x in (-1.,1.):
        for y in (-1.,1.):
            best=min(best,(sign*evaluate(events,x,y)[0],x,y))
    while heap and best[0]-heap[0][0]>3e-14:
        _,_,x,y,r=heapq.heappop(heap)
        h=r/2
        for xx in (x-h,x+h):
            for yy in (y-h,y+h):
                place(xx,yy,h)
    bound=min(best[0],heap[0][0]) if heap else best[0]
    # Polish a smooth interior optimum using the active quadratic.
    q,x,y=best
    if max(abs(x),abs(y))<1:
        _,fx,fy,_=evaluate(events,x,y)
        a=b=c=0.
        for u,v,knots,seg in events:
            k=seg[bisect_right(knots,u*x+v*y)][3]
            a+=u*u*k
            b+=u*v*k
            c+=v*v*k
        det=a*c-b*b
        if abs(det)>1e-22:
            s,t=x-(c*fx-b*fy)/det,y-(a*fy-b*fx)/det
            if max(abs(s),abs(t))<=1:
                best=min(best,(sign*evaluate(events,s,t)[0],s,t))
    q,x,y=best
    return sign*q,x,y,sign*(bound-8e-14)


def derived(parameters):
    events,unit,ratio,cold,warm=parameters
    output={'standard':{},'ambient':{}}
    for side,sign,temp in [('min',1,warm),('max',-1,cold)]:
        q,x,y,bound=certify(events,sign)
        for mode,T,factor in [('standard',273.15,1.),('ambient',temp,ratio*273.15/temp)]:
            output[mode][side]=dict(first_s=x*unit,last_s=y*unit,temperature_K=T,
                net_mmolg=q*factor,bound_mmolg=bound*factor)
    return output
