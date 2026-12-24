"""Uniform calibration of chronological blocks. The box inventory is eliminated
by intersecting its lower and upper limits, including cross-block pairs.
"""
import itertools,math
from functools import lru_cache
import timing7,response_key,inversion_key

BANDS={'standard':[.00205,.002079,.0021,.00213,.0022],
       'ambient':[0.,.000025,.00005,.0001,.00025,.0003]}
EPS=.003
BLOCKS=range(4)
NAMES='1234'
TYPES='BAQH'
MODES=('standard','ambient')


def collect(arms,inputs):
    c=inputs['blank']/inputs['mass']
    b=inputs['blank_half']/inputs['mass']
    r,q,_,t=inputs['centers']
    h=inputs['half'][1]
    series=[[] for _ in range(8)]
    knots={-45.,45.}
    for side,(scale,dt,y,p,end,widths) in enumerate(arms):
        n=len(end)
        for j,(r0,w) in enumerate(zip(end,widths)):
            l=r0-w/dt
            u=(2*j/(n-1)-1)/(dt*60)
            factor=0.
            for z in (l,r0):
                L,H=sorted([z-45*u,z+45*u])
                assert 0<=L<H+1e-7 and H<len(y)-1
                factor+=max(abs(y[k+1]-y[k]) for k in range(int(L),int(H)+1))
                if u:
                    for k in range(int(L)+1,math.ceil(H)):
                        x=(k-z)/u
                        if -45<x<45:knots.add(x)
            series[2*(4*j//n)+side].append((abs(scale)*n,y,p,r0,l,u,w,u*u*factor/8))
    rate=[r*(math.fsum(z[6] for z in seq)/len(seq)+t+.2)/60 for seq in series[1::2]]
    coeff=[math.fsum(z[0]*z[7] for z in seq)/len(seq) for seq in series]
    @lru_cache(None)
    def raw(g):
        return tuple(math.fsum(k*(timing7.primitive(y,p,R+g*u)-timing7.primitive(y,p,L+g*u))
          for k,y,p,R,L,u,_,_ in seq)/len(seq) for seq in series)
    specs={}
    for i in BLOCKS:
        for j,(target,width) in enumerate(zip([c,c+q,q,rate[i]],[b,b+h,EPS,EPS])):
            for sign in (1,-1):
                tag=NAMES[i]+TYPES[j]+('+' if sign>0 else '-')
                x=2*i
                a=[0.]*8
                if j<2:a[x+j]=sign
                else:a[x],a[x+1]=-sign,sign
                specs[tag]=(tuple(a),-sign if j<2 else 0,-sign*target-width)
    return raw,coeff,sorted(knots),specs


def dot(a,x):
    return math.fsum(i*j for i,j in zip(a,x) if i)


def mix(weights,specs):
    return ([math.fsum(specs[k][0][i]*v for k,v in weights.items()) for i in range(8)],
            math.fsum(specs[k][1]*v for k,v in weights.items()),
            math.fsum(specs[k][2]*v for k,v in weights.items()))


def project(specs,group,err,cap):
    labels=[k for k in specs if k[0] in group]
    rows=[{k:1.} for k in labels]
    rows.extend({k:.5,j:.5} for k in labels if specs[k][1]>0 for j in labels if specs[j][1]<0)
    out=[]
    for w in rows:
        a,b,c=mix(w,specs)
        out.append(([(i,z) for i,z in enumerate(a) if z],c+min(0.,b*cap),dot(list(map(abs,a)),err),w))
    return out


def envelope(slopes,constants,limits):
    """Kelley cuts on a scalar convex piecewise affine objective."""
    lo,hi=limits
    def top(k):
        return max(range(len(slopes)),key=lambda j:slopes[j]*k+constants[j])
    u=top(lo)
    if slopes[u]>=0:return slopes[u]*lo+constants[u],lo,{u:1.}
    v=top(hi)
    if slopes[v]<=0:return slopes[v]*hi+constants[v],hi,{v:1.}
    while True:
        d=slopes[v]-slopes[u]
        k=(constants[u]-constants[v])/d
        j=top(k)
        z=slopes[j]*k+constants[j]
        if z<=slopes[u]*k+constants[u]+1e-14:
            return z,k,{u:slopes[v]/d,v:-slopes[u]/d}
        if slopes[j]<0:u=j
        else:v=j


def engine(arms,inputs):
    raw,err,knots,specs=collect(arms,inputs)
    cap=.24/inputs['mass']
    def solve(mode,group,proof=False):
        limits=response_key.flow(inputs,mode)
        rows=project(specs,group,err,cap)
        constants=[z[1] for z in rows]
        @lru_cache(None)
        def slopes(g):return [sum(x[i]*z for i,z in a) for x in [raw(g)] for a,_,_,_ in rows]
        @lru_cache(None)
        def eval_at(g):
            obj,k,p= envelope(slopes(g),constants,limits)
            return max(0.,obj),g,k,p
        best=min(eval_at(g) for g in [-45.,0.,45.])
        stack=[(-45.,45.)]
        while stack:
            a,b=stack.pop()
            gap=(b-a)**2
            minor=[min(x,y)-row[2]*gap-3e-13 for x,y,row in zip(slopes(a),slopes(b),rows)]
            bound=envelope(minor,constants,limits)[0]
            if best[0]<=max(bound,0.)+3e-9:continue
            m=(a+b)/2
            best=min(best,eval_at(m))
            stack.extend([(a,m),(m,b)])
        z,g,k,_=best
        result=dict(relaxation=z,clock_s=g,k=k)
        h=max([0.]+[k*dot(a,raw(g))+c-z for label,(a,b,c) in specs.items() if label[0] in group and b<0])
        result['dead_mmol']=h*inputs['mass']
        if proof:
            cover=[]
            stack=[(-45.,45.)] if z>2e-7 else []
            while stack:
                a,b=stack.pop()
                m=(a+b)/2
                acc={}
                for j,v in eval_at(m)[-1].items():
                    for ident,w in rows[j][3].items():
                        acc[ident]=acc.get(ident,0.)+v*w
                coef,inv,C=mix(acc,specs)
                left=min(dot(coef,raw(x)) for x in (a,b))-dot(list(map(abs,coef)),err)*(b-a)**2
                if min(left*t for t in limits)+C+min(inv*cap,0.)>=z-2.e-7+1.e-12:
                    cover.append([a,b,acc])
                else:
                    stack.extend([(m,b),(a,m)])
            result['cover']=cover
        return result
    return solve,raw,knots,specs


def all_masks():
    return [''.join(g) for n in range(1,5) for g in itertools.combinations(NAMES,n)]


def families(values,bands):
    sets=[]
    for L in bands:
        bad=[]
        for tag in all_masks():
            if values[tag]>L+1.e-11 and not any(set(old)<=set(tag) for old in bad):bad.append(tag)
        sets.append(bad)
    return sets


def derive(arms,inputs,detail=None):
    solver,raw,_,_=engine(arms,inputs)
    out={}
    for mode,levels in BANDS.items():
        opt={ids:solver(mode,ids,ids==NAMES) for ids in all_masks()}
        if detail is not None:detail[mode]=opt
        table={k:t['relaxation'] for k,t in opt.items()}
        out[mode]=dict(local=[opt[i] for i in NAMES],joint=opt[NAMES],conflicts=families(table,levels))
    return out


def check(obj,record,records,evidence):
    from verify import fields,require,signed
    import diagnostic as diag
    rows={k:dict(t.split('=',1) for t in e['quote'].split(' | ')[1:]) for k,e in evidence.items()}
    args=inversion_key.setup(rows,record)
    arms=timing7.read(records,rows)
    truth=derive(arms,args)
    raw,_,cuts,specs=collect(arms,args)
    cap=.24/args['mass']
    root='claims.phase_lock.'
    def box(path,value,lo,hi,tol):
        diag.locate(path,value,[lo,hi],tol)
        x=signed(value,path)
        require(lo-tol<=x<=hi+tol,path)
        return max(lo,min(hi,x))
    def proof(path,cover,z,limits):
        diag.locate(path,cover,'weighted closed cover')
        require(type(cover)==list and (bool(cover)==(z>2e-7)),path)
        if not cover:return
        intervals=[]
        for i,block in enumerate(cover):
            label=path+'['+str(i)+']'
            diag.locate(label,block,'[left,right,weights]')
            require(type(block)==list and len(block)==3,label)
            l,h,w=block
            lo=box(label+'[0]',l,-45.,45.,1e-9)
            hi=box(label+'[1]',h,-45.,45.,1e-9)
            diag.locate(label+'[2]',w,'nonnegative nonzero mixture of signed tests')
            require(lo<hi and type(w)==dict and set(w)<=specs.keys(),label)
            require(all(signed(v,label)>=0. for v in w.values()) and max(w.values(),default=0.)>0.,label)
            scale=max(w.values())
            total=math.fsum(v/scale for v in w.values())
            a,b,c=mix({j:v/scale/total for j,v in w.items()},specs)
            # For every box corner, the weighted expression is quadratic
            # between consecutive pixel crossings. Minimize it exactly.
            xs=[lo]+[g for g in cuts if lo<g<hi]+[hi]
            f=lambda t:dot(a,raw(t))
            m=math.inf
            for x,y in zip(xs,xs[1:]):
                p,q,r=f(x),f((x+y)/2),f(y)
                w2=2*(p+r-2*q)
                w1=r-p-w2
                for k in limits:
                    minor=min(p,r)
                    if w2>0 and -2*w2<w1<0:
                        minor=min(minor,p-w1*w1/(4*w2))
                    m=min(m,k*minor+c+min(0.,b*cap))
            diag.locate(label+'[2]',m,z-2e-7,2e-10,max(0.,z-2e-7-m))
            require(m>=z-2e-7-2e-10,'weighted bound fails on a pixel interval')
            intervals.append((lo,hi))
        end=-45.
        for x,y in sorted(intervals):
            diag.locate(path,x,end,'maximum uncovered gap 1e-9',max(0.,x-end))
            require(x<=end+1.e-9,'clock cover gap')
            end=max(end,y)
        diag.locate(path,end,45.,1.e-9)
        require(end>=45.-1.e-9,'clock cover truncated')
    def witness(label,z,expected,mask,limits):
        fields(z,expected,label)
        g=box(label+'.clock_s',z['clock_s'],-45.,45.,1e-7)
        k=box(label+'.k',z['k'],*limits,1e-7)
        h=box(label+'.dead_mmol',z['dead_mmol'],0.,.24,1e-7)/args['mass']
        val=signed(z['relaxation'],label)
        diag.locate(label+'.relaxation',val,expected['relaxation'],2.e-8)
        require(val>=0 and abs(val-expected['relaxation'])<=2.e-8,'global calibration cost')
        for key,(a,b,c) in specs.items():
            if key[0] in mask:
                s=k*dot(a,raw(g))+h*b+c
                diag.locate(label+'.relaxation',s,val,2.e-8,max(0.,s-val))
                require(s<=val+2.e-8,'shared calibration violates '+key)
        if mask==NAMES:proof(label+'.cover',z['cover'],val,limits)
    for mode,target in truth.items():
        tag=root+mode
        limits=response_key.flow(args,mode)
        case=obj[mode]
        fields(case,target,tag)
        require(type(case['local'])==list and len(case['local'])==4,tag)
        for i in BLOCKS:
            witness(tag+'.local['+str(i)+']',case['local'][i],target['local'][i],NAMES[i],limits)
        witness(tag+'.joint',case['joint'],target['joint'],NAMES,limits)
        def canon(family):
            require(type(family)==list and all(type(s)==str and 0<len(s)==len(set(s)) and set(s)<=set(NAMES) for s in family),tag)
            sets=set(map(frozenset,family))
            require(len(sets)==len(family),tag)
            return sets
        require(type(case['conflicts'])==list and len(case['conflicts'])==len(BANDS[mode]),tag)
        for j,(x,y) in enumerate(zip(case['conflicts'],target['conflicts'])):
            diag.locate(tag+'.conflicts['+str(j)+']',x,y,'all inclusion-minimal block conflicts')
            require(canon(x)==canon(y),'block conflict at '+str(BANDS[mode][j]))
