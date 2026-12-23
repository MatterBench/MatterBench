import json,math
from pathlib import Path
D={}
for l in Path('parent_model.pdb').read_text().splitlines():
 if l[:6].strip()=='ATOM' and l[21]=='A' and l[76:78].strip()!='H':
    D.setdefault(int(l[22:26]),{})[l[12:16].strip()]=tuple(float(l[i:i+8]) for i in (30,38,46))
fmt={}
for i in [71,84,61,165,29,19,79,6,183,113,144,102,194,8,145,167,114]:
    r=D[i]
    contacts={}
    for j,atoms in D.items():
        if abs(i-j)<=1:continue
        dist,b,c=min((math.dist(x,y),b,c)for b,x in r.items()if b not in {'N','C','O','CA','CB'}for c,y in atoms.items())
        if dist<4.5:contacts[j]=[b,c,round(dist,3)]
    fmt[i]=contacts
Path('contacts.json').write_text(json.dumps(fmt,indent=1))
