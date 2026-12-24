"""Piecewise-constant membership and piecewise-quadratic confirmed amounts.
Work in slab-local coordinates x in [0,1], y = dwell minus the lower limit.
"""
from math import fsum, floor
from collections import defaultdict,Counter
import timing7, atlas_key as ak, inversion_key as ik

DOMAINS={'fast':(1.71,1.75,0.,6.),'persistent':(2.21,2.25,43.,55.)}
G=45.
PAUSE,BAND=12.,.001
BUDGETS=[.0002,.0003,.0015,.0018,.0042,.0046]
KEYS=('B','A','N')


def pieces(poly,a,b):
    d=[a+b*x-y for x,y in poly]
    if min(d)>=-2e-10:
        yield poly,True
    elif max(d)<=2e-10:
        yield poly,False
    else:
        for sign in (1,-1):
            cell=[]
            for j,(x,y) in enumerate(poly):
                u,v=poly[j-1]
                if (d[j-1]<0)!=(d[j]<0):
                    t=d[j-1]/(d[j-1]-d[j])
                    cell.append((u+t*(x-u),v+t*(y-v)))
                if sign*d[j]>=0:cell.append((x,y))
            yield cell,sign>0


def populations(arms,feed,domain):
    LEFT,RIGHT,BASE,TOP=DOMAINS[domain]
    rows=[(i,t['anchor']-1,t['knots']) for i,chan in enumerate(ak.channels(arms,feed))
          for t in ak.individual(chan)]
    cuts=sorted({LEFT,RIGHT}|{q for _,_,t in rows for q,x,y in t if LEFT<q<RIGHT})
    for l,r in zip(cuts,cuts[1:]):
        states=[([(0.,0.),(1.,0.),(1.,TOP-BASE),(0.,TOP-BASE)],[])]
        for i,j,t in rows:
            if r>t[-1][0]:continue
            s,a=ak.height(t,l)
            u,b=ak.height(t,r)
            v=2*j/(len(arms[i][-1])-1)-1
            item=(i,j,s+BASE+G*v,u-s)
            if min(a,b)>=TOP:
                for poly,keep in states:keep.append(item)
            elif max(a,b)>=BASE:
                states=[(cell,keep+[item] if yes else keep.copy()) for poly,keep in states
                        for cell,yes in pieces(poly,a-BASE,b-a)]
        for poly,keep in states:
            multiplicity=Counter(z[:2] for z in keep)
            keep=[z for z in keep if multiplicity[z[:2]]==1]
            gone=tuple(tuple(j+1 for j in range(len(arm[-1])) if not any(
                    a==i and b==j for a,b,_,_ in keep)) for i,arm in enumerate(arms))
            assert len(keep)+sum(map(len,gone))==sum(len(a[-1]) for a in arms)
            yield l,r,poly,keep,gone


def combine(z,fac,t,x,y,a,b):
    # Add fac * (a*u + b*u^2) at u = t + x*theta_local + y*dwell_local.
    for i,v in enumerate((t*(a+b*t),x*(a+2*b*t),y*(a+2*b*t),b*x*x,2*b*x*y,b*y*y)):
        z[i]+=fac*v


