"""Author implementation of the controlled assay experiment."""
from itertools import product
import numpy as np
from scipy.optimize import linprog


class Calibration:
    def __init__(self, data):
        self.states = sorted(data["state_weights"])
        self.active = np.arange(32)//8
        self.plans = ["SOOO", "SOOS", "SSOO"]
        self.groups = np.maximum(0,np.arange(32)%8//2-1)
        self.decoded = np.eye(3)[self.groups]
        rules = data["rules"]
        self.fee = np.array([rules["test_cost_umol"][g] for g in "ABCD"])[self.active]
        self.wash = rules["wash_cost_umol"]
        self.penalty = rules["loss"]
        controls = data["references"]
        majors = {}
        minors = {}
        for e in data["entries"]:
            a = np.array(e["areas"])
            x = np.stack((a,a/controls[e["substrate"]]))
            amount = e["yield_pct"]*rules["feed_umol"]*.01 / (1+1/e["anti_syn"])
            key = e["substrate"],e["cat"]
            majors[key] = amount*x.max(1)/x.sum(1)
            minors[key] = amount*x.min(1)/x.sum(1)
        self.gain = np.concatenate([majors[g,"S"]-majors[g,"O"] for g in "ABCD"])
        bits = np.array(list(product([0,1],repeat=4)))
        def totals(amounts, price):
            return np.column_stack([sum(w*amounts[g,c][bits[:,i]] for i,(g,c,w) in
                                        enumerate(zip("ABCD",plan,price))) for plan in self.plans])
        self.gross = totals(majors,[1,2,1,1])
        self.load = totals(minors,[1]*4)
        self.spill = (self.load>rules["limit_umol"]+1e-12).astype(float)
        drifts = data["drift_states"]
        self.transition = np.empty((2,16,4,3,3))
        for i,g in enumerate("ABCD"):
            pos = np.array([[h["sensitivity"] if b else 1-h["specificity"] for h in drifts] for b in (0,1)])[bits[:,i]]
            for r,p in enumerate((1-pos,pos)):
                self.transition[r,:,i] = p[:,:,None]*data["drift_transition"][g][str(r)]
        self.margins = np.r_[[data["state_weights"][s] for s in self.states],[h["weight"] for h in drifts]].astype(float)
        self.margins[:16] /= self.margins[:16].sum()
        self.margins[16:] /= self.margins[16:].sum()
        self.constraints = np.vstack([np.repeat(np.eye(16),3,1),np.tile(np.eye(3),(1,16))])

    def evaluate(self,links,n,service=-1,clear=False):
        links = np.asarray(links)
        dist = np.zeros((16,3,32,3))
        dist[:,:,0,:] = np.eye(3)
        pay = np.zeros((16,3))
        releases = []
        for t in range(n):
            if t==service:
                summed = dist.sum(-1)
                dist.fill(0)
                if clear:
                    dist[:,:,::4,0] = summed.reshape(16,3,8,4).sum(-1)
                else:
                    dist[:,:,:,0] = summed
                pay += self.wash
            pay += dist.sum(-1)@self.fee
            next_dist = np.zeros_like(dist)
            for r in [0,1]:
                data = np.einsum("xhaij,xajk->xhaik",dist.reshape(16,3,4,8,3),self.transition[r])
                next_dist[:,:,links[r],:] += data.reshape(dist.shape)
            dist = next_dist
            releases.append(dist.sum(-1)@self.decoded)
        spill = (releases[-1]*self.spill[:,None,:]).sum(-1)
        net = (releases[-1]*self.gross[:,None,:]).sum(-1)-pay-self.penalty*spill
        return np.stack(releases),net,spill

    def worst(self,c):
        res = linprog(c.ravel(), A_eq=self.constraints,b_eq=self.margins,method="highs-ds")
        assert res.success
        return float(res.fun),res.x.reshape(16,3)

    def stress(self,links,n,service=-1,clear=False):
        _,net,risk = self.evaluate(links,n,service,clear)
        worst_net,law = self.worst(net)
        risk_value,risk_law = self.worst(-risk)
        return [worst_net,-risk_value],law,risk_law


def rename(links,labels):
    return labels[np.array(links)[:,np.argsort(labels)]]


def relabel(rng):
    ix = np.arange(32)
    for i in range(0,32,8):
        for j,k in [(0,4),(4,6),(6,8)]:
            block = ix[i+j:i+k]
            if i==j==0:
                block = block[1:]
            rng.shuffle(block)
    return ix
