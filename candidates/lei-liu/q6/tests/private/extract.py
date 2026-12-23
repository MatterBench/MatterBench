"""Derive summary readings and an independent source-ordered reference from the four named images."""
from probe import *
from pathlib import Path
import csv,json,random
out=Path('data')
out.mkdir(exist_ok=True)
rng=random.Random(625)
def export(name,rows):
    rng.shuffle(rows)
    with (out/(name+'.csv')).open('w',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(rows[0]),lineterminator='\n'); w.writeheader(); w.writerows(rows)
def change(sequence,start,*indices):
    row=list(sequence)
    for i in indices:
        assert row[i-start] in 'DSTGFL'
        row[i-start]='A'
    return ''.join(row)
def segment(*positions):return change('AASTSTEGSDDGFLDMLD',217,*positions)
core=['blank','WT','D226A','D227A','G228A','F229A','L230A','D231A']
human=['blank','WT','S82A','D220A','double','WT','S82A','D220A','double']
pairs=[('A',21,'12 16','W',0,1),('B',19,'4 7','K',1,2),('C',26,'15 19','W',2,3),('D',27,'17','J',0,2),('D',27,'11','J',0,1)]
def channel(b,keys,j):
    row={}
    for lab,x in zip(['myc','gst','input'],keys):
        row[lab+'_flank'],row[lab+'_band']=b[x][j][:2]
    return row
def index(rows,split=False):
    a=np.array([[r[c+'_flank']-r[c+'_band']for c in ['myc','gst','input']]for r in rows])
    m,g,i=a[1:].T
    assert min(g-a[0,1])>0 and min(i)>0
    raw=np.maximum(0,m-a[0,0])/((g-a[0,1])*i)
    if split:raw=raw.reshape((2,4))
    return raw/raw[...,0:1]
# Kanemori et al., Fig. 3A, visually read vertical edge positions and upper SD caps.
bars=[('WT',149,158,308.5,226,204.5),('S219A',185,194,310.5,295.5,286.5),
 ('T220A',221,230,309.5,241.5,224),('S221A',256,266,310.5,248.5,232.5),
 ('T222A',292,302,310.5,288,276.5),('S225A',330,340,310,249,232.5)]
def barcalc(t):
    b,h,c=t.T
    return (b-h)/(b[0]-h[0]),((326.5-b)>=.7*(326.5-b[0])) & (c>2*h[0]-c[0])
def main():
    packets=[];basal=[];conditions=[];labels=[];ip=[];ratios=[];signals=[]
    for t,(dx,w,dy) in enumerate(itertools.product([-1,0,1],repeat=3),1):
        tag=f'W{t:02}'
        labels.append([tag,dx,w,dy])
        b={k:measure(k,dx,w,dy)for k in panels}
        z=[]
        for p,n,s,x,i,j in pairs:
            f,v=b[x][i][:2];g,u=b[x][j][:2]
            packets.append(dict(window=tag,panel=p,length=n,modified_indices=s,unmodified_flank=f,unmodified_band=v,modified_flank=g,modified_band=u))
            z.append([f-v,g-u])
        signals.append(z)
        rows=[]
        for j,k in enumerate(core):
            seq='blank' if j==0 else segment() if j==1 else segment(224+j)
            rows.append(dict(window=tag,segment=seq,**channel(b,('IP','GST','IN'),j)))
        basal.extend(rows);ip.append(index(rows))
        rows=[]
        for j,k in enumerate(human):
            left='blank' if not j else change('SSESTDSGF',76,*([82] if k in ['S82A','double'] else []))
            right='blank' if not j else change('SDEDDGFVDLLD',212,*([220] if k in ['D220A','double'] else []))
            rows.append(dict(window=tag,condition='blank' if not j else 'basal' if j<5 else 'stimulated',segment_76=left,segment_212=right,**channel(b,('HP','HG','HI'),j)))
        ratios.append(index(rows,True));conditions.extend(rows)
    export('peptide_readout',packets);export('basal_scan',basal);export('human_scan',conditions)
    export('condition_scan',[dict(segment=segment() if k=='WT' else segment(int(k[1:-1])),basal_top_y=b,stimulated_top_y=h,stimulated_upper_SD_y=c) for k,x1,x2,b,h,c in bars])
    ip=np.array(ip);hr=np.array(ratios);z=np.array(signals)
    above=z>=40
    mask=np.array([[0,1],[1,1],[0,1],[0,1],[0,0]],bool)
    assert np.all(above==mask) and np.all(z[:,1,1]>=1.2*z[:,1,0])
    det=[float(z[~above].max()),float(z[above].min())]
    assert np.all(ip[:,1:].argmax(axis=1)==4)
    assert np.all(hr[:,0,1]>hr[:,0,2]) and np.all(hr[:,1,1]<hr[:,1,2])
    keep=np.array([[1,1,0,0],[1,0,1,0]],bool)
    bounds=[float(hr[:,~keep].max()),float(hr[:,keep].min())]
    assert 0<bounds[0]<bounds[1]<1
    ts=np.array([r[3:] for r in bars]);cf,weak=barcalc(ts)
    sensitivity=[]
    for i in range(1,len(ts)):
        vals=[]
        for off in itertools.product([-1,0,1],repeat=6):
            temp=ts.copy();temp[0]+=off[:3];temp[i]+=off[3:]
            f,cond=barcalc(temp)
            assert cond[i]==weak[i]
            vals.append(f[i])
        sensitivity.append([bars[i][0],min(vals),max(vals)])
    def stats(a,names):
        return {k:[float(x)for x in (v.min(),np.median(v),v.max())]for k,v in zip(names,a.T)}
    summary=dict(window_definitions=labels,ordered_peptide_contrasts=np.median(z,0).tolist(),detection_bounds=det,
        core=stats(ip,core[1:]),human_basal=stats(hr[:,0,:],human[1:5]),human_stimulated=stats(hr[:,1,:],human[1:5]),
        switch_bounds=bounds,response={v[0]:float(x)for v,x in zip(bars,cf)},blunted=[v[0]for v,x in zip(bars,weak)if x])
    check=dict(profile_trials=len(labels),contrast_min=z.min(0).tolist(),contrast_max=z.max(0).tolist(),
         enhancement_range=[float(fn(z[:,1,1]/z[:,1,0]))for fn in (np.min,np.max)],
         edge_trials_per_mutant=3**6,increment_range=sensitivity,core_all_winners='L230A',width=bounds[1]-bounds[0])
    for name,obj in [('readings',summary),('robustness',check)]:
        Path(name+'.json').write_text(json.dumps(obj,indent=2)+'\n')
if __name__=='__main__':main()