def cells(arms,poly,keep):
    # Accumulate each pixel primitive as one quadratic plus shifted
    # squared hinges. Split only where a hinge line intersects the polygon.
    base=[[0.]*6 for i in arms]
    hinges=[]
    counts=[sum(a==i for a,*_ in keep) for i in range(2)]
    for i,j,start,speed in keep:
        k,step,Y,P,ref,width=arms[i]
        dt=60*step
        for sign,t in [(1,start),(-1,start-width[j]*60)]:
            c=sign*abs(k)*len(ref)/counts[i]
            v=[(t+speed*x+y)/dt for x,y in poly]
            L,R=floor(min(v)),floor(max(v))
            assert 0<=L<=R<len(Y)-1
            base[i][0]+=c*P[L]
            combine(base[i],c,t/dt-L,speed/dt,1/dt,Y[L],(Y[L+1]-Y[L])/2)
            for n in range(L+1,R+1):
                dd=(Y[n+1]-2*Y[n]+Y[n-1])/2
                if abs(dd)<1e-16:continue
                change=[0.]*6
                combine(change,c,t/dt-n,speed/dt,1/dt,0.,dd)
                hinges.append((n*dt-t,-speed,i,change))
    # Recursive partition avoids repeatedly visiting finished cells.
    stack=[(poly,base,hinges)]
    while stack:
        area,z,rest=stack.pop()
        if not rest:
            yield area,z
            continue
        for a,b,i,w in rest:
            x=[a+b*s-v for s,v in area]
            if min(x)<-2e-10 and max(x)>2e-10:break
        else:
            for a,b,i,w in rest:
                if sum(a+b*s-v for s,v in area)<0:z[i]=[u+v for u,v in zip(z[i],w)]
            yield area,z
            continue
        a,b,i,w=min(rest,key=lambda h:abs(sum(h[0]+h[1]*s-v for s,v in area)))
        for cell,below in pieces(area,a,b):
            temp=[t.copy() for t in z]
            candidate=[]
            for m,n,j,c in rest:
                f=[m+n*s-v for s,v in cell]
                if min(f)>=-2e-10:continue
                if max(f)<=2e-10:temp[j]=[u+v for u,v in zip(temp[j],c)]
                else:candidate.append((m,n,j,c))
            assert len(candidate)<len(rest)
            stack.append((cell,temp,candidate))


def inside(poly,x,y,xtol=1e-10,ytol=1e-9):
    if not (min(p for p,q in poly)-xtol<=x<=max(p for p,q in poly)+xtol and
            min(q for p,q in poly)-ytol<=y<=max(q for p,q in poly)+ytol):return False
    for (u,v),(p,q) in zip(poly[-1:]+poly[:-1],poly):
        if (p-u)*(y-v)-(q-v)*(x-u)<-abs(p-u)*ytol-abs(q-v)*xtol-1e-13:return False
    return True


def extrema(poly,z):
    a,b,c,d,e,f=z
    def val(x,y):return a+x*(b+d*x+e*y)+y*(c+f*y),x,y
    for (x,y),(p,q) in zip(poly[-1:]+poly[:-1],poly):
        yield val(x,y)
        u,v=p-x,q-y
        lin=(b+2*d*x+e*y)*u+(c+e*x+2*f*y)*v
        quad=d*u*u+e*u*v+f*v*v
        if quad and 0<(t:=-lin/(2*quad))<1:yield val(x+t*u,y+t*v)
    det=4*d*f-e*e
    if det:
        x,y=(e*c-2*f*b)/det,(e*b-2*d*c)/det
        if inside(poly,x,y):yield val(x,y)


def survey(arms,feed,domain):
    BASE=DOMAINS[domain][2]
    results={}
    geometry=defaultdict(list)
    count=0
    for l,r,area,keep,gone in populations(arms,feed,domain):
        geometry[gone].append((l,r,area,keep))
        if gone not in results:
            h=[arms[1][-1][j]*60 for i,j,_,_ in keep if i==1]
            results[gone]=dict(excluded=list(map(list,gone)),sample_s=fsum(h)/len(h),
                               **{k:[[0.,0.,1.e9],[0.,0.,-1.e9]] for k in KEYS})
        for poly,(B,A) in cells(arms,area,keep):
            count+=1
            for k,co in zip(KEYS,(B,A,[y-x for x,y in zip(B,A)])):
                pair=results[gone][k]
                for v,x,y in extrema(poly,co):
                    if v<pair[0][2]:pair[0]=[l+(r-l)*x,BASE+y,v]
                    if v>pair[1][2]:pair[1]=[l+(r-l)*x,BASE+y,v]
    return [results[k] for k in sorted(results)],geometry,count


