"""Sharp identification and decision guarantees for the multicolor COF assay.

Only the Python standard library is used.  All optimization is linear: unknown
joint laws of (k,e) form a polytope, and randomized calls are finite zero-sum
classification rules.  A small two-phase simplex solver is included below.
"""
from itertools import product


_EPS = 1e-10
_INF = float("inf")


class LPSolver:
    """Maximize c*x subject to A*x <= b and x >= 0 (two-phase tableau)."""

    def __init__(self, A, b, c):
        self.m = len(b)
        self.n = len(c)
        m, n = self.m, self.n
        self.B = [n + i for i in range(m)]
        self.N = list(range(n)) + [-1]
        self.D = [[0.0] * (n + 2) for _ in range(m + 2)]
        for i in range(m):
            row = self.D[i]
            for j in range(n):
                row[j] = float(A[i][j])
            row[n] = -1.0
            row[n + 1] = float(b[i])
        for j in range(n):
            self.D[m][j] = -float(c[j])
        self.D[m + 1][n] = 1.0

    def _pivot(self, r, s):
        D, m, n = self.D, self.m, self.n
        inv = 1.0 / D[r][s]
        for i in range(m + 2):
            if i == r:
                continue
            dis = D[i][s]
            if abs(dis) <= 1e-18:
                continue
            factor = dis * inv
            Di, Dr = D[i], D[r]
            for j in range(n + 2):
                if j != s:
                    Di[j] -= Dr[j] * factor
        Dr = D[r]
        for j in range(n + 2):
            if j != s:
                Dr[j] *= inv
        for i in range(m + 2):
            if i != r:
                D[i][s] *= -inv
        D[r][s] = inv
        self.B[r], self.N[s] = self.N[s], self.B[r]

    def _simplex(self, phase):
        D, m, n = self.D, self.m, self.n
        x = m + 1 if phase == 1 else m
        while True:
            s = -1
            for j in range(n + 1):
                if phase == 2 and self.N[j] == -1:
                    continue
                if (s == -1 or D[x][j] < D[x][s] - _EPS or
                        (abs(D[x][j] - D[x][s]) <= _EPS and self.N[j] < self.N[s])):
                    s = j
            if D[x][s] >= -_EPS:
                return True
            r = -1
            for i in range(m):
                if D[i][s] <= _EPS:
                    continue
                if r == -1:
                    r = i
                    continue
                lhs = D[i][n + 1] / D[i][s]
                rhs = D[r][n + 1] / D[r][s]
                if lhs < rhs - _EPS or (abs(lhs - rhs) <= _EPS and self.B[i] < self.B[r]):
                    r = i
            if r == -1:
                return False
            self._pivot(r, s)

    def solve(self):
        """Return (status, value, x).  status is 'optimal', 'infeasible' or 'unbounded'."""
        D, m, n = self.D, self.m, self.n
        if m == 0:
            return "optimal", 0.0, [0.0] * n
        r = min(range(m), key=lambda i: (D[i][n + 1], self.B[i]))
        if D[r][n + 1] < -_EPS:
            self._pivot(r, n)
            if not self._simplex(1) or D[m + 1][n + 1] < -_EPS:
                return "infeasible", None, None
            if abs(D[m + 1][n + 1]) > 1e-7:
                return "infeasible", None, None
            if -1 in self.B:
                r = self.B.index(-1)
                s = 0
                for j in range(1, n + 1):
                    if (D[r][j] < D[r][s] - _EPS or
                            (abs(D[r][j] - D[r][s]) <= _EPS and self.N[j] < self.N[s])):
                        s = j
                self._pivot(r, s)
        if not self._simplex(2):
            return "unbounded", _INF, None
        x = [0.0] * n
        for i in range(m):
            if self.B[i] < n:
                x[self.B[i]] = D[i][n + 1]
        return "optimal", D[m][n + 1], x


def _solve(A, b, c):
    status, value, x = LPSolver(A, b, c).solve()
    if status != "optimal":
        raise ArithmeticError("LP is " + status)
    return value, x


def _solve_with_duals(A, b, c):
    solver = LPSolver(A, b, c)
    status, value, x = solver.solve()
    if status != "optimal":
        raise ArithmeticError("LP is " + status)
    # A nonbasic original slack column stores the nonnegative dual multiplier
    # for its constraint.  Basic slacks have multiplier zero.
    column = {label: j for j, label in enumerate(solver.N)}
    duals = [max(0.0, solver.D[solver.m][column[solver.n + i]])
             if solver.n + i in column else 0.0 for i in range(solver.m)]
    return value, x, duals


