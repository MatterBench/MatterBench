"""Enclosures by successive interpolation in rate and turning phase.
All inputs are plotted data. No optimizer or sampling-based bound is used."""
import math, heapq
from functools import lru_cache
import atlas_key, timing7, inversion_key, response_key

RULES=((1.75,5.),(2.15,33.))
EPS=.0018
BANDS={'standard':[.003,.00330,.00331,.00335],'ambient':[.00083,.00084,.00085,.001]}
TOL=2.e-9


def data(arms,feed):
    paths=[]
    for theta,D in RULES:
        for arm,chan in zip(arms,atlas_key.channels(arms,feed)):
            k,dt,y,p,ref,h=arm
            unit=dt*60
            starts=[s+D for s,t in atlas_key.crossings(chan,theta) if t-s>=D-1e-8]
            assert len(starts)==len(ref)
            gates=[]
            for s,x,a in zip(starts,ref,h):
                v=(x-ref[0])/(ref[-1]-ref[0])
                r=s/unit
                l=r-a/dt
                def curvature(t):
                    low=int(t-45/unit)
                    high=int(t+67.5/unit)
                    assert 0<=low<=high<len(y)-1
                    return max(abs(y[j+1]-y[j]) for j in range(low,high+1))
                L=abs(k)*(curvature(l)+curvature(r))/(8*unit**2)
                gates.append((v,l,r,L))
            paths.append((abs(k),unit,y,p,gates))
    return paths


def point(paths,m,t,split=None):
    result=[]
    for i,(k,unit,y,P,gates) in enumerate(paths):
        tau=t if split is None or i%2==0 else split
        a=m/unit
        b=2*a*tau
        val=0.
        for v,l,h,L in gates:
            shift=v*a if v<=tau else b-v*a
            val+=timing7.primitive(y,P,h+shift)-timing7.primitive(y,P,l+shift)
        result.append(k*val)
    return tuple(result)


def triples(values):
    u,v,w,x=values
    return [[u,v,v-u],[w,x,x-w]]


def setup(data,arms):
    mass=data['mass']
    q=data['centers'][1]
    c=data['blank']/mass
    b=data['blank_half']/mass
    w=b+data['half'][1]
    H=data['centers'][0]*(math.fsum(arms[1][-1])/len(arms[1][-1])+data['centers'][3]+.2)/60
    return ((c,c+q,c,c+q),(b,w,b,w),q,H,mass)


def coefficients(params):
    y,b,q,H,M=params
    out=[(-1,-1,1.,0.)]
    for i in range(4):
        out.extend([(i,-1,1.,-y[i]-b[i]-.24/M),(-1,i,1.,y[i]-b[i])])
        for j in range(4):
            if i!=j:out.append((i,j,.5,(y[j]-y[i]-b[i]-b[j])/2))
    for i in (0,2):
        out.extend([(i+1,i,1.,-min(q,H)-EPS),(i,i+1,1.,max(q,H)-EPS)])
    return out


def minimax(lines,limits):
    # A convex maximum on k. Negative-slope lower bounds and positive-
    # slope upper bounds meet at the optimum or at a domain endpoint.
    lo,hi=limits
    v=-1.
    left=[]
    right=[]
    for a,b in lines:
        if a<0:
            left.append((a,b))
            w=a*hi+b
            if w>v:v,k=w,hi
        else:
            if a:right.append((a,b))
            w=a*lo+b
            if w>v:v,k=w,lo
    for u,b in left:
        for w,d in right:
            if u*k+b<=v and w*k+d<=v:continue
            x=(b-d)/(w-u)
            if lo<x<hi and (z:=u*x+b)>v:v,k=z,x
    return v,k


def optimize(point4,coeff,limits):
    p=(*point4,0.)
    return minimax([((p[i]-p[j])*u,w) for i,j,u,w in coeff],limits)


def slabs(paths,mid):
    cuts=sorted({.25,.75}|{v for *_,gates in paths for v,_,_,_ in gates if .25<v<.75})
    for a,b in ([(.5,.5)] if mid else zip(cuts,cuts[1:])):
        bounds=[]
        for *_,gates in paths:
            # Difference between the spatial interpolant and the function.
            # First interpolate m at fixed t, then t on the two vertical edges.
            dm=dt=0.
            for v,l,h,L in gates:
                if v<=a:dm+=v*v*L
                else:
                    dm+=max(abs(2*a-v),abs(2*b-v))**2*L
                    dt+=4*L
            bounds.append((dm,dt))
        yield a,b,bounds


