"""Recheck the archived single frames with GROMACS sasa and coordinate distances."""
from pathlib import Path
import csv, hashlib, json, math, os, statistics, subprocess, tempfile

base = Path(__file__).resolve().parent
os.chdir(base)
data = base.parents[1]/'environment'/'data'
if not data.is_dir(): data=Path('/workspace/data')
for name, checksum in json.loads(Path('inputs.json').read_text())['sha256'].items():
    assert hashlib.sha256((data/name).read_bytes()).hexdigest() == checksum
for name, checksum in json.loads(Path('records.json').read_text()).items():
    if not name.endswith('.log'):
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == checksum

AA = dict(zip('ALA ARG ASN ASP CYS GLN GLU GLY HIS ILE LEU LYS MET PHE PRO SER THR TRP TYR VAL'.split(),
              'ARNDCQEGHILKMFPSTWYV'))
def table(path):
    with path.open() as f:
        return list(csv.DictReader(f))
seq = {r['id']: r['sequence'] for n in ['reference.csv','candidates.csv'] for r in table(data/n)}
runs = {(r['id'],r['seed']): r for r in table(Path('runs.csv'))}
sites = {34,41,42,44,111}
side_exclude = {'N','CA','C','O','OXT','OT1','OT2'}
hyd = 'VIFWLAMY'
def write(name, rows):
    with open(name, 'w', newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def calc(path, label, seed):
    coords, res, lines, serial = {}, {}, [], {}
    for s in path.read_text().splitlines():
        if not s.startswith('ATOM  ') or s[16] not in (' ', 'A'): continue
        a=s[12:16].strip()
        if a.lstrip('0123456789').startswith('H'): continue
        i=int(s[22:26])
        res[i]=AA[s[17:20].strip()]
        coords[i,a]=tuple(float(s[j:j+8]) for j in (30,38,46))
        serial[i,a]=len(lines)+1
        lines.append(s[:6]+f'{len(lines)+1:5d}'+s[11:])
    assert ''.join(res[i] for i in range(1,122))==seq[label]
    assert len(coords)==len(lines)
    side = {i:[k for k in coords if k[0]==i and k[1] not in side_exclude] for i in res}
    allres = {i:[k for k in coords if k[0]==i] for i in res}
    def shortest(left, right):
        return min((math.dist(coords[a],coords[b]),a,b) for a in left for b in right)
    near = []
    for i in (34,42,111):
        for j in res:
            if abs(i-j)<=2: continue
            d,u,v=shortest(side[i],allres[j])
            if d<4.5:near.append(dict(id=label,seed=seed,site=i,partner=res[j]+str(j),site_atom=u[1],partner_atom=v[1],A=round(d,3)))
    partners34={r['partner'] for r in near if r['site']==34}
    if seed: assert len(partners34)==int(runs[label,seed]['contacts34'])
    def d(i,j):
        return round(shortest(side[i],side[j])[0],3)
    row=dict(id=label,seed=seed,contacts34=len(partners34),F_or_V34_Y108_A=d(34,108),
             pos34_I105_A=d(34,105),pos34_111_A=d(34,111),pos42_111_A=d(42,111))
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        (tmp/'heavy.pdb').write_text('\n'.join(lines+['TER','END','']))
        p=subprocess.run(['gmx','sasa','-s','heavy.pdb','-f','heavy.pdb','-surface','all',
                          '-probe','0.14','-ndots','960','-nopbc','-normpbc','-xvg','none',
                          '-oa','by_atom.xvg','-o','area.xvg'],cwd=tmp,text=True,capture_output=True)
        if p.returncode: raise RuntimeError(p.stderr[-1200:])
        areas={int(float(s.split()[0])):100*float(s.split()[1]) for s in
               (tmp/'by_atom.xvg').read_text().splitlines() if s.strip() and s.strip()[0].isdigit()}
        assert set(areas)==set(serial.values())
    def area(keys):
        return round(sum(areas[serial[k]] for k in keys),2)
    row['hyd_sites_A2']=area(k for i in sorted(sites) if res[i] in hyd for k in side[i])
    for i in (34,42,44,111):
        row[f'side{i}_A2']=area(side[i])
    row['hyd_loop94_110_A2']=area(k for i in range(94,111) if res[i] in hyd for k in side[i])
    row['all_site_sidechain_C_A2']=area(k for i in sites for k in side[i] if k[1].startswith('C') and not (res[i]=='R' and k[1]=='CZ'))
    for i in [42,111]:
        row[f'guanidinium{i}_A2']=''
        row[f'nearest_acidic_O_{i}_A']=''
        row[f'oxygen_neighbors_{i}']=''
        if res[i]=='R':
            nit=[k for k in side[i] if k[1] in ('NE','NH1','NH2')]
            row[f'guanidinium{i}_A2']=area(nit+[(i,'CZ')])
            acids=[k for k in coords if k[1] in ('OE1','OE2','OD1','OD2') and res[k[0]] in 'DE']
            row[f'nearest_acidic_O_{i}_A']=round(shortest(nit,acids)[0],3)
            close=[]
            for j in res:
                if j==i:continue
                ox=[k for k in allres[j] if k[1].startswith('O')]
                dist,at,bt=shortest(nit,ox)
                if dist<=3.5:close.append(f'{res[j]}{j}.{bt[1]}@{dist:.2f}')
            row[f'oxygen_neighbors_{i}']=' '.join(close)
    return row,near

allrows,nearby=[],[]
for p in [data/'parent.pdb',*sorted(Path('work').glob('*/solved.pdb'))]:
    label,seed=('A01','') if p.name=='parent.pdb' else p.parent.name.split('_')
    row,near=calc(p,label,seed)
    allrows.append(row)
    nearby.extend(near)
assert len(allrows)==31
write('geometry.csv',allrows)
write('contacts.csv',nearby)
summaries=[]
for label in seq:
    rs=[r for r in allrows if r['id']==label and r['seed']]
    assert len(rs)==3
    summaries.append(dict(id=label,**{c:round(statistics.mean(r[c] for r in rs),2) if rs[0][c]!='' else ''
                         for c in list(rs[0])[2:] if not c.startswith('oxygen_neighbors_')}))
write('summary.csv',summaries)
