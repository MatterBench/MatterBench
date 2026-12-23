"""Stand-alone checks on the five CSVs and the deposited coordinates.
Usage: python3 -I audit.py ../data > joint_audit.json
"""
from fractions import Fraction as F
from pathlib import Path
import itertools, sys, math, csv, json

def geometry(folder):
    groups={}
    oxy={}
    for line in (folder/'protein.pdb').read_text().splitlines():
        if line[:6].strip() not in ('ATOM','HETATM') or line[16] not in ' A':continue
        n=int(line[22:26])
        atom=line[12:16].strip()
        pos=tuple(int(line[j:j+8].strip().replace('.',''))for j in (30,38,46))
        if line[21]=='A' and line.startswith('ATOM'):
            groups.setdefault(n,[])
            if line[76:78].strip() in ['N','O'] and atom not in ['N','O','OXT']:groups[n].append(pos)
        if line[21]=='C' and n in (33,37)and atom in ('O1P','O2P','O3P') and line[17:20]=='SEP':
            oxy['D'+str(n+194)+'/'+atom]=pos
    assert len(oxy)==6
    records={k:sorted((sum((j-l)**2 for j,l in zip(v,p)),i)for i in groups for v in groups[i])for k,p in oxy.items()}
    def after(delset):
        return {name:next(d for d,i in table if i not in delset) for name,table in records.items()}
    A=lambda r:math.sqrt(r)/1000
    one={i:after({i})for i in groups}
    first=max(max(v.values())for v in one.values())
    assert all(max(v.values())<=first for v in one.values())
    losses={}
    worst=dict.fromkeys(oxy,0)
    n=0
    for i,j in itertools.combinations(sorted(groups),2):
        n+=1
        for atom,d in after({i,j}).items():
            worst[atom]=max(d,worst[atom])
            if d>first:losses.setdefault(f'{i}+{j}',{})[atom]=A(d)
    peak=max(worst.values())
    return dict(pair_failures=losses,joint_radius_A=A(peak),limiting_oxygens=sorted(k for k,v in worst.items()if v==peak)),dict(
        receptor_positions=len(groups),deletions_tested=n,single_radius_A=A(first),max_squared_milliangstrom=worst)

def lines(folder):
    def table(n):
        with (folder/n).open()as f:return list(csv.DictReader(f))
    def raw(r,channel):
        return F(r[channel+'_flank'])-F(r[channel+'_band'])
    readings={}
    for r in table('peptide_readout.csv'):
        readings.setdefault(r['window'],[]).extend([raw(r,k)for k in ('modified','unmodified')])
    human={}
    for r in table('human_scan.csv'):
        w,c=r['window'],r['condition']
        if c=='blank':k='blank'
        else:
            m,n=r['segment_76'][6],r['segment_212'][8]
            k=c+'/'+{('S','D'):'WT',('A','D'):'S82A',('S','A'):'D220A',('A','A'):'double'}[m,n]
        human.setdefault(w,{})[k]=r
    funcs={'lower':{},'upper':{}}
    def level(r,wt,blank,t):
        def corrected(s):
            return raw(r,s)+t*(F(wt[s+'_flank'])-F(r[s+'_flank']))-raw(blank,s)
        return corrected('myc'),corrected('gst')*raw(r,'input')
    for w,lanes in sorted(human.items()):
        blank=lanes['blank']
        for c in ['basal','stimulated']:
            wt=lanes[c+'/WT']
            mw,gw=level(wt,wt,blank,0)
            assert min(mw,gw)>0
            for name in ('S82A','D220A','double'):
                lab=c+'/'+name
                a,g=level(lanes[lab],wt,blank,0)
                b,h=level(lanes[lab],wt,blank,1)
                assert min(g,h)>0
                key='upper' if lab in ['basal/S82A','stimulated/D220A'] else 'lower'
                funcs[key][w+'/'+lab]=(a*gw,(b-a)*gw,g*mw,(h-g)*mw)
    assert len(human)==len(readings)==27
    return readings,funcs

def eval_at(line,t):
    a,b,c,d=line
    return max(F(0),(a+b*t)/(c+d*t))

