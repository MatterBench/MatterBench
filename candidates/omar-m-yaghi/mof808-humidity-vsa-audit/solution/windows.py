"""Global registration with five shared offsets and marker clock dilation."""
from itertools import combinations,product
from bisect import bisect_right
from math import fsum
from traces import panel,R
from calibrate import dot

TIMES=(-1/30,0.,1/30)


def linear(M,rhs):
    a=[list(row)+[v] for row,v in zip(M,rhs)]
    n=len(a)
    for j in range(n):
        i=max(range(j,n),key=lambda k:abs(a[k][j]))
        if abs(a[i][j])<1e-12:return None
        a[i],a[j]=a[j],a[i]
        for k in range(j+1,n):
            if a[k][j]:
                f=a[k][j]/a[j][j]
                for m in range(j+1,n+1):a[k][m]-=f*a[j][m]
    x=[0.]*n
    for j in reversed(range(n)):
        x[j]=(a[j][-1]-dot(a[j][j+1:n],x[j+1:]))/a[j][j]
    return x


def polytope():
    rows=[]
    for weights,h in [([1],1.),([-1,1],.65),([1,-2,1],.55)]:
        for k in range(6-len(weights)):
            a=[0]*k+weights+[0]*(5-len(weights)-k)
            rows.append((a,h))
    pts=set()
    for ix in combinations(rows,5):
        A,b=zip(*ix)
        for s in product((-1,1),repeat=5):
            x=linear(A,[v*w for v,w in zip(b,s)])
            if x is None:break
            if all(abs(dot(a,x))<=h+1e-11 for a,h in rows):
                pts.add(tuple(round(t,13) for t in x))
    return sorted(pts),[([k*d for d in a],h) for a,h in rows for k in [-1,1]]


def minimize_model(H,g,x,planes):
    # Recurse on a boundary if its half-space excludes the prior minimum.
    rhs=[dot(row,x)-v for row,v in zip(H,g)]
    def solve(fixed,remaining):
        u=len(fixed)
        lhs=[row+[a[j] for a,h in fixed] for j,row in enumerate(H)]
        lhs.extend(a+[0]*u for a,h in fixed)
        ans=linear(lhs,rhs+[h for a,h in fixed])
        if ans is None:return
        p=ans[:5]
        for j,(a,h) in enumerate(remaining):
            if dot(a,p)>h+1e-11:
                p=solve(fixed+[(a,h)],remaining[:j])
                if p is None:return
        return p
    return solve([],planes)


def solve(folder,obs,row):
    verts,bounds=polytope()
    panels=[panel(folder,obs[k+'_axes'],float(obs[k+'_schedule']['switch_CO2_pct'])/100,k,[],True)
            for k in ('control','sample')]
    W=min(p[4] for p in panels)
    bed=obs['column']
    op=obs['operating']
    mass=float(bed['mass_g'])
    feed=float(bed['CO2_pct'])/100
    flow=float(bed['through_bed_sccm'])/(R*273.15*(1-feed))
    tratio=float(op['flow_mL_min'])*float(op['pressure_atm'])/float(bed['through_bed_sccm'])
    cold,warm=[float(x)+273.15 for x in op['T_C'].split('-')]
    b=float(row['t_regen'])
    out=[]
    for tau in TIMES:
        windows=[]
        durations=[]
        lower=[[0.]*5 for i in range(5)]
        slope=0.
        for n,(t,c,h,e,step,con,area) in enumerate(panels):
            durations.append([v*(1+tau) for v in h])
            weight=(2*n-1)*flow/(mass*len(e))
            for j,(end,width) in enumerate(zip(e,h)):
                l=end-width*(1+tau/2)
                r=end+width*tau/2
                a=[max(0.,1-abs(i-4*j/(len(e)-1))) for i in range(5)]
                windows.append((a,l,r,n,t,c,con,area,weight))
                for x in (end-width,end):
                    L,U=x-W-width/60,x+W+width/60
                    levels=[con(L),con(U)]+c[bisect_right(t,L):bisect_right(t,U)]
                    slope+=min(weight*(feed-y) for y in levels)*width/2
                def slopes(x):
                    i=bisect_right(t,x-W)
                    k=bisect_right(t,x+W)
                    return [weight*W**2*(c[q]-c[q-1])/(t[q]-t[q-1]) for q in range(i,k+1)]
                k=min(slopes(l))-max(slopes(r))
                for i in range(5):
                    for j in range(5):lower[i][j]+=k*a[i]*a[j]
        for j in range(5):
            assert lower[j][j]>1e-10
            for i in range(j+1,5):
                z=lower[i][j]/lower[j][j]
                for m in range(j+1,5):lower[i][m]-=z*lower[j][m]
        def gradient(x):
            g=[0.]*5
            H=[[0.]*5 for _ in range(5)]
            for a,l,r,n,t,c,con,area,w in windows:
                d=W*dot(a,x)
                def m(u):
                    i=bisect_right(t,u+d)
                    return (c[i]-c[i-1])/(t[i]-t[i-1])
                first=w*W*(con(l+d)-con(r+d))*1e6
                second=w*W**2*(m(l)-m(r))*1e6
                for i,ai in enumerate(a):
                    if ai:
                        g[i]+=ai*first
                        for j,aj in enumerate(a):H[i][j]+=second*ai*aj
            return H,g
        def evaluate(x):
            sets=[[],[]]
            for a,l,r,n,t,c,con,area,w in windows:
                d=W*dot(a,x)
                sets[n].append(flow*area(l+d,r+d,feed))
            blank,sample=sets
            bg=fsum(blank)/len(blank)
            net=[(s-bg)/mass for s in sample]
            return fsum(net)/len(net),blank,net
        x=[0.]*5
        for _ in range(40):
            H,g=gradient(x)
            gap=dot(g,x)-min(dot(g,v) for v in verts)
            if gap<1e-7:break
            x=minimize_model(H,g,x,bounds)
        assert gap<1e-6
        # Compare vertex values with a primitive of the linear signal.
        tables=[]
        for t,c,*_ in panels:
            F=[0.]
            for i in range(1,len(t)):F.append(F[-1]+(t[i]-t[i-1])*(c[i]+c[i-1])/2)
            tables.append(F)
        def value(pt):
            z=[]
            for a,l,r,n,t,c,con,_,w in windows:
                d=W*dot(a,pt)
                def primitive(x):
                    i=bisect_right(t,x)-1
                    return tables[n][i]+.5*(x-t[i])*(c[i]+con(x))
                z.append(w*((r-l)*feed-primitive(r+d)+primitive(l+d)))
            return fsum(z)
        y=max(verts,key=value)
        total=fsum(durations[1])+b*len(durations[1])
        item=dict(control_minutes=durations[0],sample_minutes=durations[1],elapsed_min=total)
        for side,p,s,T in [('min',x,-1,warm),('max',y,1,cold)]:
            val,blank,net=evaluate(p)
            amounts=[val,val*tratio*273.15/T]
            item[side]=dict(offsets_s=[v*W*60 for v in p],control_mmol_bed=blank,net_mmolg=net,
                means=amounts,outer=[v+s*6e-12 for v in amounts],
                rates=[60*len(net)*q/total for q in amounts])
        out.append(item)
    marker=fsum(panels[1][2])/len(panels[1][2])
    assert slope*(marker*(1+TIMES[0])+b)>out[-1]['max']['means'][0]*marker
    assert slope*.985*min(1.,tratio*273.15/warm)>1.05*float(row['rate'])*marker/60
    return dict(slices=out)
