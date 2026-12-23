from pathlib import Path
from collections import defaultdict,Counter
import math,statistics,sys,itertools,csv,json
def inp(k):
 f=Path('raw/4a4'+k)
 m=defaultdict(list)
 seq={}
 for l in f.with_suffix('.pdb').read_text().splitlines():
    tag=l[:6].strip()
    if tag in ('ATOM','HETATM'):
        a=l[12:16].strip()
        i=int(l[22:26])
        if tag=='ATOM':seq[i]=l[17:20]
        else:i=0
        m[i,a].append(tuple(float(l[x:x+8])for x in (30,38,46)))
 p0=min(seq)-1
 shifts={}
 for l in Path('raw/'+str(18005+'efgh'.index(k))+'.str').read_text().splitlines():
    t=l.split()
    if len(t)==24 and t[0].isdigit() and t[2:4]==['1','1'] and t[-1]=='1' and t[7] in ('H','N','HA','CA','CB'):
        assert seq[int(t[18])]==t[6]
        shifts[int(t[18]),t[7]]=float(t[10])
 intra=[]; methyl=[]
 for l in f.with_suffix('.mr').read_text().split('save_distance_constraint_list',1)[1].split('save_',1)[0].splitlines():
    t=l.split()
    if len(t)<31 or not t[0].isdigit() or t[10]!='H' or t[20]!='H' or t[2]!='.':continue
    i=int(t[7])+p0 if t[4]=='1' else 0
    j=int(t[17])+p0 if t[14]=='1' else 0
    a,b=t[9],t[19]
    if i:assert seq[i]==t[8],(i,t)
    if j:assert seq[j]==t[18]
    if not i:i,j,a,b=j,i,b,a
    if not i or i==j:continue
    if not j and b in ('MQ1','MQ2'):methyl.append((i,a,int(b[-1]),float(t[28])))
    if j and a in ('H','HA')and b in ('H','HA'):
        intra.append((i,a,j,b,float(t[28])))
 return m,seq,shifts,intra,methyl

def d6(a,b):
 return sum(math.dist(x,y)**-6 for x,y in zip(a,b))/len(a)
if __name__=='__main__':
 for k in 'efgh':
    m,seq,s,rs,ms=inp(k)
    print(k,len(seq),len(s),len(rs),len(ms),list(a for i,a in m if i==0 and a.startswith(('HQ','HC1','HC2'))),len(m[100,'H']))
    print('missing',set((i,a)for i,a,j,b,u in rs if not m[i,a]),set((j,b)for i,a,j,b,u in rs if not m[j,b]))
    v=sorted([(round(d6(m[i,a],m[j,b])**(-1/6)-u,3),i,a,j,b)for i,a,j,b,u in rs if m[i,a] and m[j,b]],reverse=True)
    print(v[:5],sum(x[0]>0 for x in v))
    print(' '.join(str(i)+':'+str(n)for i,n in sorted(Counter(v for i,a,j,b,u in rs for v in (i,j)).items()) if n<4))
    print('uns',[(i,a)for i,a,_,_ in ms if not m[i,a]])