def calculate(arms,inputs,stats=None):
    paths=data(arms,inputs['feed'])
    params=setup(inputs,arms)
    co=coefficients(params)
    modes=('standard','ambient')
    lim=[response_key.flow(inputs,z) for z in modes]
    @lru_cache(None)
    def at(m,t):
        B,A,b,a=values=point(paths,m,t)
        Z=(*values,0.)
        lines=[(Z[i]-Z[j])*u for i,j,u,w in co]
        obj=[A-B,B-A,a-b,b-a]
        obj.extend(minimax([(x,c[3]) for x,c in zip(lines,co)],d)[0] for d in lim)
        return values,lines,obj
    def walk(mid):
        ids=[4,5] if mid else list(range(6))
        best=[(1.,0.,0.)]*6
        stack=[]
        visited=0
        def add(M,H,a,b,L):
            stack.append((M,H,a,b,L))
            for x,y in [(M,a),(H,b),(M,b),(H,a)]:
                all_values=at(x,y)[2]
                for j in ids:
                    if all_values[j]<best[j][0]:best[j]=(all_values[j],x,y)
        for a,b,L in slabs(paths,mid):add(20.,90.,a,b,L)
        while stack:
            M,H,a,b,L=stack.pop()
            visited+=1
            err=[s*(H-M)**2+d*(H*(b-a))**2+4e-13 for s,d in L]+[0.]
            vals=[at(x,y) for x,y in ((M,a),(M,b),(H,a),(H,b))]
            unresolved=False
            if not mid:
                for j in range(4):
                    lower=min(v[2][j] for v in vals)-err[j]-err[j^1]
                    if lower<best[j][0]-TOL:
                        unresolved=True
                        break
            if not unresolved:
                # Every k is positive. Replacing each slope by its own
                # lower bound relaxes all constraints simultaneously.
                lines=[(min(d)-u*(err[i]+err[j]),w) for (i,j,u,w),d in zip(co,zip(*(v[1] for v in vals)))]
                unresolved=any(minimax(lines,lim[j])[0]<best[j+4][0]-TOL for j in range(2))
            if unresolved:
                if H-M>=3*H*(b-a):
                    midm=(H+M)/2
                    add(M,midm,a,b,L)
                    add(midm,H,a,b,L)
                else:
                    u=(a+b)/2
                    add(M,H,a,u,L)
                    add(M,H,u,b,L)
        if stats is not None:stats.append([visited,at.cache_info().currsize])
        return best
    optimum=walk(False)
    midpoint=walk(True)
    def package(data,mode=None):
        z,m,t=data
        values=at(m,t)[0]
        item=dict(slope_s=m,turn=t)
        if mode is None:return item
        z,k=optimize(values,co,lim[mode])
        y,b,q,H,M=params
        dead=max(0.,max(k*u-v-w-z for u,v,w in zip(values,y,b)))
        return dict(**item,relaxation=z,lower=max(0.,z-TOL),k=k,dead_mmol=dead*M,
                 corrected=[[k*u-dead,k*v-dead,k*w] for u,v,w in triples(values)])
    ranges=[]
    for i in [0,2]:
        pair={}
        for j,name in enumerate(('min','max')):
            z,m,t=optimum[i+j]
            s=1-2*j
            pair[name]=dict(**package((z,m,t)),net=s*z,outer=s*(z-TOL))
        ranges.append(pair)
    result=dict(ranges=ranges)
    for i,mode in enumerate(modes):
        result[mode]=dict(joint=package(optimum[i+4],i),midpoint=package(midpoint[i+4],i),
            passes=[optimum[i+4][0]<=u for u in BANDS[mode]])
    values=point(paths,90.,.25,.75)
    z,k=optimize(values,co,lim[0])
    y,b,q,H,M=params
    dead=max(0.,max(k*u-v-w-z for u,v,w in zip(values,y,b)))
    result['split']=dict(slope_s=90.,turns=[.25,.75],k=k,dead_mmol=dead*M)
    assert z<.003
    return result


