"""Outcomes only. Read public quantities from matching, trusted scoring copies."""
from math import sqrt,fsum
from verify import fields,require,signed,numeric,normalized
from certificates import vector,size
import timing7,locked_key,shape_key as sk


def agreement(values,tol,tag):
    require(max(values)-min(values)<=tol,tag)


def lag(data,arms,record):
    key=timing7.lag(arms)
    size(data['cells'],key['cells'],'lag partition')
    for i,(cell,answer) in enumerate(zip(data['cells'],key['cells'])):
        fields(cell,answer,'partition')
        for side,s in [('min',1),('max',-1)]:
            w=cell[side]
            a=answer[side]
            tag='lag '+str(i)+' '+side
            fields(w,a,tag)
            x,y=[signed(w[k],tag) for k in ('first_s','last_s')]
            for v,j in ((x,i//3),(y,i%3)):
                require(-45+45*j-1e-6<=v<=45*j+1e-6,tag+' region')
            q=numeric(w['mean'],tag)
            b=signed(w['outer'],tag)
            true=a['mean']
            require(abs(q-timing7.direct(arms,x,y))<=2e-9,tag+' witness')
            require(abs(q-true)<=1e-8 and s*(b-true)<=2e-10 and abs(q-b)<=1e-8,tag+' enclosure')
    size(data['turns'],key['turns'],'turns')
    for w,a in zip(data['turns'],key['turns']):
        fields(w,a,'lag turn')
        s=signed(w['shift_s'],'lag turn')
        require(abs(s-a['shift_s'])<=.0002 and normalized(w['kind'])==a['kind'],'lag classification')
        agreement([numeric(w['mean'],'turn'),a['mean'],timing7.direct(arms,s,s)],2e-9,'turn value')
    q=float(record['si_capacity'])
    h=arms[1][-1]
    t=(fsum(h)/len(h)+float(record['t_regen']))*float(record['rate'])/60
    ok=all(abs(y['mean']-x)<=.0112 for z in key['cells'] for y in z.values() for x in (q,t))
    require(normalized(data['guaranteed'])==('yes' if ok else 'no'),'lag guarantee')


def check_locked(data,key,arms,obs,record):
    W,Z,targets,factors,support,worst,adaptive=locked_key.model(arms,obs,record)
    for mode,bands in locked_key.BANDS.items():
        box=data[mode]
        ref=key[mode]
        fields(box,ref,mode)
        require(abs(numeric(box['adaptive_floor'],mode)-adaptive(mode))<=1e-8,'adjustable floor')
        size(box['trials'],bands,mode+' probes')
        for w,answer,eps in zip([box['floor']]+box['trials'],[ref['floor']]+ref['trials'],[None]+bands):
            tag='lock '+mode+' '+str(eps)
            if answer is None:
                require(w is None,tag+' infeasible')
                continue
            fields(w,answer,tag)
            cost=numeric(w['value'],tag)
            bound=signed(w['lower'],tag)
            d=signed(w['phase_s'],tag)/(60*W)
            F=signed(w['flow_error'],tag)/.04
            B=signed(w['drift'],tag)/.0045
            require(max(abs(d),abs(F),abs(B))<=1+1e-7,tag+' limits')
            achieved=[]
            for j,name in enumerate(['capacity','marker']):
                witness=w[name]
                fields(witness,answer[name],tag)
                r=worst(mode,d,F,B,j)
                achieved.append(r['gap'])
                tau=signed(witness['tau'],tag)
                T=numeric(witness['temperature_K'],tag)
                (cold,ratio),(warm,_)=factors(mode)
                require(cold-1e-6<=T<=warm+1e-6 and abs(tau)<=1/30+1e-9,tag+' realization')
                net=timing7.direct(arms,w['phase_s'],w['phase_s'],tau)
                mu=net*(1+w['flow_error'])*ratio*cold/T-Z*B
                require(abs(numeric(witness['mean'],tag)-mu)<=2e-8,tag+' amount')
                m=arms[1][-1]
                elapsed=fsum(m)*(1+tau)+len(m)*float(record['t_regen'])
                require(abs(numeric(witness['elapsed_min'],tag)-elapsed)<=2e-5,tag+' cumulative duration')
                goal=targets[j][0]+targets[j][1]*tau
                agreement([r['gap'],abs(mu-goal),numeric(witness['gap'],tag)],1e-8,tag+' worst '+name)
            if eps is None:
                actual=max(achieved)
                tol,pad=1e-8,6e-10
            else:
                require(max(achieved)<=eps+1e-8,tag+' simultaneous feasibility')
                actual=d*d+F*F+B*B
                tol,pad=2e-5,1e-6
            agreement([cost,answer['value'],actual],tol,tag+' optimum')
            require(bound<=answer['value']+pad and abs(cost-bound)<=tol,tag+' bound')


def shapes(data,record):
    ref=sk.derive(record)
    q=sk.centers(record)
    for name,items in ref.items():
        local=name=='uniform'
        got=data[name]
        fields(got,items,name)
        for kind,rows in items.items():
            size(got[kind],rows,name+' '+kind)
        for kind in ('nodes','thresholds'):
            for p,a in zip(got[kind],items[kind]):
                tag=name+' '+kind
                if a is None:
                    require(p is None,tag)
                    continue
                fields(p,a,tag)
                vector(p['z'],a['z'],tag,1e-5)
                z=sk.node(q,p['z'],local)
                agreement([numeric(p['radius'],tag),a['radius'],z['radius']],3e-6,tag+' radius')
                agreement([signed(p['value'],tag),a['value'],z['value']],3e-6,tag+' objective')
                vector(p['slopes'],z['slopes'],tag,3e-6)
                vector(p['uptakes'],z['uptakes'],tag,3e-6)
        for j,(p,a) in enumerate(zip(got['pieces'],items['pieces'])):
            tag=name+' piece '+str(j)
            fields(p,a,tag)
            size(p['active'],a['active'],tag)
            require(set(map(normalized,p['active']))==set(a['active']) and
                    normalized(p['limiting'])==a['limiting'],tag+' active')
            for k in ('offset','direction'):vector(p[k],a[k],tag,1e-5)
            lo,hi=[m['radius'] for m in items['nodes'][j:j+2]]
            for u in (0.,.0463,.253,.518,.701,.961,1.):
                r=lo+(hi-lo)*u
                z=sk.vector_at(p,r)
                target=sk.vector_at(a,r)
                vector(z,target,tag,2e-5)
                v=sk.node(q,z,local)
                require(abs(v['radius']-r)<=2e-5 and
                        abs(v['value']-sk.node(q,target,local)['value'])<=1e-5,tag+' shape optimum')


def check(name,obj,key,record,sources):
    if name=='shape_path':return shapes(obj,record)
    folder,bindings=sources
    rows={n:dict(x.split('=',1) for x in w['quote'].split(' | ')[1:]) for n,w in bindings.items()}
    arms=timing7.read(folder,rows)
    if name=='lag_map':lag(obj,arms,record)
    else:check_locked(obj,key,arms,rows,record)