def certify(fs,side):
    """Endpoint leaders and a sign certificate over the entire continuum."""
    pick=max if side=='lower'else min
    left,right=[pick(fs,key=lambda name:eval_at(fs[name],t))for t in (0,1)]
    assert left!=right
    def diff(x,y):
        a,b,c,d=fs[x]
        e,f,g,h=fs[y]
        sign=1 if side=='lower' else -1
        return (sign*(a*g-e*c),sign*(a*h+b*g-e*d-f*c),sign*(b*h-f*d))
    def poly(p,t):return p[0]+p[1]*t+p[2]*t*t
    p=diff(left,right)
    assert poly(p,0)>0>poly(p,1)
    # A quadratic of opposite endpoint signs has exactly one root inside.
    l,r=F(0),F(1)
    for _ in range(90):
        t=(l+r)/2
        if poly(p,t)>0:l=t
        else:r=t
    cross=(l+r)/2
    proof_count=0
    for winner,lo,hi in [(left,F(0),r),(right,l,F(1))]:
        assert min(eval_at(fs[winner],lo),eval_at(fs[winner],hi))>0
        for rival in fs:
            if rival in (left,right):continue
            coeff=diff(winner,rival)
            points=[lo,hi]
            if coeff[2]>0:
                vertex=-coeff[1]/(2*coeff[2])
                if lo<vertex<hi:points.append(vertex)
            assert min(poly(coeff,t)for t in points)>0
            proof_count+=1
    def quadrature(n):
        out=0.
        for name,lo,hi in [(left,F(0),cross),(right,cross,F(1))]:
            h=(hi-lo)/n
            out+=float(h)/3*sum((1 if j in (0,n)else 4 if j%2 else 2)*float(eval_at(fs[name],lo+j*h))for j in range(n+1))
        return out
    area=quadrature(128)
    assert abs(area-quadrature(256))<1e-11
    return [dict(source=s,until=float(t),value=float(eval_at(fs[s],t)))for s,t in [(left,cross),(right,F(1))]], area, proof_count

def sensitivity(folder):
    readings,funcs=lines(folder)
    summary={}
    coeffs={}
    for w,signals in sorted(readings.items()):
        assert len(signals)==10
        v=dict(detection_lower=max(x for x in signals if x<40),detection_upper=min(x for x in signals if x>=40))
        for side,pick in [('lower',max),('upper',min)]:
            relevant=[line for name,line in funcs[side].items() if name.split('/')[0]==w]
            v['switch_'+side]=pick(eval_at(f,0)for f in relevant)
            v['uniform_'+side]=pick(eval_at(f,t)for f in relevant for t in [0,1])
        summary[w]=v
    def combine(drop):
        kept=[x for k,x in summary.items() if k not in drop]
        return {k:(min if k.endswith('upper')else max)(x[k]for x in kept) for k in kept[0]}
    base=combine([])
    assert 0<base['uniform_lower']<base['uniform_upper']<1
    changes={}
    for w in summary:
        for k,v in combine([w]).items():
            if base[k]!=v:changes.setdefault(w,{})[k]=float(v)
    # Within-window conflicts force a removal. Remaining constraints form a graph.
    limits=[('uniform',F(1,5)),('detection',F(53))]
    edges=set()
    for x,y in itertools.product(summary,repeat=2):
        if any(summary[x][s+'_upper']-summary[y][s+'_lower']<limit for s,limit in limits):
            edges.add(frozenset([x,y]))
    forced=set.union(set(),*(set(e)for e in edges if len(e)==1))
    initial={e for e in edges if forced.isdisjoint(e)}
    best=len(summary)
    winners=set()
    count=0
    def cover(edges,drop):
        nonlocal best,winners,count
        count+=1
        if len(drop)>best:return
        if not edges:
            if len(drop)<best:best=len(drop);winners=set()
            winners.add(tuple(sorted(drop)))
            return
        # Every cover deletes v or keeps v and deletes its entire neighborhood.
        v=max(sorted(set().union(*edges)),key=lambda x:sum(x in e for e in edges))
        neighbors=set().union(*(e for e in edges if v in e))-{v}
        for new in ({v},neighbors):
            cover({e for e in edges if e.isdisjoint(new)},drop|new)
    cover(initial,forced)
    results=[]
    for drop in sorted(winners):
        v=combine(drop)
        assert all(v[s+'_upper']-v[s+'_lower']>=limit for s,limit in limits)
        results.append(dict(drop=list(drop),**{s:{k:float(v[s+'_'+k])for k in ('lower','upper')}for s,_ in limits}))
    low,a,p=certify(funcs['lower'],'lower')
    high,b,q=certify(funcs['upper'],'upper')
    return dict(switch_profile=dict(lower=low,upper=high),switch_area=b-a,
          uniform_switch={k:float(base['uniform_'+k])for k in ['lower','upper']},
          omission_changes=changes,min_omissions=best,optimal_omissions=results),dict(
          competing_branch_checks=p+q,root_bracket_width=2.**-90,area_upper=b,area_lower=a,
          conflict_edges=len(edges),forced=sorted(forced),search_nodes=count,
          nominal={k:float(v)for k,v in base.items()})
if __name__=='__main__':
    d=Path(sys.argv[1])
    geo,gs=geometry(d)
    sens,checks=sensitivity(d)
    print(json.dumps(dict(geometry=gs,certificates=checks,additional_fields={**geo,**sens}),indent=2,sort_keys=True))