def lines(data,regions):
    # Affine lower bounds on lambda after shared offset elimination.
    mass=data['mass']
    r,q,a,b=data['centers']
    c=data['blank']/mass
    s=data['blank_half']/mass
    w=s+data['half'][1]
    def axis(k,i):return (min,max)[i](row[k][i][2] for row in regions)
    raw={}
    for name,y,h in [('A',c+q,w),('B',c,s)]:
        raw[name+'+']=(axis(name,1),-y-h)
        raw[name+'-']=(-axis(name,0),y-h)
    out={'zero':(0.,0.)}
    for k,(u,v) in raw.items():
        out[k]=(u,v-(.24/mass if k[-1]=='+' else 0.))
    for u in ('A+','B+'):
        for v in ('A-','B-'):
            out[u+v]=tuple((x+y)/2 for x,y in zip(raw[u],raw[v]))
    out.update({'Q+':(axis('N',1),-q-BAND),'Q-':(-axis('N',0),q-BAND)})
    for i,row in enumerate(regions):
        H=r*(row['sample_s']+b*60+PAUSE)/3600
        for j,sign in enumerate(('-','+')):
            d=j*2-1
            out['H'+sign+str(i+1)]=(d*row['N'][j][2],-d*H-BAND)
    return out


def minimum(table,bounds):
    # Convex envelope of pairwise lower bounds. The strongest pair gives
    # a certificate on the complete flow interval.
    l,h=bounds
    ans=-1.e9
    for n,(u,v) in table.items():
        k=l if u>=0 else h
        if u*k+v>ans:ans,loc,names=u*k+v,k,[n]
        if u<0:
            for m,(p,q) in table.items():
                if p<=0:continue
                k=(v-q)/(p-u)
                if l<k<h and u*k+v>ans:ans,loc,names=u*k+v,k,[n,m]
    # Degenerate plateaux need not have a unique supporting point.
    low,high=projection(table,bounds,ans+1e-13)
    return ans,min(high,max(low,loc)),names


def projection(table,bounds,budget):
    lo,hi=bounds
    for u,v in table.values():
        if u<0:lo=max(lo,(budget-v)/u)
        elif u>0:hi=min(hi,(budget-v)/u)
        elif v>budget:return None
    return [lo,hi] if lo<=hi else None


def flow(data,mode):
    a,b=data['temperatures']
    return (.96,1.04) if mode=='standard' else (.96*data['ambient']*273.15/b,1.04*data['ambient']*273.15/a)


def fit(regions,data,mode):
    table=lines(data,regions)
    bounds=flow(data,mode)
    z,k,names=minimum(table,bounds)
    d=min(.24/data['mass'],*[z-u*k-v for u,v in (table['A-'],table['B-'])])
    return dict(relaxation=z,k=k,dead_mmol=d*data['mass'],support=[s[:2] if s.startswith("H") else s for s in names],
                reset_floor=max(minimum(lines(data,[r]),bounds)[0] for r in regions),
                intervals=[projection(table,bounds,b) for b in BUDGETS])


def derive(arms,data):
    res={k:survey(arms,data['feed'],k)[0] for k in DOMAINS}
    banks={**res,'union':res['fast']+res['persistent']}
    res['fits']={k:{m:fit(reg,data,m) for m in ik.MODES} for k,reg in banks.items()}
    return res


def reintegrate(arms,domain,areas,t,D,name):
    for l,r,poly,keep in areas:
        x=(t-l)/(r-l)
        if not inside(poly,x,D-DOMAINS[domain][2],1.e-9/(r-l),2.e-5):continue
        amounts=[[],[]]
        for i,j,s,u in keep:
            coef,dt,y,P,ref,h=arms[i]
            end=(s+x*u+D-DOMAINS[domain][2])/(60*dt)
            Q=timing7.primitive(y,P,end)-timing7.primitive(y,P,end-h[j]/dt)
            amounts[i].append(Q*abs(coef)*len(h))
        B,A=[fsum(v)/len(v) for v in amounts]
        return dict(B=B,A=A,N=A-B)[name]
    return None


