"""Deterministic de-identification of matched NMR deposits."""
from source import *
import random,hashlib,gzip
out=Path('data')
out.mkdir(exist_ok=True)
def write(n,head,obs,shuffle=False):
    if shuffle:rng.shuffle(obs)
    with (out/n).open('w',newline='')as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(head.split());w.writerows(obs)
def sha(n):return hashlib.sha256(Path(n).read_bytes()).hexdigest()
def main():
    coords=[];pools=[];signals=[];dist=[];contacts=[];back={}
    for k in 'efgh':
        code='4a4'+k
        bmr=str(18005+'efgh'.index(k))
        panel,first={'e':('B',2),'g':('D',1),'f':('C',1),'h':('A',2)}[k]
        reader='SMN' if k in 'eg' else 'SPF30'
        state='sDMA' if k in 'ef' else 'aDMA'
        m,seq,s,rs,ms=inp(k)
        assert 'PDB  '+code.upper() in Path('raw/'+bmr+'.str').read_text()
        assert 'RELATED ID: '+bmr in Path('raw/'+code+'.pdb').read_text()
        # Only one-member proton rows from the NOE section are retained.
        nr=Path('raw/'+code+'.mr').read_text().split('save_distance_constraint_list',1)[1].split('save_',1)[0]
        assert 'Constraint_type   NOE' in nr
        assert len(seq)==64
        masked=[i for i in sorted(seq)if all((i,x) in m and (i,x)in s for x in ('H','HA','N'))]
        rng.shuffle(masked)
        ids={p:'U%02d'%(j+1) for j,p in enumerate(masked)}
        for p in sorted(seq):
            pools.append((panel,reader,p,seq[p],'masked'if p in ids else 'fixed'))
            ids.setdefault(p,'R'+str(p))
            if all((p,x)in s for x in ('H','N')):
                signals.append((panel,ids[p],s[p,'H'],s[p,'N'],s.get((p,'HA'),'')))
        for i,a,j,b,h in rs:
            x,y=(ids[i],a),(ids[j],b)
            if rng.random()<.5:x,y=y,x
            dist.append((panel,*x,*y,h))
        for i,a,l,h in ms:contacts.append((panel,ids[i],a,'M1' if l==first else 'M2',h))
        for (i,a),v in sorted(m.items()):
            if i==0:
                if not a.startswith(('HC1','HC2','HQ1','HQ2')):continue
                a=('X'if a[2]=='1'else 'Y')+a[3]
            elif not a.startswith('H'):continue
            assert len(v)==20
            for t,p in enumerate(v,1):coords.append((reader,state,t,i,a,*p))
        paths={code+'.pdb':f'https://files.rcsb.org/download/{code.upper()}.pdb',code+'.mr':f'https://files.rcsb.org/download/{code.upper()}.mr',bmr+'.str':f'https://bmrb.io/ftp/pub/bmrb/entry_directories/bmr{bmr}/bmr{bmr}_3.str'}
        back[panel]=dict(pdb=code.upper(),bmrb=bmr,reader=reader,ligand=state,m1='XY'[first-1],positions=masked,backbone=len(rs),methyl=len(ms),
                         sources={n:dict(url=url,sha256=sha(Path('raw')/n))for n,url in paths.items()})
    write('residues.csv','panel reader residue type status',sorted(pools))
    write('shifts.csv','panel spin H_ppm N_ppm HA_ppm',signals,True)
    write('backbone.csv','panel spin1 atom1 spin2 atom2 upper_A',dist,True)
    write('methyl.csv','panel spin atom methyl upper_A',contacts,True)
    write('coordinates.csv','reader ligand model residue atom x y z',sorted(coords))
    evidence=dict(doi='https://doi.org/10.1038/nsmb.2185',panels=back,sha256={f.name:sha(f)for f in sorted(out.glob('*.csv'))})
    Path('manifest.json').write_text(json.dumps(evidence,indent=2,sort_keys=True)+'\n')
if __name__=='__main__':
    rng=random.Random(6122207)
    main()
