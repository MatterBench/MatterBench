"""Independent replay by joint transition operators on 96 address/instrument pairs."""
import csv
from fractions import Fraction as F
import numpy as np


def parse(data,filename):
    states = sorted(data["state_weights"])
    modes = data["drift_states"]
    order = [h["name"] for h in modes]
    rules = data["rules"]
    amounts = {}
    for row in data["entries"]:
        g = row["substrate"]
        ratio = F(str(row["anti_syn"]))
        anti = F(rules["feed_umol"]*row["yield_pct"],100)*ratio/(ratio+1)
        for b in "01":
            z = [F(a,t if b=="1" else 1) for a,t in zip(row["areas"],data["references"][g])]
            amounts[g,row["cat"],b] = anti*max(z)/sum(z),anti*min(z)/sum(z)
    gain = [float(amounts[g,"S",b][0]-amounts[g,"O",b][0]) for g in "ABCD" for b in "01"]
    kernel,values,over = [],[],[]
    for state in states:
        transitions = []
        for g,b in zip("ABCD",state):
            block = []
            for j,h in enumerate(modes):
                p0 = h["specificity"] if b=="0" else 1-h["sensitivity"]
                block.append([u*q for r,u in zip("01",[p0,1-p0])
                              for q in data["drift_transition"][g][r][j]])
            transitions.append(block)
        kernel.append(transitions)
        v,l = [],[]
        for plan in ["SOOO","SOOS","SSOO"]:
            selected = [amounts[g,c,b] for g,c,b in zip("ABCD",plan,state)]
            outside = int(sum(pair[1] for pair in selected)>F(str(rules["limit_umol"]))+F(1,10**12))
            v.append(float(sum(x[0]*price for x,price in zip(selected,[1,2,1,1]))-outside*rules["loss"]))
            l.append(outside)
        values.append(v)
        over.append(l)
    panels = {}
    with filename.open(encoding="utf-8",newline="") as stream:
        for row in csv.DictReader(stream):
            group = panels.setdefault(row["n"],[[None]*3 for _ in states])
            c = [int(row[k]) for k in ["SOOO","SOOS","SSOO"]]
            i,j = states.index(row["x"]),order.index(row["h"])
            assert sum(c)==int(row["trials"]) and group[i][j] is None
            group[i][j] = c
    for group in panels.values():
        assert all(k is not None for h in group for k in h)
    rows,cols = [data["state_weights"][s] for s in states],[h["weight"] for h in modes]
    return dict(gain=gain,panels=panels,value=values,over=over,kernel=kernel,
                rows=[r*sum(cols) for r in rows],cols=[c*sum(rows) for c in cols],
                fees=[rules["test_cost_umol"][g] for g in "ABCD"],wash=rules["wash_cost_umol"])


def replay(cfg,rows):
    # Use a joint Markov matrix for each fixed four-bit response sample.
    D = np.zeros((16,96,96))
    F = np.zeros((96,3))
    fee = np.zeros(96)
    paid = np.zeros((96,96))
    clear = np.zeros((96,96))
    for a in range(32):
        for h in range(3):
            i = 3*a+h
            paid[i,3*a] = 1
            clear[i,12*(a//4)] = 1
            fee[i] = cfg["fees"][a//8]
            F[i,(0,0,0,0,1,1,2,2)[a%8]] = 1
            for x in range(16):
                for j,p in enumerate(cfg["kernel"][x][a//8][h]):
                    D[x,i,3*rows[j//3][a]+j%3] += p
    assert np.max(abs(D.sum(axis=2)-1.))<1.e-12
    M = np.broadcast_to(np.eye(96)[:3],(16,3,96))
    P = np.zeros((16,3))
    saved = {}
    for n in range(1,max(13,max(map(int,cfg["panels"])))+1):
        if n==13:
            before = M
            paid_before = P
        P = P+M@fee
        M = M@D
        if str(n) in cfg["panels"]:
            saved[str(n)] = M@F
    outcomes = []
    for stage,method in enumerate([np.eye(96),paid,clear]):
        m = before@method
        pay = paid_before + m@fee + (cfg["wash"] if stage else 0)
        release = m@D@F
        net = (release@np.array(cfg["value"])[:,:,None]).squeeze(-1)-pay
        risk = (release@np.array(cfg["over"])[:,:,None]).squeeze(-1)
        outcomes.append((net,risk))
    return np.stack(list(saved.values())),outcomes


def noisecases(probs,cfg,rng):
    archive = np.stack(list(cfg["panels"].values()))
    trials = archive.sum(axis=-1,keepdims=True)
    rates = probs/probs.sum(axis=-1,keepdims=True)
    center = np.sqrt(rates*trials+.375)
    def worst(y):
        return np.sqrt(np.mean((center-np.sqrt(y+.375))**2,axis=(-3,-2,-1))).max(-1)
    y = rng.multinomial(trials[...,0],rates,size=(500,)+rates.shape[:-1])
    residuals = worst(y)
    return dict(observed=float(worst(archive)),count=len(residuals),passed=int(sum(residuals<=.62)),
                maximum=float(max(residuals)),mean=float(np.mean(residuals)))


def dual_check(a,net,risk):
    # A transport dual can be certified by tight cells of the supplied primal.
    from scipy.optimize import linprog
    out = []
    for vector in [net,-risk]:
        result = linprog(-a.margins,A_ub=a.constraints.T,b_ub=vector.ravel(),bounds=(None,None),method="highs-ipm")
        assert result.success
        lower = -result.fun
        upper,law = a.worst(vector)
        assert abs(lower-upper)<1e-9
        assert np.max(abs(a.constraints@law.ravel()-a.margins))<1e-9
        out.append(dict(cost=float(upper),gap=float(abs(lower-upper)),law=law.tolist(),
                        potentials=result.x.tolist()))
    return out