def _clean_rule(rule):
    return [0.0 if v < 1e-12 else 1.0 if v > 1.0 - 1e-12 else v for v in rule]


def _read_inputs(values):
    series = sorted(values["data"]["single"], key=lambda row: row["t_min"])
    assay = values["assay"]
    return series, assay


def anchor(values):
    series, _ = _read_inputs(values)
    factors = [((later["R_A"] / early["R_A"]) ** 2 * later["L_A"] / early["L_A"])
               for early, later in zip(series, series[1:])]
    i = max(range(len(factors)), key=factors.__getitem__)
    return [series[i]["t_min"], series[i + 1]["t_min"], factors[i], int(factors[i])]


class Population:
    """Polytope of joint laws of (k,e) compatible with the old assay."""

    def __init__(self, values):
        series, assay = _read_inputs(values)
        factor = anchor(values)[2]
        self.K = int(factor)
        self.states = [(k, e) for k in range(self.K + 1) for e in (0, 1)]
        self.S = len(self.states)
        self.positive = [k >= 2 for k, e in self.states]
        self.assay = assay
        self.series = series
        self._build_base()

    @staticmethod
    def old_event(event, p, n):
        if event == "red":
            return 1.0 - (1.0 - p) ** n
        if event == "dual":
            if n == 0:
                return 0.0
            return 1.0 - p ** n - (1.0 - p) ** n
        raise ValueError("unknown old event")

    def old_probability(self, event, p, k, e, h):
        base = self.old_event(event, p, k)
        if not e or h == 0:
            return base
        return (1.0 - h) * base + h * self.old_event(event, p, k + 1)

    def _build_base(self):
        assay = self.assay
        S = self.S
        # Variables are q_s (S), u = 1/gain, v = blank/gain.
        # B x <= d, and aq x = 1.  Upper/lower gain constraints are B rows.
        B = []
        d = []
        for event, p, h, reading in assay["observations"]:
            row = [self.old_probability(event, p, k, e, h) for k, e in self.states] + [0.0, 0.0]
            err = assay["error"]
            B.append(row[:S] + [-(reading + err), 1.0])
            d.append(0.0)
            B.append([-x for x in row[:S]] + [reading - err, -1.0])
            d.append(0.0)
        low, high = assay["blank"]
        B.append([0.0] * S + [-high, 1.0]); d.append(0.0)
        B.append([0.0] * S + [low, -1.0]); d.append(0.0)
        g_lo, g_hi = assay["gain"]
        # u in [1/g_hi, 1/g_lo]; written as two inequalities.
        B.append([0.0] * S + [1.0, 0.0]); d.append(1.0 / g_lo)
        B.append([0.0] * S + [-1.0, 0.0]); d.append(-1.0 / g_hi)
        B.append([e for k, e in self.states] + [0.0, 0.0]); d.append(assay["carry"])
        self.B, self.d = B, d
        self.aeq = [1.0] * S + [0.0, 0.0]

    def constraints_x(self):
        # Return all inequalities including sum q <= 1, to give a bounded box.
        return self.B + [self.aeq, [-x for x in self.aeq]], self.d + [1.0, -1.0]

    def min_linear(self, coeff_q):
        # Add equality sum q=1 as two inequalities; use the common helper.
        A, b = self.constraints_x()
        c = [-v for v in coeff_q] + [0.0, 0.0]
        val, x = _solve(A, b, c)
        # maximum of -c is -minimum
        return -val, x

    def max_linear(self, coeff_q):
        A, b = self.constraints_x()
        c = list(coeff_q) + [0.0, 0.0]
        return _solve(A, b, c)

    def prevalence(self):
        pos = [1.0 if flag else 0.0 for flag in self.positive]
        neg = [-v for v in pos]
        lo = self.min_linear(pos)[0]
        hi = -self.min_linear(neg)[0]
        return [lo, hi]

    def emissions(self, colors, retain, loss, failure=0.0):
        """Outcome probabilities (zero, one color, >=2 colors) for every state."""
        out = []
        for k, e in self.states:
            probs = [1.0, 0.0, 0.0]
            for _ in range(k):
                probs = self._update(probs, 1.0 - loss, colors)
            if e:
                probs = self._update(probs, retain * (1.0 - loss), colors)
            if failure:
                probs = [probs[0] + failure * (1 - probs[0]), probs[1] * (1 - failure), probs[2] * (1 - failure)]
            out.append(probs)
        return out

    @staticmethod
    def _update(probs, detection, colors):
        zero, one, many = probs
        same = detection / colors
        return [zero * (1 - detection),
                zero * detection + one * (1 - detection + same),
                many + one * (detection - same)]

    def accuracy_coeff(self, emissions, rule):
        """Coefficients c_s such that accuracy = sum_s c_s q_s for this rule."""
        out = []
        for pos, row in zip(self.positive, emissions):
            posmass = sum(p * r for p, r in zip(row, rule))
            out.append(posmass if pos else 1.0 - posmass)
        return out

    def worst_accuracy(self, emissions, rule):
        coeff = self.accuracy_coeff(emissions, rule)
        return self.min_linear(coeff)[0]


