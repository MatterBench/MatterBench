"""Integrate the measured plot traces under an explicit nominal outlet model."""
import csv
from bisect import bisect_left,bisect_right
from statistics import fmean
from math import fsum

R=0.08205736608


def table(folder,name,series,sort):
    lines=(folder/name).read_text(encoding='ascii').splitlines()
    return sorted([(r,line) for r,line in zip(csv.DictReader(lines),lines[1:])
                   if r['series']==series],key=lambda z:int(z[0][sort]))


def panel(folder,axes,threshold,role,evidence,windows=False):
    data=table(folder,'outlet.csv',axes['series'],'x_px')
    clock=table(folder,'clocks.csv',axes['series'],'cycle')
    t=[float(r['elapsed_min']) for r,l in data]
    c=[float(r['outlet_CO2_pct'])/100 for r,l in data]
    dt=float(axes['t_tick_min'])/(int(axes['x_tick'])-int(axes['x_zero']))
    h=[float(r['ads_min']) for r,l in clock]
    k=[j for j in range(1,len(c)) if c[j-1]<threshold<=c[j]]
    assert len(k)==len(h)
    e=[t[j-1]+(t[j]-t[j-1])*(threshold-c[j-1])/(c[j]-c[j-1]) for j in k]
    for suffix,file,quotation in [('marker','clocks.csv',clock[0][1]),('trace','outlet.csv',data[k[0]][1])]:
        evidence.append(dict(role=role+'_'+suffix,source=file,quote=quotation))

    def concentration(x):
        j=bisect_right(t,x)
        assert 0<j<len(t)
        return c[j-1]+(c[j]-c[j-1])*(x-t[j-1])/(t[j]-t[j-1])

    def integral(start,end,feed):
        knots=[start]+t[bisect_right(t,start):bisect_left(t,end)]+[end]
        return fsum((y-x)*(feed-(concentration(x)+concentration(y))/2)
                    for x,y in zip(knots,knots[1:]))

    if windows:
        return t,c,h,e,dt,concentration,integral

    def areas(feed,delta):
        return [integral(x+dt*delta-d,x+dt*delta,feed) for x,d in zip(e,h)]

    def span(feed):
        # A shared shift changes each clipped trapezoidal area piecewise
        # quadratically. Within each piece the derivative of the sum is
        # affine. Test all knots and interior zeros of that derivative.
        knots={-1.,1.}
        for x,d in zip(e,h):
            for base in (x,x-d):
                for u in t[bisect_right(t,base-dt):bisect_left(t,base+dt)]:
                    knots.add((u-base)/dt)
        def slope(s):
            return fsum(concentration(x+s*dt-d)-concentration(x+s*dt) for x,d in zip(e,h))
        order=sorted(knots)
        slopes=list(map(slope,order))
        candidates={-1.,1.}
        for left,right,a,b in zip(order,order[1:],slopes,slopes[1:]):
            if a==0:
                candidates.add(left)
            if a*b<0:
                candidates.add(left+(right-left)*a/(a-b))
        values=[fmean(areas(feed,s)) for s in candidates]
        return min(values),max(values)
    return fmean(h),areas,span


def audit(folder,select,evidence,v,sample,blank,column,process):
    op=select('operating','Operating conditions',mode='VSA',bed=sample['bed'])
    pa=select('sample_axes','Trace',bed=sample['bed'])
    pb=select('control_axes','Trace',bed=blank['bed'])
    sw=float(sample['switch_CO2_pct'])/100
    a,sa,sa_range=panel(folder,pa,sw,'sample',evidence)
    b,sb,sb_range=panel(folder,pb,sw,'control',evidence)
    f=float(column['CO2_pct'])/100
    m=float(column['mass_g'])
    # The downstream flow is regulated. Under conservation of all other
    # gas the inlet flow at outlet fraction y is Fout*(1-y)/(1-f).
    k=float(column['through_bed_sccm'])/(R*273.15*(1-f))
    bg=[k*x for x in sb(f,0)]
    net=[(k*x-fmean(bg))/m for x in sa(f,0)]
    elapsed=a+float(v['t_regen'])
    timed=elapsed*float(v['rate'])/60
    q=float(v['si_capacity'])
    u=fmean(net)
    band=(max(q,timed)-.010,min(q,timed)+.010)
    nominal=dict(sample_mean_ads_min=a,control_mean_ads_min=b,
                 control_mmol_bed=bg,net_mmolg=net,control_mean_mmol_bed=fmean(bg),
                 net_mean_mmolg=u,integrated_rate_mmolg_h=60*u/elapsed,
                 timed_mean_mmolg=timed,capacity_gap_mmolg=abs(u-q),rate_gap_mmolg=abs(u-timed),
                 control_gap_mmol_bed=fmean(bg)-float(process['mean_CO2_mmol_bed_cycle']),
                 verdict='consistent' if band[0]<=u<=band[1] else 'inconsistent')
    s0,s1=sa_range(f)
    b0,b1=sb_range(f)
    tlo,thi=[float(t)+273.15 for t in op['T_C'].split('-')]
    flow=float(op['flow_mL_min'])*float(op['pressure_atm'])/(R*(1-f))
    cases={'standard':(k,k),'ambient':(flow/thi,flow/tlo)}
    spans={}
    control=[]
    for mode,(low,high) in cases.items():
        bounds=[(s0-b1)*low/m,(s1-b0)*high/m]
        l,r=bounds
        control.extend([b0*low,b1*high])
        spans[mode+'_net_range_mmolg']=bounds
        spans[mode+'_rate_range_mmolg_h']=[60*x/elapsed for x in bounds]
        spans[mode+'_coverage']=('all' if band[0]<=l<=r<=band[1] else 'none'
                                 if max(l,band[0])>min(r,band[1]) else 'some')
    ref=float(process['mean_CO2_mmol_bed_cycle'])
    spans['control_hull_mmol_bed']=[min(control),max(control)]
    spans['control_position']='below' if ref<min(control) else 'above' if ref>max(control) else 'inside'
    return dict(cycle_integration=nominal,registration=spans)
