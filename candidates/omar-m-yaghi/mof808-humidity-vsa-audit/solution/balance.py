"""Robust reconciliation over a single shared physical record."""
from math import inf
from itertools import product
NAMES=('rate','si_capacity','t_ads','t_regen')
BANDS=(.010,.0084,.008,.002,.0015)


def solve(data,drift,mean_time):
    c=[float(data[k]) for k in NAMES]
    h=[.5*10**(-len(data[k].partition('.')[2])) for k in NAMES]
    r0,q0,a0,b0=c
    hr,hq,ha,hb=h
    (rl,rh),(ql,qh),(al,ah),(bl,bh)=[(x-d,x+d) for x,d in zip(c,h)]

    def one(L,H,pause):
        clock=mean_time+pause
        def interval(tol):
            # s=60/r. Project out the adsorption duration and then
            # regeneration. Every comparison left is affine in s.
            lo,hi=H-tol,L+tol
            ql0,qh0=max(ql,lo),min(qh,hi)
            if lo>hi or ql0>qh0:
                return None
            s0,s1=60/rh,60/rl
            lower=[(0,bl),(lo,-clock),(ql0,-pause-ah)]
            upper=[(0,bh),(hi,-clock),(qh0,-pause-al)]
            for (p,v),(q,w) in product(lower,upper):
                if p>q:s1=min(s1,(w-v)/(p-q))
                elif p<q:s0=max(s0,(w-v)/(p-q))
                elif v>w:return None
            return (s0,s1) if s0<=s1 else None

        if interval(1.) is None:
            return dict(floor_mmolg=None,trials=[None]*len(BANDS))
        left,right=0.,1.
        for _ in range(65):
            mid=(left+right)/2
            if interval(mid) is None:
                left=mid
            else:
                right=mid
        def optimum(tol):
            span=interval(tol)
            if not span:
                return None
            def profile(s):
                r=60/s
                W=(s*hq)**2
                target=s*q0-pause
                lower=max(bl,s*(H-tol)-clock)
                upper=min(bh,s*(L+tol)-clock)
                t0=s*max(ql,H-tol)-pause
                t1=s*min(qh,L+tol)-pause
                def clip(x,a,b):
                    return max(a,min(x,b))
                def score(a,b):
                    q=(a+b+pause)/s
                    pt=(r,q,a,b)
                    return sum(((x-y)/d)**2 for x,y,d in zip(pt,c,h)),pt
                # Either free or on one of the six potential faces.
                points=[]
                w=(target-a0-b0)/(W+ha**2+hb**2)
                a,b=a0+ha**2*w,b0+hb**2*w
                if al<=a<=ah and lower<=b<=upper and t0<=a+b<=t1:
                    points.append(score(a,b))
                for a in (al,ah):
                    l,u=max(lower,t0-a),min(upper,t1-a)
                    if l<=u+1e-12:
                        points.append(score(a,clip((W*b0+hb**2*(target-a))/(W+hb**2),l,u)))
                for b in (lower,upper):
                    l,u=max(al,t0-b),min(ah,t1-b)
                    if l<=u+1e-12:
                        points.append(score(clip((W*a0+ha**2*(target-b))/(W+ha**2),l,u),b))
                for t in (t0,t1):
                    l,u=max(al,t-upper),min(ah,t-lower)
                    if l<=u+1e-12:
                        a=clip(a0+(t-a0-b0)*ha**2/(ha**2+hb**2),l,u)
                        points.append(score(a,t-a))
                return min(points)
            a,b=span
            for _ in range(80):
                l,u=(2*a+b)/3,(a+2*b)/3
                if profile(l)[0]<profile(u)[0]:b=u
                else:a=l
            cost,point=min(map(profile,(*span,(a+b)/2)))
            r,q,ads,regen=point
            def worst(x):return max(abs(L-x),abs(H-x))
            return dict(min_cost=cost,witness=dict(zip(NAMES,point)),capacity_gap_mmolg=worst(q),
                        rate_gap_mmolg=worst((clock+regen)*r/60))
        return dict(floor_mmolg=right,trials=list(map(optimum,BANDS)))
    return {mode+suffix:one(p['min']['net_mmolg'],p['max']['net_mmolg'],delay)
            for mode,p in drift.items() for suffix,delay in [('',0.),('_delay',.2)]}
