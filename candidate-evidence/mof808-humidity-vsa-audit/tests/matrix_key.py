"""Primal KKT on every candidate face of the four-coordinate fit."""
from math import fsum, sqrt, copysign
from itertools import product
import cov_key

I=range(4)


def dot(x,y):return fsum(u*v for u,v in zip(x,y))


def apply(A,x):return [dot(r,x) for r in A]


def solve(A,b):
    a=[list(r)+[v] for r,v in zip(A,b)]
    for i in range(len(a)):
        j=max(range(i,len(a)),key=lambda k:abs(a[k][i]))
        a[i],a[j]=a[j],a[i]
        a[i]=[v/a[i][i] for v in a[i]]
        for j,row in enumerate(a):
            if j!=i:a[j]=[v-row[i]*u for u,v in zip(a[i],row)]
    return [r[-1] for r in a]


def fit(c,info=False):
    base,D,t,cap=c['matrix']
    a=cov_key.A
    b=cov_key.target(dict(zip(cov_key.AXES,c['eq'])))
    support=dot(list(map(abs,a)),cap)
    if abs(b)>support+1e-10:return None,None
    def inv(x):
        C=[[u+x*v for u,v in zip(r,s)] for r,s in zip(base,D)]
        return [solve(C,[float(i==j) for j in I]) for i in I]
    Q=inv(t)
    if abs(b)>=support-1e-10:
        z=[copysign(h,k*b) for h,k in zip(cap,a)]
        v=apply(Q,z)
        R=sqrt(dot(z,v))
        both=[-dot(v,apply(D,v))/(2*R),0.,0.,0.,0.]
        return [R,z],[both if t>-1 else None,both if t<1 else None]
    def system(q,state):
        fixed=[i for i in I if state[i]]
        free=[i for i in I if not state[i]]
        z=[x*h for x,h in zip(state,cap)]
        mat=[[q[i][j] for j in free]+[-a[i]] for i in free]+[[a[i] for i in free]+[0.]]
        u=solve(mat,[-dot(q[i],z) for i in free]+[b-dot(z,a)])
        for j,f in zip(free,u):z[j]=f
        return z,u[-1],fixed,free,mat
    def face(x):
        q=inv(x)
        for state in product((0,-1,1),repeat=4):
            if all(state):continue
            z,lam,fixed,F,M=system(q,state)
            if any(abs(z[j])>cap[j]+2.e-10 for j in F):continue
            if any(state[j]*(dot(q[j],z)-lam*a[j])>2.e-10 for j in fixed):continue
            return state
        raise ArithmeticError('no stationary face')
    choices=[face(t+u) if -1<=t+u<=1 else None for u in (-1e-5,1e-5)]
    if info:return choices
    results=[]
    for state in choices:
        if state is None:
            results.append(None)
            continue
        z,lam,fixed,F,M=system(Q,state)
        v=apply(Q,z)
        R=sqrt(dot(z,v))
        d=apply(D,v)
        grad=apply(Q,d)
        change=solve(M,[grad[i] for i in F]+[0.])
        dz=[0.]*4
        for i,u in zip(F,change):dz[i]=u
        results.append([-dot(v,d)/(2*R),*dz])
    return [R,z],results
