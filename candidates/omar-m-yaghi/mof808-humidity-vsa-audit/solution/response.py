"""Continuous confirmation intervals. Sweep the pulse durations, bound the
threshold derivative and optimize each moving-window edge analytically."""
from math import fsum,floor
from itertools import combinations
from events import tracks,pair,primitive

DOMAINS={'fast':(1.71,1.75,0.,6.),'persistent':(2.21,2.25,43.,55.)}
LEVELS=(.0002,.0003,.0015,.0018,.0042,.0046)


def slabs(beds,domain):
    left,right,low,high=DOMAINS[domain]
    bank=[(i,t['anchor']-1,t) for i,p in enumerate(beds) for t in tracks(p)]
    cuts=sorted({left,right}|{q for _,_,t in bank for q,x,w in t['knots'] if left<q<right})
    for l,r in zip(cuts,cuts[1:]):
        rows=[]
        lines={(low,0.),(high,0.)}
        for i,j,t in bank:
            if r>t['knots'][-1][0]:continue
            s,a=pair(t,l)
            u,b=pair(t,r)
            if max(a,b)<low:continue
            loc=s+45*(2*j/(len(beds[i][2])-1)-1)
            rows.append((i,j,loc,u-s,a,b-a))
            if min(a,b)<high:lines.add((a,b-a))
        ends={0.,1.}
        for (a,b),(u,v) in combinations(lines,2):
            if b!=v:
                x=(u-a)/(b-v)
                if 0<x<1 and low-1.e-9<=a+b*x<=high+1.e-9:ends.add(x)
        e=sorted(ends)
        for x,z in zip(e,e[1:]):
            if z-x<1.e-10:continue
            m=(x+z)/2
            walls=sorted((a+b*m,a,b) for a,b in lines if low<=a+b*m<=high)
            for (u,a,b),(w,c,d) in zip(walls,walls[1:]):
                if w-u<1e-9:continue
                keep=[(i,j,s,t) for i,j,s,t,v,h in rows if v+m*h>=(u+w)/2]
                seen=set()
                ambiguous=set()
                for i,j,_,_ in keep:
                    if (i,j) in seen:ambiguous.add((i,j))
                    seen.add((i,j))
                keep=[z for z in keep if z[:2] not in ambiguous]
                gone=tuple(tuple(j+1 for j in range(len(bed[-1])) if not any(
                      p==i and q==j for p,q,_,_ in keep)) for i,bed in enumerate(beds))
                poly=[(x,a+b*x),(z,a+b*z),(z,c+d*z),(x,c+d*x)]
                yield l,r,poly,keep,gone


def derivative_sign(beds,poly,keep):
    # Bound each derivative on the whole trapezoid, independently for
    # each gate. The same positive feed multiplier applies to both arms.
    limits=[[],[]]
    for i,j,s,t in keep:
        dt,Y,h=beds[i]
        def span(offset):
            args=[(s+y+t*x-offset)/dt for x,y in poly]
            u,v=min(args),max(args)
            def at(w):
                a=int(w)
                return Y[a]+(w-a)*(Y[a+1]-Y[a])
            values=[at(u),at(v)]+Y[int(u)+1:int(v)+1]
            return min(values),max(values)
        a,b=span(h[j])
        c,d=span(0)
        limits[i].append(((a-d)*t,(b-c)*t))
    (bl,bh),(al,ah)=[tuple(fsum(z)/len(z) for z in zip(*arm)) for arm in limits]
    assert max(bh,ah,ah-bl)<0


