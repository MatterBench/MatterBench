"""Common three-control registration, using calibrated readings in minutes."""
from traces import panel, R
from math import fsum
from itertools import product
from bisect import bisect_right


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def read(folder,obs):
    bed=obs['column']
    op=obs['operating']
    f=float(bed['CO2_pct'])/100
    gas=float(bed['through_bed_sccm'])/(R*273.15*(1-f))
    m=float(bed['mass_g'])
    panels=[panel(folder,obs[k+'_axes'],float(obs[k+'_schedule']['switch_CO2_pct'])/100,k,[],True)
            for k in ('control','sample')]
    scale=min(data[4] for data in panels)
    data=[]
    for n,(t,c,h,e,step,con,area) in enumerate(panels):
        for j,(end,dur) in enumerate(zip(e,h)):
            v=2*j/(len(e)-1)
            a=[max(0.,1-v),1-abs(1-v),max(0.,v-1)]
            data.append((n,t,c,con,area,end-dur,end,a,(2*n-1)*gas/(m*len(e))))
    # Independent curvature certificate using the calibrated time column.
    # Even allowing the two window ends to hit their worst slopes
    # independently, the sum of the lower quadratic forms stays positive.
    H=[[0.]*3 for _ in range(3)]
    for _,t,c,_,_,l,r,a,w in data:
        def slopes(v):
            j=bisect_right(t,v-scale)-1
            k=bisect_right(t,v+scale)
            return [w*scale**2*(c[i+1]-c[i])/(t[i+1]-t[i]) for i in range(j,k)]
        least=min(slopes(l))-max(slopes(r))
        for i,j in product(range(3),repeat=2):
            H[i][j]+=least*a[i]*a[j]
    assert min(2*r[i]-sum(map(abs,r)) for i,r in enumerate(H))>1e-9
    ratio=float(op['flow_mL_min'])*float(op['pressure_atm'])/float(bed['through_bed_sccm'])
    temp=[float(x)+273.15 for x in op['T_C'].split('-')]

    def integrate(p,T,ambient):
        factor=(ratio*273.15/T if ambient else 1.)*gas
        arrays=([],[])
        for n,t,c,con,area,l,r,a,w in data:
            d=scale*dot(p,a)
            arrays[n].append(factor*area(l+d,r+d,f))
        return arrays

    def diff(p):
        grad=[0.]*3
        hess=[[0.]*3 for i in grad]
        for n,t,c,con,area,l,r,a,w in data:
            d=scale*dot(p,a)
            def slope(x):
                i=bisect_right(t,x)
                return (c[i]-c[i-1])/(t[i]-t[i-1])
            u=w*scale*(con(l+d)-con(r+d))
            b=w*scale**2*(slope(l+d)-slope(r+d))
            for i in range(3):
                grad[i]+=u*a[i]
                for j in range(3):
                    hess[i][j]+=b*a[i]*a[j]
        return grad,hess

    return scale*60,temp,integrate,diff,m


def extremum(diff,cap):
    # Minimize the current second-order model. At a fixed middle control,
    # the two outside coordinates minimize independently, by clipping their
    # stationary points. Solve the profiled piecewise quadratic in the middle.
    p=[0.]*3
    for iteration in range(30):
        grad,H=diff(p)
        g=[v-dot(h,p) for v,h in zip(grad,H)]
        def limits(y):
            return max(-1.,y-cap),min(1.,y+cap)
        def endpoint(i,y):
            l,u=limits(y)
            return max(l,min(u,-(g[i]+H[i][1]*y)/H[i][i]))
        cuts={-1.,1.,1-cap,cap-1}
        for i in [0,2]:
            for m,b in [(0.,-1.),(0.,1.),(1.,cap),(1.,-cap)]:
                d=H[i][1]+m*H[i][i]
                if d:
                    y=-(g[i]+b*H[i][i])/d
                    if abs(y)<1:cuts.add(y)
        ys=sorted(cuts)
        def val(y):
            return [endpoint(0,y),y,endpoint(2,y)]
        def cost(v):
            return dot(g,v)+sum(w*dot(h,v) for w,h in zip(v,H))/2
        for l,u in zip(ys,ys[1:]):
            s=val(l)
            dv=[v-w for v,w in zip(val(u),s)]
            dd=sum(w*dot(h,dv) for w,h in zip(dv,H))
            dg=dot(dv,[x+dot(h,s) for h,x in zip(H,g)])
            if dd>0 and -dd<dg<0:cuts.add(l-(u-l)*dg/dd)
        new=min(map(val,cuts),key=cost)
        if max(abs(v-w) for v,w in zip(p,new))<2e-10:break
        p=new
    corners=[[x,y,z] for y in [-1.,1.,1-cap,cap-1] for x,z in product(limits(y),repeat=2)]
    grad,_=diff(new)
    loss=dot(grad,new)-min(dot(grad,x) for x in corners)
    assert loss<1e-12
    return new,corners


def solve(folder,obs):
    sec,T,integrate,diff,mass=read(folder,obs)
    def mean(p):
        b,s=integrate(p,273.15,False)
        return (fsum(s)/len(s)-fsum(b)/len(b))/mass
    result={}
    vectors={}
    for name,cap in [('flex',1.25),('tight',.5)]:
        low,corners=extremum(diff,cap)
        high=max(corners,key=mean)
        result[name]={}
        for mode in ['standard','ambient']:
            result[name][mode]={}
            for side,pt,temp,d in [('min',low,T[1],-1),('max',high,T[0],1)]:
                if mode=='standard':temp=273.15
                b,s=integrate(pt,temp,mode=='ambient')
                q=(fsum(s)/len(s)-fsum(b)/len(b))/mass
                if name=='flex':vectors[mode,side]=(b,s)
                result[name][mode][side]=dict(first_s=sec*pt[0],middle_s=sec*pt[1],last_s=sec*pt[2],
                    temperature_K=temp,net_mmolg=q,bound_mmolg=q+d*8e-12)
    return result,vectors
