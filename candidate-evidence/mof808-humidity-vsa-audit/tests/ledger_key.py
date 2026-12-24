"""Check the whole budget path. Reconstruct the Lagrangian and prove
a uniform curvature bound, without comparing to a particular multiplier."""
import math,itertools
import budget_key as bk

LABELS=bk.NAMES
G=bk.G
FULL=frozenset(LABELS)


def triple(x,tag,params,pause):
    F,d=bk.equation(params,x,pause)
    free=[j for j in range(5) if LABELS[j] in tag]
    return free,F,d


def groups(params):
    costs={}
    bk.derive(params,costs)
    def cluster(entries):
        out=[]
        for ids,sol in sorted(entries.items(),key=lambda e:e[1]['cost']):
            if not out or sol['cost']-out[-1][0]>1e-8:out.append((sol['cost'],{}))
            out[-1][1][frozenset(LABELS[j] for j in ids)]=sol
        return out
    return {k:cluster(v) for k,v in costs.items()}


def minimal(allowed):
    return {s for s in allowed if not any(t<s for t in allowed)}


def families(levels,L):
    return minimal({s for u,D in levels if u<=L for s in D})


def derive(params):
    out={}
    for key,levels in groups(params).items():
        pause=bk.CHOICES[key][0]
        events=[]
        for v,items in levels:
            records=[]
            for support,sol in items.items():
                x=sol['moves']
                I,F,grad=triple(x,support,params,pause)
                free=[i for i in I if abs(x[i])<1-1e-10]
                mu=math.fsum(2*x[i]*grad[i] for i in free)/math.fsum(grad[i]**2 for i in free)
                beta=[mu*grad[i]-2*x[i] if i in I and i not in free else 0. for i in range(5)]
                norm=math.sqrt(math.fsum((2*x[i]-mu*grad[i]+beta[i])**2 for i in I))
                cert=sol['cost']-mu*F+math.fsum(w*u-abs(w) for u,w in zip(x,beta))-.5*norm**2
                records.append(dict(support=sorted(support),moves=x,mu=mu,box=beta,kappa=1.,
                                    residual=norm,lower=cert-1.e-9))
            before=families(levels,v-1e-7)
            at=families(levels,v+1e-7)
            events.append(dict(budget=v,records=records,left=sorted(map(sorted,before)),at=sorted(map(sorted,at))))
        out[key]=events
    return out


def curvature(parameters,ids,mu,kappa):
    """Hess F has only the cross terms among R, T and the common scale.
    It is affine, so simultaneous PSD reduces to PSD at the box corners.
    An LDL factorization tests each restricted matrix."""
    (r,q,a,b),(dr,dq,da,db)=parameters
    n=len(ids)
    for vertex in itertools.product((-1.,1.),repeat=n):
        x=[0.]*5
        for j,t in zip(ids,vertex):x[j]=t
        R=r+dr*x[0]
        T=a+b+da*x[2]+db*x[3]
        W=1+G*x[4]
        c={(0,2):dr*W*da,(0,3):dr*W*db,(0,4):dr*G*T,(2,4):da*R*G,(3,4):db*R*G}
        M=[[2.-kappa if i==j else -mu*c.get((min(i,j),max(i,j)),0.) for j in ids] for i in ids]
        for j in range(n):
            if M[j][j]<=0:return False
            for k in range(j+1,n):
                ratio=M[k][j]/M[j][j]
                for h in range(j+1,n):M[k][h]-=ratio*M[j][h]
    return True


