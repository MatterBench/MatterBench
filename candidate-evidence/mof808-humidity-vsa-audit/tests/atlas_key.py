"""Independent signal atlas, via half-plane clipping and local derivatives."""
from math import fsum,floor
from bisect import bisect_right
from itertools import groupby
from collections import defaultdict
import timing7

BOTTOM,TOP,WAIT=1.65,2.25,55.


def channels(arms,feed):
    result=[]
    for k,dt,y,pr,e,h in arms:
        # Convert the two exact pixel scales into integer 1/1060 percentage units.
        a=[round((feed-s)*106000) for s in y]
        result.append((a,dt*60,[v*60 for v in h]))
    return result


def crossings(chan,theta):
    y,dt,h=chan
    level=theta*1060
    if abs(level-round(level))<1e-9:level=round(level)
    less=[v<level for v in y]
    cut=[]
    for i in range(len(y)-1):
        if less[i]!=less[i+1]:
            cut.append((i+(level-y[i])/(y[i+1]-y[i]))*dt)
    if not less[0]:cut=cut[1:]
    return list(zip(cut[::2],cut[1::2]))


def individual(chan):
    y,dt,h=chan
    original=[u for u,v in crossings(chan,2.)]
    assert len(original)==len(h)
    base=crossings(chan,BOTTOM)
    starts=[x for x,t in base]
    mid=[(u+v)/2 for u,v in zip(original,original[1:])]
    refs=[dict(anchor=bisect_right(mid,a)+1,knots=[]) for a,b in base]
    for level in sorted({BOTTOM,TOP}|{v/1060 for v in y if BOTTOM<v/1060<TOP}):
        last=-1
        for start,end in crossings(chan,level):
            idx=bisect_right(starts,start+1e-8)-1
            assert last<idx and start<=end<=base[idx][1]+1e-7
            r=refs[idx]
            assert r['anchor']==1+bisect_right(mid,start)
            r['knots'].append([level,start,end-start])
            last=idx
    # Remove collinear intermediate samples of both boundaries.
    for r in refs:
        pts=r['knots']
        short=[pts[0]]
        for (a,x,y),(b,m,n),(c,s,t) in zip(pts,pts[1:],pts[2:]):
            if max(abs(x+(s-x)*(b-a)/(c-a)-m),abs(y+(t-y)*(b-a)/(c-a)-n))>1e-8:
                short.append([b,m,n])
        r['knots']=short+[pts[-1]]
    return refs


def height(knots,x):
    j=bisect_right(knots,[x,float('inf')])
    j=min(len(knots)-1,max(1,j))
    a,p,r=knots[j-1]
    b,q,s=knots[j]
    return p+(q-p)*(x-a)/(b-a),r+(s-r)*(x-a)/(b-a)


def clip(poly,alpha,beta,sign):
    out=[]
    for (u,v),(x,y) in zip(poly[-1:]+poly[:-1],poly):
        l=sign*(alpha+beta*u-v)
        r=sign*(alpha+beta*x-y)
        if (l<0)!=(r<0):
            z=l/(l-r)
            out.append((u+z*(x-u),v+z*(y-v)))
        if r>=0:out.append((x,y))
    area=abs(fsum((x-u)*(v+y)/2 for (u,v),(x,y) in zip(out[-1:]+out[:-1],out)))
    return out if area>1e-9 else []


def classification(groups):
    missing=[]
    keep=[]
    for group in groups:
        missing.extend([tuple(j+1 for j,seq in enumerate(group) if not seq),
                        tuple(j+1 for j,seq in enumerate(group) if len(seq)>1)])
        keep.append([(j,p[0]) for j,p in enumerate(group) if len(p)==1])
    assert all(keep)
    return tuple(missing),keep


def atlas(arms,feed):
    raw=channels(arms,feed)
    tracks=[individual(chan) for chan in raw]
    bodies=[(j,t['anchor']-1,t['knots']) for j,bank in enumerate(tracks) for t in bank]
    values=sorted({q for i,j,k in bodies for q,x,y in k})
    results={}
    geometry=defaultdict(list)
    for l,h in zip(values,values[1:]):
        rows=[]
        for i,j,k in bodies:
            if h>k[-1][0]:continue
            p,s=height(k,l)
            q,t=height(k,h)
            rows.append((i,j,p,q-p,s,t-s))
        must=[r for r in rows if min(r[4],r[4]+r[5])>=WAIT]
        optional=[r for r in rows if min(r[4],r[4]+r[5])<WAIT]
        cells=[([(0.,0.),(1.,0.),(1.,WAIT),(0.,WAIT)],must)]
        for item in optional:
            new=[]
            for area,included in cells:
                for sign in [1,-1]:
                    poly=clip(area,*item[4:],sign)
                    if poly:new.append((poly,included+[item] if sign>0 else included))
            cells=new
        for area,members in cells:
            bins=[[[] for _ in a[-1]] for a in arms]
            for i,j,p,q,s,t in members:bins[i][j].append((p,q))
            sign,keep=classification(bins)
            polygon=[(l+(h-l)*a,b) for a,b in area]
            geometry[sign].append(polygon)
            left,right=min(area)[0],max(area)[0]
            cuts={left,right}
            coeffs=[]
            for arm,subset in zip(arms,keep):
                k,dt,y,pr,end,width=arm
                for j,(time,speed) in subset:
                    x,v=time/(60*dt),speed/(60*dt)
                    for norm,offset in ((1.,x),(-1.,x-width[j]/dt)):
                        assert v>0 and 0<offset and offset+v<len(y)-1
                        coeffs.append((norm*k*len(end)/len(subset),offset,v,y,pr))
                        for pixel in range(int(offset)+1,int(offset+v)+1):
                            b=(pixel-offset)/v
                            if left<b<right:cuts.add(b)
            reg=results.setdefault(sign,dict(excluded=list(map(list,sign)),tiles=[]))
            cuts=sorted(cuts)
            # Integrate the infinitesimal derivative exactly within each piece.
            for u,v in zip(cuts,cuts[1:]):
                if (h-l)*(v-u)<1e-11:continue
                A=B=C=0.
                for k,off,s,y,P in coeffs:
                    start=off+s*u
                    j=int(off+s*(u+v)/2)
                    slope=y[j+1]-y[j]
                    t=s*(v-u)
                    w=start-j
                    A+=k*(P[j]+w*(y[j]+w*slope*.5))
                    B+=k*t*(y[j]+w*slope)
                    C+=k*t*t*slope*.5
                a,b=l+u*(h-l),l+v*(h-l)
                candidates=[(A,0.),(A+B+C,1.)]
                if C and 0<(t:=-.5*B/C)<1:candidates.append((A+B*t+C*t*t,t))
                small,large=min(candidates),max(candidates)
                reg['tiles'].append([a,b,A,B,C,small[0]-5e-11,large[0]+5e-11])
                for name,(val,s),side in [('low',small,1),('high',large,-1)]:
                    if name in reg and side*(reg[name]['mean']-val)<=0:continue
                    theta=a+s*(b-a)
                    low,high=span(polygon,theta)
                    reg[name]=dict(theta=theta,dwell_s=(low+high)/2,mean=val,outer=val-side*1e-10)
    for r in results.values():r['tiles'].sort()
    return dict(control=tracks[0],sample=tracks[1],regions=list(results.values())),geometry


def span(poly,theta):
    d=[]
    for (l,y),(r,z) in zip(poly[-1:]+poly[:-1],poly):
        if abs(l-theta)<1e-11:d.append(y)
        if min(l,r)<theta<max(l,r):d.append(y+(z-y)*(theta-l)/(r-l))
    return min(d),max(d)
