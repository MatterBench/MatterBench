"""Adaptive rectangle bounds for the extended phase sensitivity."""
from bisect import bisect_right
from math import fsum
from heapq import heappush,heappop
from traces import panel,R


def setup(records,rows):
    f=float(rows['column']['CO2_pct'])/100
    m=float(rows['column']['mass_g'])
    k=float(rows['column']['through_bed_sccm'])/(R*273.15*m*(1-f))
    beds=[]
    for name,sign in [('sample',1),('control',-1)]:
        level=float(rows[name+'_schedule']['switch_CO2_pct'])/100
        t,c,h,e,dt,val,integ=panel(records,rows[name+'_axes'],level,name,[],True)
        beds.append((sign*k/len(h),t,c,h,e,dt,val,integ))
    return f,beds


def jets(inputs):
    f,beds=inputs
    out=[]
    for k,t,c,h,e,dt,val,integ in beds:
        for i,(end,width) in enumerate(zip(e,h)):
            start=end-width
            knots=sorted({-45.,90.}|{60*(u-z) for z in (start,end)
                       for u in t[bisect_right(t,z-.75):bisect_right(t,z+1.5)]
                       if -45.<60*(u-z)<90.})
            q=k*integ(start-.75,end-.75,f)
            slopes=[k/60*(val(start+x/60)-val(end+x/60)) for x in knots]
            pieces=[]
            for l,r,a,b in zip(knots,knots[1:],slopes,slopes[1:]):
                pieces.append((l,q,a,(b-a)/(r-l)))
                q+=(r-l)*(a+b)/2
            v=i/(len(h)-1)
            out.append((1-v,v,knots[1:-1],pieces))
    return out


def box(events,x,y,r,s,direction):
    # For each moving-window contribution integrate a lower bound on
    # signed curvature over the whole image of the search rectangle.
    Q=A=B=rest=0.
    for u,v,cuts,pieces in events:
        z=u*x+v*y
        h=u*r+v*s
        a,q,d,m=pieces[bisect_right(cuts,z)]
        w=z-a
        Q+=q+w*(d+m*w/2)
        A+=u*(d+w*m)
        B+=v*(d+w*m)
        least=0.
        for j in range(bisect_right(cuts,z-h-1e-12),bisect_right(cuts,z+h+1e-12)+1):
            least=min(least,direction*pieces[j][3])
        rest+=h*h*least/2
    return direction*Q, direction*Q-abs(A)*r-abs(B)*s+rest


def optimize(events,L,H,U,V,sign):
    heap=[]
    best=(float('inf'),0.,0.)
    def add(x,y,a,b):
        nonlocal best
        q,lo=box(events,x,y,a,b,sign)
        best=min(best,(q,x,y))
        if lo<=best[0] and a+b:heappush(heap,(lo,x,y,a,b))
    for x in L,H:
        for y in U,V:add(x,y,0.,0.)
    add((L+H)/2,(U+V)/2,(H-L)/2,(V-U)/2)
    while heap and heap[0][0]<best[0]-5e-11:
        _,x,y,a,b=heappop(heap)
        if a>=b:
            for p in [x-a/2,x+a/2]:add(p,y,a/2,b)
        else:
            for p in [y-b/2,y+b/2]:add(x,p,a,b/2)
    lo=min(best[0],heap[0][0]) if heap else best[0]
    q,x,y=best
    return dict(first_s=x,last_s=y,mean=sign*q,outer=sign*(lo-3e-12))


def solve(inputs):
    events=jets(inputs)
    cells=[]
    for a in (-45.,0.,45.):
        for b in (-45.,0.,45.):
            cells.append({label:optimize(events,a,a+45,b,b+45,side)
                          for label,side in [('min',1),('max',-1)]})
    # Constant-lag slice. Interior extrema of the derivative occur at knots.
    xs=sorted({-45.,90.}|{t for _,_,cuts,_ in events for t in cuts})
    def derivative(s):
        ds=0.
        for _,_,cuts,p in events:
            a,q,d,m=p[bisect_right(cuts,s)]
            ds+=d+(s-a)*m
        return ds
    vals=list(map(derivative,xs))
    stat=[]
    for l,h,a,b in zip(xs,xs[1:],vals,vals[1:]):
        if a*b<0:
            s=l+(h-l)*a/(a-b)
            stat.append(dict(shift_s=s,mean=box(events,s,s,0.,0.,1)[0],
                             kind='min' if a<0 else 'max'))
    return dict(cells=cells,turns=stat)
