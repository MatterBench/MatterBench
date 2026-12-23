"""Uniform expansion of the four bed and productivity tolerances."""
from bisect import bisect_right
from itertools import combinations
from math import sqrt,fsum
import events

TRIALS=[(2.,0.,0.,.010),(1.85,25.,0.,.001),(2.2,50.,0.,.0006),(2.15,33.,12.,.0006),(1.75,5.,0.,.010)]


def phases(model,theta,L):
    # Piecewise second derivatives for the two signed marker populations.
    panels,feed,flow,mass=model
    out=[]
    for panel in panels:
        dt,y,h=panel
        rise=[p+L for p,q in events.spans(y,dt,theta) if q-p>=L]
        assert len(rise)==len(h)
        area=events.primitive(panel,feed,flow)
        scale=flow/6000/(mass*len(h))
        knots=[]
        amount=slope=curvature=0.
        for j,(e,w) in enumerate(zip(rise,h)):
            v=2*j/(len(h)-1)-1
            amount+=area(e-45*v,j+1)/(mass*len(h))
            if not v:continue
            for t,sign in [(e,-1),(e-w,1)]:
                start=(t-45*v)/dt
                finish=(t+45*v)/dt
                i=int(start)
                slope+=sign*v*scale*(y[i]+(start-i)*(y[i+1]-y[i]))
                curvature+=sign*v*v*scale*(y[i+1]-y[i])/dt
                for m in range(int(min(start,finish))+1,int(max(start,finish))+1):
                    change=y[m+1]-2*y[m]+y[m-1]
                    knots.append(((m*dt-t)/v,sign*v*abs(v)*scale*change/dt))
        out.append([amount,slope,curvature,knots])
    values=sorted((x,j,c) for j,items in enumerate(out) for x,c in items[3])
    left=-45.
    chunks=[]
    for right,i,jump in values+[(45.,0,0.)]:
        right=max(-45.,min(45.,right))
        if right>left:
            chunks.append((left,right,*[(a,b,c/2) for a,b,c,_ in out]))
            dx=right-left
            for z in out:
                z[0]+=dx*(z[1]+dx*z[2]/2)
                z[1]+=dx*z[2]
        out[i][2]+=jump
        left=right
    return chunks


def value(p,u):return p[0]+u*(p[1]+u*p[2])


def options(row,obs,model,pause,band,mode):
    mass=model[3]
    c=float(obs['correction']['mean_CO2_mmol_bed_cycle'])/mass
    q=float(row['si_capacity'])
    h=model[0][1][-1]
    timed=float(row['rate'])*(fsum(h)/len(h)+60*float(row['t_regen'])+pause)/3600
    b=10**(-len(obs['correction']['mean_CO2_mmol_bed_cycle'].split('.')[1]))*.5/mass
    a=b+10**(-len(row['si_capacity'].split('.')[1]))*.5
    if mode=='ambient':
        op=obs['operating']
        ratio=float(op['pressure_atm'])*float(op['flow_mL_min'])/float(obs['column']['through_bed_sccm'])
        l,t=[float(w)+273.15 for w in op['T_C'].split('-')]
    else:l=t=273.15;ratio=1.
    # Each item specifies source, denominator, center, tolerance,
    # one-sided allowance for dead space and coefficient of the relaxation.
    return [('F',0,.5*(.96*ratio*273.15/t+1.04*ratio*273.15/l),
              .5*(1.04*ratio*273.15/l-.96*ratio*273.15/t),0.,0.),
            ('B',1,c,b,.24/mass,1.),('A',2,c+q,a,.24/mass,1.),
            ('Q',3,q,band,0.,1.),('H',3,timed,band,0.,1.),('BA',3,q,b+a,0.,2.)],(ratio,l,t)


def predicates(items,mask,relax):
    active=[(name,i,c-b-n*relax,c+b+d+n*relax) for name,i,c,b,d,n in items
            if name=='F' or all(x in mask for x in name)]
    return [(a,b,i,j,l,r) for a,i,l,_ in active for b,j,_,r in active if a!=b and l>0]


def roots(a,b,c):
    if c==0:
        if b:yield -a/b
    elif b*b>=4*a*c:
        t=-.5*(b+(1 if b>=0 else -1)*sqrt(b*b-4*a*c))
        if t:
            yield t/c
            yield a/t


def ranges(chunks,conds,proof=False):
    excluded=[]
    for l,h,B,A in chunks:
        axes=[(1.,0.,0.),B,A,tuple(y-x for x,y in zip(B,A))]
        # positive predicate excludes the phase
        cuts=[]
        intervals=[(0.,h-l)]
        for lo,hi,i,j,L,H in conds:
            p=tuple(L*u-H*v for u,v in zip(axes[j],axes[i]))
            new=[]
            for a,b in intervals:
                if max(value(p,a),value(p,b))<=0 and (p[2]>=0 or not a<-p[1]/(2*p[2])<b or value(p,-p[1]/(2*p[2]))<=0):
                    new.append((a,b))
                    continue
                xs=[a]+sorted(t for t in roots(*p) if a<t<b)+[b]
                for s,t in zip(xs,xs[1:]):
                    if value(p,(s+t)/2)<=0:new.append((s,t))
                    elif proof:cuts.append([s+l,t+l,lo,hi])
                if not proof:
                    new.extend((t,t) for t in xs if abs(value(p,t))<=1e-17)
            intervals=sorted(set(new)) if len(new)>4 else new
            if not new:break
        if proof:
            assert not intervals or max(v-u for u,v in intervals)<1e-9
            for piece in sorted(cuts):
                if excluded and piece[2:]==excluded[-1][2:] and abs(excluded[-1][1]-piece[0])<1e-9:
                    excluded[-1][1]=piece[1]
                else:excluded.append(piece)
        elif intervals:
            u=sum(max(intervals,key=lambda ab:ab[1]-ab[0]))/2
            return l+u,value(B,u),value(A,u)
    return excluded if proof else None


def solve(model,obs,row):
    out=[]
    for theta,d,pause,eps in TRIALS:
        chunks=phases(model,theta,d)
        pair={}
        for mode in ['standard','ambient']:
            items,(ratio,Tlo,Thi)=options(row,obs,model,pause,eps,mode)
            def seek(u,mask='BAQH',proof=False):return ranges(chunks,predicates(items,mask,u),proof)
            bad=[]
            for n in range(1,5):
                for ids in combinations('BAQH',n):
                    mask=''.join(ids)
                    if any(set(z)<=set(ids) for z in bad):continue
                    if not seek(0.,mask):bad.append(mask)
            u=0.
            if bad:
                l,r=0.,.2
                for _ in range(36):
                    t=(l+r)/2
                    if seek(t):r=t
                    else:l=t
                u=r+2e-11
            g,B,A=seek(u)
            axes=[1.,B,A,A-B]
            lower=max((x-b-n*u)/axes[i] for _,i,x,b,s,n in items)
            upper=min((x+b+s+n*u)/axes[i] for _,i,x,b,s,n in items)
            k=(lower+upper)/2
            dead=max(0.,*[k*axes[i]-x-b-u for _,i,x,b,_,_ in items[1:3]])
            T=min(Thi,max(Tlo,273.15*ratio/k))
            pair[mode]=dict(conflicts=bad,relaxation=u,clock_s=g,temperature_K=T,
                   flow_error=k*T/(273.15*ratio)-1,dead_mmol=dead*model[3],
                   corrected=[B*k-dead,A*k-dead,(A-B)*k],
                   exclusions=seek(u-2e-7,proof=True) if u>2e-7 else [])
        out.append(pair)
    return out
