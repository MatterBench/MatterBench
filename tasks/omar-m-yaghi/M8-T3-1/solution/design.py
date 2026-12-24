"""Choose disjoint banks using public sockets, calibrated areas and supplied labels."""
import csv
import json
from itertools import permutations
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix


CONDITIONS = ("low_forward", "low_reverse", "high_forward", "high_reverse")
BANKS = ("R", "S")
COUNT = 12


def _options(folder, labels):
    def table(name):
        with (folder / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    areas = np.array([[float(r["area1"]), float(r["area2"])] for r in table("integrals.csv")])
    excess = (areas[:, 0] - areas[:, 1]) / areas.sum(axis=1)
    native = np.array([excess[1:3].mean(), excess[3]])
    low, high = table("conditions.csv")
    f = float(high["abs_ee_pct"]) / float(low["abs_ee_pct"])
    x = np.where(np.array(list(labels["lot"])) == "D", *native)
    p, q = [np.where(np.array(list(labels[key])) == "+", 1., -1.) for key in ("out", "sense")]
    a, b = (1 + f) / 2, (1 - f) / 2

    def flow(rows, rho):
        source, *receivers = rows.T
        signed = x[source]
        weighted = p[source] * signed
        for j in receivers:
            transmitted = a * signed + b * q[j] * weighted
            retained = a * weighted + b * q[j] * signed
            fresh = f * x[j]
            signed = transmitted + fresh
            weighted = rho * retained + p[j] * ((1 - rho) * transmitted + fresh)
        return signed / 5

    sockets = np.asarray(json.loads((folder / "sockets.json").read_text(encoding="utf-8")))
    # One representative per reversal pair, then append the reversed orders explicitly.
    orders = [[0, *v] for v in permutations(range(1, 5)) if v[0] < v[-1]]
    forward = sockets[:, orders].reshape(-1, 5)
    backward = forward[:, [0, 4, 3, 2, 1]]
    outputs = np.column_stack([flow(rows, rho) for rho in (.15, .55) for rows in (forward, backward)])
    ideal = native * (1 + 4 * f) / 5
    efficiencies = outputs[:, None, :] / ideal[None, :, None]
    return np.vstack([forward, backward]), np.vstack([efficiencies, efficiencies[:, :, [1, 0, 3, 2]]])


def _allocate(labels, options, columns, seed):
    lanes, ratios = options
    idx, groups = np.where(ratios[:, :, columns].min(axis=2) >= .26)
    n = len(idx)
    rng = np.random.default_rng(seed)
    # A column permutation changes which feasible design the solver returns.
    order = rng.permutation(n)
    idx, groups = idx[order], groups[order]
    rows = lanes[idx]
    score = ratios[idx, groups]
    usage = csc_matrix((np.ones(5*n), (rows.ravel(), np.repeat(np.arange(n), 5))), shape=(256, n))
    membership = (groups == np.arange(2)[:, None]).astype(float)
    gains = np.vstack([membership * score[:, j] for j in columns])
    # Keep one additional percentage point in reserve relative to the .50 criterion.
    constraints = [LinearConstraint(usage, 0, 1), LinearConstraint(membership, COUNT, COUNT),
                   LinearConstraint(gains, .51 * COUNT, np.inf)]
    # A full design needs only feasibility. In controls, optimize the included conditions.
    cost = np.zeros(n) if len(columns) == 4 else -score[:, columns].mean(axis=1)
    result = milp(cost, integrality=1, bounds=Bounds(0, 1), constraints=constraints,
                  options={"time_limit": 20, "mip_rel_gap": .003})
    if result.x is None:
        raise ValueError(("no feasible allocation returned", columns, n, result.message))

    keep = result.x > .5
    assert np.unique(rows[keep]).size == 10 * COUNT
    answer = dict(labels)
    metrics = {"candidate_count": n, "selected_min": float(score[keep].min()), "banks": {}}
    for k, name in enumerate(BANKS):
        mask = keep & (groups == k)
        assert mask.sum() == COUNT
        answer[name] = rows[mask].tolist()
        values = score[mask]
        assert values[:, columns].min() >= .26 and values[:, columns].mean(axis=0).min() >= .51 - 1e-9
        metrics["banks"][name] = {
            title: {"min_lane": float(col.min()), "pool": float(col.mean())}
            for title, col in zip(CONDITIONS, values.T)
        }
    metrics["min_pool"] = min(v["pool"] for bank in metrics["banks"].values() for v in bank.values())
    return answer, metrics


def design(folder: Path, labels: dict, seed=0):
    return _allocate(labels, _options(folder, labels), (0, 1, 2, 3), seed)


def controls(folder: Path, labels: dict):
    options = _options(folder, labels)
    subsets = {"low_only": (0, 1), "high_only": (2, 3), "forward_only": (0, 2)}
    return {key: _allocate(labels, options, columns, 0)[0] for key, columns in subsets.items()}