def check(obj,rec,old):
    from verify import fields,require,family,signed
    import diagnostic as d
    params=bk.parameters(rec)
    def vector(x,path):
        d.locate(path,x,'five finite coordinates')
        require(type(x)==list and len(x)==5,path)
        return [signed(z,path) for z in x]
    def proof(rec,tag,support,level,pause):
        X=vector(rec['moves'],tag+'.moves')
        beta=vector(rec['box'],tag+'.box')
        mu=signed(rec['mu'],tag)
        I,F,grad=triple(X,support,params,pause)
        d.locate(tag+'.moves',X,'allowed support and box',1.e-8)
        require(all(abs(x)<=1.+1e-8 if i in I else x==0 for i,x in enumerate(X)),'move outside allowed support')
        d.locate(tag+'.moves',F/60,0.,1.e-9)
        require(abs(F/60)<=1e-9,'balance witness')
        val=math.fsum(x*x for x in X)
        d.locate(tag+'.moves',val,level,1e-6)
        require(abs(val-level)<=1e-6,'attainment')
        gap=math.fsum(abs(abs(w)-w*x) for w,x in zip(beta,X))
        d.locate(tag+'.box',beta,'box sign and complementarity',1.e-6,gap)
        require(all(not w or i in I for i,w in enumerate(beta)) and gap<=1.e-6,'complementarity')
        k=signed(rec['kappa'],tag)
        d.locate(tag+'.kappa',k,'positive curvature over every allowed corner')
        use=k*(1-1.e-9)
        require(use>0. and curvature(params,I,mu,use),'uniform curvature')
        norm=math.hypot(*(2*X[i]-mu*grad[i]+beta[i] for i in I))
        d.locate(tag+'.mu',mu,'joint stationarity',1.e-4,norm)
        require(norm<=1.e-4,'stationarity')
        er=signed(rec['residual'],tag)
        d.locate(tag+'.residual',er,norm,1.e-7)
        require(er>=0 and abs(er-norm)<=1.e-7,'stationarity residual')
        limit=val-mu*F+math.fsum(w*x-abs(w) for w,x in zip(beta,X))-norm**2/(2*use)
        low=signed(rec['lower'],tag)
        d.locate(tag+'.lower',low,limit,'upper slack 1e-8, gap to budget at most 1e-6')
        require(low<=limit+1e-8 and -1e-8<=level-low<=1e-6,'unsupported lower bound')
        return limit
    for name,levels in groups(params).items():
        path='claims.budget_path.'+name
        events=obj[name]
        pause,budgets=bk.CHOICES[name]
        d.locate(path,events,len(levels),'event count')
        require(type(events)==list and len(events)==len(levels),'all critical budgets')
        for i,((true,entries),event) in enumerate(zip(levels,events)):
            lab=path+'['+str(i)+']'
            fields(event,dict.fromkeys(['budget','records','left','at']),lab)
            v=signed(event['budget'],lab)
            d.locate(lab+'.budget',v,true,1.e-6)
            require(0<=v<=5 and abs(v-true)<=1.e-6 and (not i or v>events[i-1]['budget']),'critical value')
            entries_seen=set()
            records=event['records']
            d.locate(lab+'.records',records,len(entries),'one proof per entering support')
            require(type(records)==list and len(records)==len(entries),'support count')
            for j,z in enumerate(records):
                tag=lab+'.records['+str(j)+']'
                fields(z,dict.fromkeys(['support','moves','mu','box','kappa','residual','lower']),tag)
                d.locate(tag+'.support',z['support'],[sorted(x) for x in entries],'exact set')
                S=next(iter(family([z['support']])))
                require(S in entries and S not in entries_seen,'entering support')
                entries_seen.add(S)
                limit=proof(z,tag,S,v,pause)
                if S==FULL:
                    low=old[name]['optimum']['lower']
                    d.locate('claims.timer_budget.'+name+'.optimum.lower',low,limit,'verified certificate +1e-8')
                    require(low<=limit+1.e-8,'unsupported full-box lower bound')
            for key,eps in [('left',-2.e-5),('at',0.),('at',2.e-5)]:
                want=families(levels,true+eps)
                d.locate(lab+'.'+key,event[key],sorted(map(sorted,want)),'closed budget family')
                require(family(event[key])==want,'one-sided event family')
        # Re-evaluate the submitted step function on both sides of all
        # switches, between switches, and at all original discrete budgets.
        levels0=[0.]+[a for a,_ in levels]+[5.]
        tests=[0.,5.,*budgets]+[(x+y)/2 for x,y in zip(levels0,levels0[1:])]
        tests.extend(a+e for a,_ in levels for e in (-2.e-5,2.e-5))
        for cost in tests:
            active=[e for e in events if e['budget']<=cost]
            got=family(active[-1]['at']) if active else set()
            want=families(levels,cost)
            d.locate(path,cost,sorted(map(sorted,want)),'budget replay')
            require(got==want,'budget replay')
