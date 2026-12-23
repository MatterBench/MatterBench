"""Continuous common clock registration via a planar arrangement of quadratics."""
import csv
from math import fsum
from itertools import product


def register(folder,obs,base):
    def table(file,k,by):
        with (folder/file).open(encoding='utf8') as fh:
            return sorted([r for r in csv.DictReader(fh) if r['series']==k],key=lambda r:int(r[by]))
    op,bed=obs['operating'],obs['column']
    dt=lambda a:float(a['t_tick_min'])/(float(a['x_tick'])-float(a['x_zero']))
    unit=min(dt(obs[r+'_axes']) for r in ('sample','control'))
    factor=float(bed['through_bed_sccm'])/(.08205736608*273.15*(1-float(bed['CO2_pct'])/100)*float(bed['mass_g']))
    # Coefficients of the quadratic on the negative side of every hinge.
    # Polynomial stores x^2, xy, y^2, x, y, constant in that order.
    poly=[0.]*6
    lines=[]
    for role,sign in [('sample',1),('control',-1)]:
        axes=obs[role+'_axes']
        series=axes['series']
        arr=table('outlet.csv',series,'x_px')
        marks=table('clocks.csv',series,'cycle')
        c=[float(r['outlet_CO2_pct'])/100 for r in arr]
        durations=[float(r['ads_min']) for r in marks]
        level=float(obs[role+'_schedule']['switch_CO2_pct'])/100
        ends=[i+(level-a)/(b-a) for i,(a,b) in enumerate(zip(c,c[1:])) if a<level<=b]
        n=len(ends)
        assert n==len(durations)
        for j,(end,h) in enumerate(zip(ends,durations)):
            v=j/(n-1)
            u=1-v
            # Differentiating a translated integral gives the difference
            # of its boundary readings. Represent each by linear hinges.
            width=dt(axes)
            step=unit/width
            for p,direction in ((end-h/width,1),(end,-1)):
                scale=sign*direction*factor*unit/n
                k=int(p-step)
                a=scale*(c[k+1]-c[k])*step
                b=scale*c[k]+a*(p-k)/step
                for i,val in enumerate([.5*a*u*u,a*u*v,.5*a*v*v,b*u,b*v]):
                    poly[i]+=val
                for m in range(k+1,int(p+step)+1):
                    cut=(m-p)/step
                    delta=.5*scale*step*(c[m+1]-2*c[m]+c[m-1])
                    if abs(delta)>1e-21:
                        lines.append((u,v,cut,delta))
    poly[5]=base-fsum(d*max(-t,0.)**2 for u,v,t,d in lines)
    # Every cut subdivides convex cells. Update only the positive half.
    cells=[([(-1.,-1.),(1.,-1.),(1.,1.),(-1.,1.)],poly)]
    for u,v,t,d in lines:
        term=[d*q for q in (u*u,2*u*v,v*v,-2*t*u,-2*t*v,t*t)]
        next_cells=[]
        for vertices,coef in cells:
            signs=[u*x+v*y-t for x,y in vertices]
            if max(signs)<=1e-14:
                next_cells.append((vertices,coef))
                continue
            add=[a+b for a,b in zip(coef,term)]
            if min(signs)>=-1e-14:
                next_cells.append((vertices,add))
                continue
            pos,neg=[],[]
            for i,q in enumerate(vertices):
                p=vertices[i-1]
                l,r=signs[i-1],signs[i]
                if l*r<0:
                    z=l/(l-r)
                    inter=(p[0]+z*(q[0]-p[0]),p[1]+z*(q[1]-p[1]))
                    pos.append(inter)
                    neg.append(inter)
                if r>=0:pos.append(q)
                if r<=0:neg.append(q)
            next_cells.extend([(neg,coef),(pos,add)])
        cells=next_cells

    def options():
        for vs,(a,b,c,d,e,g) in cells:
            def value(x,y):
                return (a*x+b*y+d)*x+(c*y+e)*y+g,x,y
            for i,(x,y) in enumerate(vs):
                yield value(x,y)
                s,t=vs[i-1]
                h,k=s-x,t-y
                aa=a*h*h+b*h*k+c*k*k
                bb=(2*a*x+b*y+d)*h+(b*x+2*c*y+e)*k
                if aa and 0< -bb/(2*aa)<1:
                    z=-bb/(2*aa)
                    yield value(x+h*z,y+k*z)
            det=4*a*c-b*b
            if det:
                x,y=(b*e-2*c*d)/det,(b*d-2*a*e)/det
                if -1<=x<=1 and -1<=y<=1 and all(
                    (r-vs[i-1][0])*(y-s)-(s-vs[i-1][1])*(x-r)>=-1e-16
                    for i,(r,s) in enumerate(vs)):
                    yield value(x,y)

    pts=list(options())
    lo,hi=min(pts),max(pts)
    T=[float(t)+273.15 for t in op['T_C'].split('-')]
    ratio=float(op['pressure_atm'])*float(op['flow_mL_min'])/float(bed['through_bed_sccm'])
    result={}
    for mode in ('standard','ambient'):
        result[mode]={}
        for side,(q,x,y),temp,s in [('min',lo,T[1],-1),('max',hi,T[0],1)]:
            if mode=='ambient':
                q*=ratio*273.15/temp
            else:
                temp=273.15
            result[mode][side]=dict(net_mmolg=q,bound_mmolg=q+s*1e-12,
                first_s=x*unit*60,last_s=y*unit*60,temperature_K=temp)
    return result