def _mixed_value(pop, emissions):
    """Maximize a randomized rule over all outcomes in an emission row.

    By minimax, the value equals min_q max_r accuracy(q,r).  For fixed q the
    best randomized rule takes each call with probability one exactly when its
    signed outcome coefficient is positive.  Thus the value is
        min_{q in Q, t>=0} P_q(negative) + sum_o t_o,
        t_o >= c_o . q,
    with one auxiliary variable per outcome.  The duals of those outcome
    constraints are the optimal randomized call probabilities.
    """
    S = pop.S
    nt = len(emissions[0])
    nvar = S + 2 + nt
    rows = []
    rhs = []
    for row, bound in zip(pop.B, pop.d):
        rows.append(list(row) + [0.0] * nt)
        rhs.append(bound)
    rows.append(list(pop.aeq) + [0.0] * nt)
    rhs.append(1.0)
    rows.append([-v for v in pop.aeq] + [0.0] * nt)
    rhs.append(-1.0)
    for o in range(nt):
        row = []
        for s in range(S):
            e = emissions[s][o]
            row.append(e if pop.positive[s] else -e)
        row += [0.0, 0.0] + [-1.0 if j == o else 0.0 for j in range(nt)]
        rows.append(row)
        rhs.append(0.0)
    obj = [(-1.0 if not pos else 0.0) for pos in pop.positive] + [0.0, 0.0] + [-1.0] * nt
    val, x, duals = _solve_with_duals(rows, rhs, obj)
    first_outcome_row = len(pop.B) + 2
    rule = [max(0.0, min(1.0, duals[first_outcome_row + o])) for o in range(nt)]
    return -val, rule


def compute(values):
    series, assay = _read_inputs(values)
    pop = Population(values)
    prev = pop.prevalence()
    panels = assay["panels"]
    heuristic, hard, hard_rule, mixed, mixed_rule = [], [], [], [], []
    emissions_by_panel = []
    binary_rules = list(product((0.0, 1.0), repeat=3))
    for colors, retain, loss, failure in panels:
        em = pop.emissions(colors, retain, loss, failure)
        emissions_by_panel.append(em)
        h = pop.worst_accuracy(em, [0.0, 0.0, 1.0])
        hs = [pop.worst_accuracy(em, list(r)) for r in binary_rules]
        best = max(hs)
        best_rule = min(r for r, val in zip(binary_rules, hs) if val >= best - 1e-10)
        mval, mrule = _mixed_value(pop, em)
        heuristic.append(h)
        hard.append(best)
        hard_rule.append([int(v) for v in best_rule])
        mixed.append(mval)
        mixed_rule.append(_clean_rule(mrule))
    joint = []
    for i, j in product(range(len(panels)), repeat=2):
        if i >= j:
            continue
        joint_em = [[a * b for a in emissions_by_panel[i][s]
                     for b in emissions_by_panel[j][s]] for s in range(pop.S)]
        value, rule = _mixed_value(pop, joint_em)
        joint.append({"panels": [i, j], "value": value, "rule": _clean_rule(rule)})
    return {"anchor": anchor(values), "prevalence": prev,
            "heuristic": heuristic, "hard": hard, "hard_rule": hard_rule,
            "mixed": mixed, "mixed_rule": mixed_rule, "joint": joint}


def main():
    import json
    import os
    from pathlib import Path

    data_dir = Path(os.getenv("DATA_DIR", "/app/data"))
    out_dir = Path(os.getenv("AUDIT_DIR", "/app/work"))
    values = {
        "data": json.loads((data_dir / "data.json").read_text(encoding="utf-8")),
        "assay": json.loads((data_dir / "assay.json").read_text(encoding="utf-8")),
    }
    report = compute(values)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
