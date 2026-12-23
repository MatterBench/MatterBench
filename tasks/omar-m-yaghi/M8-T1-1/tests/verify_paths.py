"""Certify alternative isolating brackets and monotonic gaps, using
exact rational arithmetic for all numerical certificate decisions."""
from fractions import Fraction
from pathlib import Path
from functools import lru_cache
from math import comb,lcm
import json, re

def require(test,what):
    if not test:raise ValueError("calibration proof: "+what)

def rational(v):
    require(type(v) in (int,float,str),"decimal expected")
    text=str(v)
    require(bool(re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?',text)),"invalid decimal")
    return Fraction(text)

def sign(z):
    return int(z>0)-int(z<0)

def exact_at(p,x):
    # Homogeneous Horner with integer numerator and positive denominator.
    a=x.numerator;b=x.denominator
    s=p[-1];d=1
    for y in reversed(p[:-1]):
        d*=b
        s=s*a+y*d
    return sign(s)

def compare_root(slot,x):
    a,b,p=slot
    if x<a:return -1
    if x>b:return 1
    if a==b:return 0
    # A simple factor has just one zero in this isolating interval.
    return exact_at(p,x)*exact_at(p,b)

def bernstein(p,l,h):
    # Bound the polynomial on the whole interval. Positive scaling of
    # each Bernstein coefficient preserves the sign test.
    n=len(p)-1
    d=lcm(l.denominator,h.denominator)
    a=int(l*d);w=int(h*d)-a
    terms=[p[j]*d**(n-j) for j in range(n+1)]
    coeff=[w**i*sum(terms[j]*comb(j,i)*a**(j-i) for j in range(i,n+1)) for i in range(n+1)]
    return [sum(coeff[i]*comb(n-i,j-i) for i in range(j+1)) for j in range(n+1)]

def enclosed(p,l,h,direction):
    # Prove a strict sign throughout the open gap by exact interval
    # bounds. Endpoint coefficients may vanish at rational contacts.
    stack=[(l,h,0)]
    while stack:
        a,b,level=stack.pop()
        c=bernstein(p,a,b)
        if direction==1 and min(c)>=0 and max(c)>0:continue
        if direction==-1 and max(c)<=0 and min(c)<0:continue
        require(level<140,"invalid stored range bound")
        m=(a+b)/2
        stack.extend([(a,m,level+1),(m,b,level+1)])

@lru_cache(None)
def tables():
    return json.loads((Path(__file__).parent/'isolations.json').read_bytes())

@lru_cache(None)
def verified(name,key):
    row=tables()[name][key]
    roots=[]
    for a,b,p in row['roots']:
        l,h=Fraction(a),Fraction(b)
        require(0<=l<=h<=1 and (not roots or l>roots[-1][1]),"invalid root order")
        require((l==h and exact_at(p,l)==0) or exact_at(p,l)*exact_at(p,h)<0,"unverified root")
        if l!=h:
            deriv=bernstein([i*x for i,x in enumerate(p) if i],l,h)
            require(min(deriv)>0 or max(deriv)<0,"isolator is not monotone")
        roots.append((l,h,p))
    for j,parts in enumerate(row['gaps']):
        for values in parts.values():
            for poly,want in values:
                enclosed(poly,roots[j][1],roots[j+1][0],want)
    return roots,row['gaps']

def certify(got,ref):
    require(isinstance(got,dict) and set(got)==set(ref),"campaign mismatch")
    for name,case in ref.items():
        for key,truth in case['paths'].items():
            obj=got[name]['paths'][key]
            events=obj['events'];spans=obj['spans']
            roots,parts=verified(name,key)
            require(len(events)==len(roots)==len(spans)+1,"missing event or gap")
            boxes=[]
            for j,(e,slot) in enumerate(zip(events,roots)):
                require(type(e['bracket']) is list and len(e['bracket'])==2,"bracket expected")
                a,b=map(rational,e['bracket'])
                require(0<=a<=b<=1 and b-a<=Fraction(1,10**6),"invalid bracket width")
                require(not boxes or boxes[-1][1]<a,"brackets overlap")
                require(compare_root(slot,a)<=0 and compare_root(slot,b)>=0,"bracket misses event")
                boxes.append((a,b))
            for j,u in enumerate(spans):
                probe=rational(u["probe"])
                require(boxes[j][1]<probe<boxes[j+1][0],"probe outside certified gap")
                for m,polys in parts[j].items():
                    for field,(p,expected) in zip(("signs","trend"),polys):
                        require(exact_at(p,probe)==expected==u[field][m],"sign or monotonicity mismatch")