def scan(model,domain):
    beds,feed,flow,mass=model
    flux=[primitive(p,feed,flow) for p in beds]
    ans={}
    seen=set()
    for l,r,poly,keep,gone in slabs(beds,domain):
        derivative_sign(beds,poly,keep)
        count=[len(b[-1])-len(g) for g,b in zip(gone,beds)]
        if gone not in ans:
            h=beds[1][-1]
            duration=fsum(h[j] for i,j,s,t in keep if i)/count[1]
            ans[gone]=dict(excluded=list(map(list,gone)),sample_s=duration,
                  **{k:[[0.,0.,1.],[0.,0.,-1.]] for k in ('B','A','N')})
        for (x,y),(a,b) in zip(poly[-1:]+poly[:-1],poly):
            ident=(l,gone,tuple(sorted([(x,y),(a,b)])))
            if ident in seen:continue
            seen.add(ident)
            # Starting values and derivative jumps for this directed edge.
            moments=[[0.,0.,0.],[0.,0.,0.]]
            jumps=[]
            for i,j,s,t in keep:
                dt,Y,h=beds[i]
                start=s+t*x+y
                speed=t*(a-x)+b-y
                m=moments[i]
                m[0]+=flux[i](start,j+1)/(mass*count[i])
                if speed==0:continue
                for init,sign in [(start,-1.),(start-h[j],1.)]:
                    u,v=init/dt,speed/dt
                    n=int(u)
                    if v<0 and u==n:n-=1
                    scale=sign*speed*flow/(6000*mass*count[i])
                    m[1]+=scale*(Y[n]+(Y[n+1]-Y[n])*(u-n))
                    m[2]+=scale*v*(Y[n+1]-Y[n])
                    for k in range(floor(min(u,u+v))+1,floor(max(u,u+v))+1):
                        w=(k-u)/v
                        if 0<w<1:jumps.append((w,i,scale*abs(v)*(Y[k+1]+Y[k-1]-2*Y[k])))
            prev=0.
            for end,i,change in sorted(jumps)+[(1.,0,0.)]:
                gap=end-prev
                B,A=moments
                for k,(val,der,dd) in zip(('B','A','N'),(B,A,[u-v for u,v in zip(A,B)])):
                    pair0=ans[gone][k]
                    pts=[0.,gap]
                    if dd and 0<-der/dd<gap:pts.append(-der/dd)
                    for u in pts:
                        q=val+u*(der+dd*u/2)
                        if pair0[0][2]<=q<=pair0[1][2]:continue
                        t=prev+u
                        point=[l+(r-l)*(x+t*(a-x)),y+(b-y)*t,q]
                        if q<pair0[0][2]:pair0[0]=point
                        if q>pair0[1][2]:pair0[1]=point
                for m in moments:
                    m[0]+=gap*(m[1]+gap*m[2]/2)
                    m[1]+=gap*m[2]
                moments[i][2]+=change
                prev=end
    return [ans[key] for key in sorted(ans)]


def prepare(model,obs,row,mode,bank):
    m=model[3]
    cal=obs['correction']['mean_CO2_mmol_bed_cycle']
    c=float(cal)/m
    q=float(row['si_capacity'])
    def half(value):return .5*10**(-len(value.split('.')[1]))
    b=half(cal)/m
    if mode=='standard':bounds=.96,1.04
    else:
        op=obs['operating']
        ratio=float(op['pressure_atm'])*float(op['flow_mL_min'])/float(obs['column']['through_bed_sccm'])
        l,h=[float(t)+273.15 for t in op['T_C'].split('-')]
        bounds=.96*273.15*ratio/h,1.04*273.15*ratio/l
    # k*coefficient - allowance*lambda <= rhs
    rows=[(0.,0.,1.,'zero')]
    for kind,y,w in [('B',c,b),('A',c+q,b+half(row['si_capacity'])),('N',q,.001)]:
        if kind=='N':kind='Q'
        name='N' if kind=='Q' else kind
        top=max(z[name][1][2] for z in bank)
        low=min(z[name][0][2] for z in bank)
        rows.append((top,y+w+(.24/m if kind!='Q' else 0),1.,kind+'+'))
        rows.append((-low,w-y,1.,kind+'-'))
    for u,v,w,tag in [rows[1],rows[3]]:
        for x,y,f,other in [rows[2],rows[4]]:
            rows.append((u+x,v+y-.24/m,2.,tag+other))
    for z in bank:
        h=float(row['rate'])*(z['sample_s']+60*float(row['t_regen'])+12)/3600
        rows.append((z['N'][1][2],h+.001,1.,'H+'))
        rows.append((-z['N'][0][2],.001-h,1.,'H-'))
    return bounds,rows


def optimize(bounds,rows,full):
    def clip(loss):
        l,r=bounds
        lo=hi=None
        for t,v,a,n in rows:
            if t>0 and t*r>v+a*loss:r=(v+a*loss)/t;hi=n
            if t<0 and t*l>v+a*loss:l=(v+a*loss)/t;lo=n
        return l,r,[s for s in (lo,hi) if s is not None]
    a,b=0.,.2
    for _ in range(48):
        u=(a+b)/2
        l,r,_=clip(u)
        if l>r:a=u
        else:b=u
    if not full:return b
    l,r,_=clip(b)
    k=(l+r)/2
    cert=clip(a-1e-12)[2] if a>0 else ['zero']
    def interval(u):
        l,r,_=clip(u)
        return [l,r] if l<=r else None
    return b,k,cert,[interval(z) for z in LEVELS]


def solve(model,obs,row):
    out={name:scan(model,name) for name in DOMAINS}
    fits={}
    for key,bank in {**out,'union':out['fast']+out['persistent']}.items():
        fits[key]={}
        for mode in ['standard','ambient']:
            def params(data):return prepare(model,obs,row,mode,data)
            bounds,rows=params(bank)
            val,k,support,intervals=optimize(bounds,rows,True)
            reset=max(optimize(*params([z]),False) for z in bank)
            m=model[3]
            d=max(0.,*[m*(u*k-v-val)+.24 for u,v,w,n in (rows[1],rows[3])])
            fits[key][mode]=dict(relaxation=val,k=k,dead_mmol=d,support=support,
                                intervals=intervals,reset_floor=reset)
    out['fits']=fits
    return out