def check(data,rec,records,evidence):
    import diagnostic as diag
    from verify import require,fields,signed
    rows={k:dict(t.split('=',1) for t in e['quote'].split(' | ')[1:]) for k,e in evidence.items()}
    inputs=ik.setup(rows,rec)
    arms=timing7.read(records,rows)
    root='claims.response_lock.'
    def close(path,x,target,tol=2e-8):
        diag.locate(path,x,target,tol)
        require(abs(signed(x,path)-target)<=tol,path)
    def shape(path,x,length):
        diag.locate(path,x,length,'array length')
        require(type(x)==list and len(x)==length,path)
    by={}
    for key in DOMAINS:
        rows0,areas,count=survey(arms,inputs['feed'],key)
        by[key]=rows0
        lookup={tuple(map(tuple,z['excluded'])):z for z in rows0}
        shape(root+key,data[key],len(lookup))
        for i,obj in enumerate(data[key]):
            path=root+key+'['+str(i)+'].'
            fields(obj,rows0[0],path)
            e=obj['excluded']
            diag.locate(path+'excluded',e,'unique gate signature','exact')
            require(type(e)==list and len(e)==2 and all(type(a)==list and all(
                type(x) in (int,float) and int(x)==x for x in a) for a in e),'gate identity')
            sig=tuple(tuple(sorted(a)) for a in e)
            require(sig in lookup,'unknown or repeated region')
            goal=lookup.pop(sig)
            close(path+'sample_s',obj['sample_s'],goal['sample_s'],2e-5)
            for name in KEYS:
                shape(path+name,obj[name],2)
                for j,item in enumerate(obj[name]):
                    p=path+name+'['+str(j)+']'
                    shape(p,item,3)
                    theta,D,v=[signed(t,p) for t in item]
                    diag.locate(p,item,goal[name][j],'closure: 1e-9 pp, 2e-5 s')
                    val=reintegrate(arms,key,areas[sig],theta,D,name)
                    require(val is not None,'outside signature closure')
                    close(p+'[2]',v,val,2e-9)
                    close(p+'[2]',v,goal[name][j][2])
    by['union']=by['fast']+by['persistent']
    fields(data['fits'],by,root+'fits')
    for key,regs in by.items():
        tab=lines(inputs,regs)
        block=data['fits'][key]
        fields(block,dict.fromkeys(ik.MODES),key)
        for mode in ik.MODES:
            path=root+'fits.'+key+'.'+mode+'.'
            bounds=flow(inputs,mode)
            truth=fit(regs,inputs,mode)
            obj=block[mode]
            diag.locate(path[:-1],obj,truth)
            fields(obj,truth,path)
            for n in ('relaxation','reset_floor'):
                close(path+n,obj[n],truth[n])
                require(obj[n]>=0.,'negative relaxation')
            z=obj['relaxation']
            for n,(l,h) in [('k',bounds),('dead_mmol',(0.,.24))]:
                diag.locate(path+n,obj[n],[l,h],1e-7)
                require(l-1e-7<=signed(obj[n],n)<=h+1e-7,'calibration domain')
            k=obj['k']
            d=obj['dead_mmol']/inputs['mass']
            # Re-evaluate each signed bed residual with that same inventory.
            for n,(a,b) in tab.items():
                if n in ('B+','A+'):b+=.24/inputs['mass']-d
                if n in ('B-','A-'):b+=d
                val=k*a+b
                diag.locate(path+'relaxation',z,val,2e-8,max(0.,val-z))
                require(val<=z+2e-8,'shared witness fails '+n)
            support=obj['support']
            families={n[:2] if n.startswith('H') else n for n in tab}
            diag.locate(path+'support',support,truth['support'],'any valid active family or pair')
            require(type(support)==list and 1<=len(support)<=2 and all(type(n)==str and n in families for n in support),'unknown support')
            reduced={n:v for n,v in tab.items() if (n[:2] if n.startswith('H') else n) in support}
            bound=minimum(reduced,bounds)[0]
            diag.locate(path+'support',support,truth['support'],2e-8,max(0.,z-bound))
            require(bound>=z-2e-8,'insufficient lower bound')
            shape(path+'intervals',obj['intervals'],len(BUDGETS))
            for j,(u,v) in enumerate(zip(obj['intervals'],truth['intervals'])):
                label=path+'intervals['+str(j)+']'
                diag.locate(label,u,v,2.e-6)
                if v is None:
                    require(u is None,'infeasible budget')
                else:
                    shape(label,u,2)
                    for i in (0,1):close(label+'['+str(i)+']',u[i],v[i],2.e-6)
                    require(u[0]<=u[1],'interval order')
