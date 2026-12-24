"""Independent forward verification on 96 joint controller/instrument states."""
import numpy as np
from scipy.optimize import linprog


def scenario(cfg,route,appointment):
    V=np.eye(3)
    mask=np.eye(32)[0]
    state=np.broadcast_to(mask[None,None,:,None]*V[None,:,None,:],(16,3,32,3)).copy()
    cost=np.zeros((16,3))
    active=np.arange(32)//8
    fee=np.asarray(cfg['fees'])[active]
    kernel=np.array(cfg['kernel']).reshape(16,4,3,2,3)
    for t in range(13):
        if t==appointment:
            mass=state.sum(axis=3).reshape(16,3,8,4).sum(axis=3)
            state.fill(0)
            state[:,:,::4,0]=mass
            cost+=cfg['wash']
        cost+=state.sum(axis=-1)@fee
        out=np.zeros_like(state)
        for g in range(4):
            for b in range(2):
                source=slice(8*g,8*g+8)
                destinations=route[b][source]
                out[:,:,destinations,:]+=np.einsum('xijk,xkl->xijl',state[:,:,source],kernel[:,g,:,b])
        state=out
    p=state.sum(axis=-1)
    assert np.max(abs(p.sum(axis=-1)-1))<1e-12
    plans=np.tile([0,0,0,0,1,1,2,2],4)
    def average(name):
        return np.einsum('xij,xj->xi',p,np.array(cfg[name])[:,plans])
    return average('value')-cost,average('over')


def expanded(a,cfg,route):
    base,_=scenario(cfg,route,-1)
    cases=[scenario(cfg,route,s) for s in [11,12]]
    net,over=map(np.asarray,zip(*cases))
    lift=net-base
    eq=np.tile(a.constraints,(1,2))
    values=[]
    proofs=[]
    for target in (lift,-lift,over,-over):
        q=linprog(target.ravel(),A_eq=eq,b_eq=a.margins,method='highs-ipm')
        assert q.success
        f=q.eqlin.marginals
        gap=abs(q.fun-f@a.margins)
        assert gap<1e-9 and np.max(eq.T@f-target.ravel())<1e-9
        assert np.max(abs(eq@q.x-a.margins))<1e-10
        proofs.append(dict(primal=q.x.reshape(2,16,3).tolist(),dual=f.tolist(),gap=float(gap)))
        values.append(float(q.fun)*(1 if len(values)%2==0 else -1))
    # Restricted comparators use either a fixed appointment or separately minimized laws.
    fixed=[(a.worst(row)[0],-a.worst(-row)[0]) for row in lift]
    pooled=[a.worst(x)[0]-a.worst(base)[0] for x in net]
    return dict(bounds=values,proof=proofs,fixed=fixed,separate=pooled)