def check(obj,record,records,evidence):
    from verify import fields,require,signed
    import diagnostic as diag
    rows={k:dict(t.split('=',1) for t in e['quote'].split(' | ')[1:]) for k,e in evidence.items()}
    arms=timing7.read(records,rows)
    inputs=inversion_key.setup(rows,record)
    paths=data(arms,inputs['feed'])
    truth=calculate(arms,inputs)
    y,b,q,H,M=setup(inputs,arms)
    def close(path,u,v,tol):
        diag.locate(path,u,v,tol)
        require(abs(signed(u,path)-v)<=tol,path)
    def length(path,val,n):
        diag.locate(path,val,n,'list length')
        require(type(val)==list and len(val)==n,path)
    def between(path,x,l,h,tol):
        diag.locate(path,x,[l,h],tol)
        x=signed(x,path)
        require(l-tol<=x<=h+tol,path)
        return min(h,max(x,l))
    def integrate(path,trial,mid=False,split=False):
        m=between(path+'.slope_s',trial['slope_s'],20.,90.,1e-7)
        if split:
            length(path+'.turns',trial['turns'],2)
            t,u=[between(path+'.turns['+str(i)+']',x,.25,.75,1e-8) for i,x in enumerate(trial['turns'])]
        else:
            t=between(path+'.turn',trial['turn'],.5 if mid else .25,.5 if mid else .75,1e-8)
            u=t
        return point(paths,m,t,u)
    root='claims.turning_clock.'
    length(root+'ranges',obj['ranges'],2)
    for i,case in enumerate(obj['ranges']):
        path=root+'ranges['+str(i)+']'
        fields(case,truth['ranges'][i],path)
        for name,sign in [('min',1),('max',-1)]:
            z=case[name]
            target=truth['ranges'][i][name]
            lab=path+'.'+name
            fields(z,target,lab)
            actual=triples(integrate(lab,z))[i][2]
            close(lab+'.net',z['net'],actual,2e-9)
            close(lab+'.net',z['net'],target['net'],2e-8)
            v=signed(z['outer'],lab)
            diag.locate(lab+'.outer',v,target['net'],'outward 3e-9, width 2e-8')
            require(sign*(v-target['net'])<=3e-9 and -3e-9<=sign*(z['net']-v)<=2e-8,'global enclosure')
    def check_fit(lab,trial,mode,z,mid=False,split=False):
        signals=integrate(lab,trial,mid,split)
        l,h=response_key.flow(inputs,mode)
        k=between(lab+'.k',trial['k'],l,h,1e-7)
        d=between(lab+'.dead_mmol',trial['dead_mmol'],0.,.24,1e-7)/M
        if not split:length(lab+'.corrected',trial['corrected'],2)
        for j,(B,A,N) in enumerate(triples(signals)):
            nums=[k*B-d,k*A-d,k*N]
            coord=lab+'.corrected['+str(j)+']'
            if not split:
                length(coord,trial['corrected'][j],3)
                for n,val in enumerate(nums):close(coord+'['+str(n)+']',trial['corrected'][j][n],val,2e-8)
            for n,val,ctr,width in zip('BAQH',nums+[nums[2]],[*y[:2],q,H],[*b[:2],EPS,EPS]):
                err=abs(val-ctr)-width-z
                diag.locate(lab+('.turns' if split else '.relaxation'),val,[ctr-width-z,ctr+width+z],2e-8,max(err,0.))
                require(err<=2e-8,'common calibration fails '+n+' in policy '+str(j+1))
    for mode,bands in BANDS.items():
        case=obj[mode]
        fields(case,truth[mode],root+mode)
        for kind in ['joint','midpoint']:
            path=root+mode+'.'+kind
            target=truth[mode][kind]
            t=case[kind]
            fields(t,target,path)
            z=t['relaxation']
            close(path+'.relaxation',z,target['relaxation'],2e-8)
            require(z>=0.,'nonnegative relaxation')
            a=signed(t['lower'],path)
            diag.locate(path+'.lower',a,target['relaxation'],'3e-9 upper slack, 2e-8 width')
            require(a<=target['relaxation']+3e-9 and -3e-9<=z-a<=2e-8,'global lower bound')
            check_fit(path,t,mode,z,kind=='midpoint')
        length(root+mode+'.passes',case['passes'],len(bands))
        for j,(v,w) in enumerate(zip(case['passes'],truth[mode]['passes'])):
            diag.locate(root+mode+'.passes['+str(j)+']',v,w,'exact Boolean')
            require(v is w,'budget decision')
    fields(obj['split'],truth['split'],root+'split')
    check_fit(root+'split',obj['split'],'standard',.003,split=True)
