"""Separate implementation: count paths in an ordered binary decision diagram."""
from collections import defaultdict
from itertools import combinations


def normal(p):
    aliases = {x.casefold().strip():y.casefold().strip() for x,y in p["aliases"].items()}
    def convert(xs):
        return {aliases.get(t,t) for t in (s.casefold().strip() for s in xs)}
    k,g,past,future = [convert(p[t]) for t in ("known","gaps","early","post")]
    support = {x:convert(obs) for x,obs in p["studies"].items()}
    return k,g,g.intersection(future).difference(past),support


def sweep(rows, scope):
    """Choose an order by minimizing the number of live decisions and observations."""
    names = sorted(rows,reverse=True)
    n = len(names)
    bit = {s:1<<i for i,s in enumerate(names)}
    adjacent = [sum(bit[t] for t in rows[s]) for s in names]
    symbols = [sum(bit[t] for t in owners) for owners in scope if owners]
    allbits = (1<<n)-1
    touch = [0]*n
    for i in range(n):
        for group in symbols:
            if group>>i & 1:
                touch[i] |= group
    # A small beam suffices to find narrow boundaries without knowing panel order.
    beam = {0:(0,0,[])}
    for _ in names:
        candidates = {}
        for seen,(peak,total,path) in beam.items():
            for i in range(n):
                if seen >> i & 1:continue
                nxt = seen | (1<<i)
                tail = allbits ^ nxt
                width = sum(bool(a & tail and nxt >> j & 1) for j,a in enumerate(adjacent) if a&tail)
                width += sum(bool(a & tail and a & nxt) for a in symbols)
                overlap = ((adjacent[i] | touch[i]) & seen).bit_count()
                cost = max(peak,width),total+width*30-overlap,path+[i]
                if nxt not in candidates or cost<candidates[nxt]:
                    candidates[nxt] = cost
        beam = dict(sorted(candidates.items(),key=lambda z:z[1])[:6])
    return [names[i] for i in beam[allbits][2]]


def independent(p, protect=(), order=None):
    known,gaps,eligible,cover = normal(p)
    members = {t:{x for x,row in cover.items() if t in row} for t in known|gaps}
    neighbours = {x:set() for x in cover}
    must = {x:{x} for x in cover}
    clash = {x:set() for x in cover}
    for relation in p["together"]:
        for x in relation:must[x].update(relation)
    for x,y in p["requires"]:must[x].add(y)
    for x,y in p["excludes"]:
        clash[x].add(y)
        clash[y].add(x)
    for x in cover:
        adj = (clash[x] | must[x])-{x}
        neighbours[x].update(adj)
        for y in adj:neighbours[y].add(x)
    if order is None:
        order = []
    if not order:
        order.extend(sweep(neighbours,members.values()))
    names = order
    n = len(names)
    tags = {s:1<<i for i,s in enumerate(names)}
    pack = lambda subset:sum(tags[x] for x in subset)
    symbols = sorted(known|gaps)
    bits = {t:1<<j for j,t in enumerate(symbols)}
    guards = 0
    for number, clause in enumerate(protect):
        if not clause:
            return {},{}
        key = (number,)
        members[key] = clause
        bits[key] = 1 << len(bits)
        guards |= bits[key]
    weights = [sum(bits[t] for t in subset) for subset in (known,gaps,eligible)]
    finish = defaultdict(int)
    for t,owners in members.items():
        if owners:finish[pack(owners).bit_length()-1] |= bits[t]
    # Incoming arcs store whether each decision is still permitted. Keeping
    # x denies all remaining predecessors. Withdrawing it requires successors.
    # Each decision path has one distinct set, even in cycles.
    base = (1<<n)+1
    nodes = {(0,0,0):{(0,0,0,0,0):(1,0)}}
    for i,x in enumerate(names):
        cursor = tags[x]
        incoming = pack({q for q in names if x in must[q]})
        outgoing = pack(must[x])
        avoid = pack(clash[x])
        hits = sum(bits[t] for t in members if x in members[t])
        fresh = defaultdict(dict)
        for (yes,no,active),pool in nodes.items():
            for take in [1,0]:
                required = yes | (outgoing if take else 0)
                forbidden = no | (avoid if take else incoming)
                if (take and no & cursor) or (not take and yes & cursor):continue
                if (required & forbidden) >> i:continue
                observed = active if take else active|hits
                ending = observed & finish[i]
                if guards & finish[i] & ~ending:continue
                tail = -(cursor<<1)
                out = fresh[required&tail,forbidden&tail,observed^ending]
                db,dc,dp = ((ending&w).bit_count() for w in weights)
                delta = take*(p["costs"][x]-1)
                blue = take*int(p["sources"][x]=="B")
                for (b,c,j,extra,nb),(poly,cut) in pool.items():
                    key = b+db,c+dc,j+dp,extra+delta,nb+blue
                    if take:
                        cut |= cursor
                        poly *= base
                    prev = out.get(key)
                    if prev:
                        poly += prev[0]
                        if (prev[1].bit_count(),prev[1]) <= (cut.bit_count(),cut):cut=prev[1]
                    out[key] = poly,cut
        nodes = fresh
    assert set(nodes)=={(0,0,0)}
    totals = defaultdict(dict)
    witness = {}
    for (b,c,j,delta,blue),(poly,cut) in nodes[0,0,0].items():
        st = b,c,len(eligible)-j
        first = True
        k = 0
        while poly:
            poly,freq = divmod(poly,base)
            if freq:
                totals[st][k,k+delta,blue] = freq
                if first:
                    assert cut.bit_count()==k
                    witness[st,k,k+delta,blue] = [x for x in reversed(names) if tags[x]&cut]
                    first = False
            k += 1
    return dict(totals),witness


def conditions(p, known, covers, mode):
    # A nonempty group of r positions needs r neighbors for an
    # injection, r+L to survive the loss of up to L original sources.
    # For an inclusion-minimal violating group of size >1, no surviving
    # neighbor can belong to only one position: deleting that position
    # would leave a smaller violation. Only shared neighbors need to be
    # considered as exceptions for a group of size >1.
    slots = [(t,c) for t in sorted(known) for c in "AB"]
    owners = [{x for x,a in covers.items() if t in a and p["sources"][x]==c}
              for t,c in slots]
    incidences = {}
    for i,row in enumerate(owners):
        for x in row:
            o = p["origins"][x]
            incidences[o] = incidences.get(o,0) | (1<<i)
    extra = 2 if mode=="double" else int(mode in ("local_backup","robust"))
    clauses = set()
    for size in range(1,len(slots)+1):
        if size>1 and mode=="diverse":
            break
        if size>2 and mode in ("local","local_backup"):
            break
        for chosen in combinations(range(len(slots)),size):
            if mode in ("local","local_backup") and len({slots[i][0] for i in chosen})>1:
                continue
            mask = sum(1<<i for i in chosen)
            neighbors = [o for o,bits in incidences.items() if bits & mask]
            if len(neighbors) < size+extra:
                return frozenset([frozenset()])
            keep = size-1+extra
            common = [o for o in neighbors if size==1 or (incidences[o]&mask).bit_count()>1]
            if len(common)<keep:
                continue
            agents = set.union(*(owners[i] for i in chosen))
            for exc in combinations(common,keep):
                clauses.add(frozenset(x for x in agents if p["origins"][x] not in exc))
    tiny = []
    for test in sorted(clauses,key=len):
        if not any(g <= test for g in tiny):
            tiny.append(test)
    return frozenset(tiny)


def all_tables(p):
    known,_,_,groups = normal(p)
    order = []
    counts,w = independent(p,(),order)
    store = {frozenset():counts}
    tables = {"baseline":counts}
    for key in ("diverse","local","independent","local_backup","robust","double"):
        cuts = conditions(p,known,groups,key)
        if cuts not in store:
            store[cuts] = independent(p,sorted(cuts,key=lambda x:sorted(x)),order)[0]
        tables[key] = store[cuts]
    return tables,w


def supply(p,known,covers,gone,mode):
    # A direct search over retained reports. No path count is used for a verdict.
    choices = {(t,c):[x for x in sorted(covers,reverse=True)
                       if x not in gone and t in covers[x] and p["sources"][x]==c]
               for t in known for c in "AB"}
    todo = sorted(choices,key=lambda a:(len(choices[a]),a))
    def step(i,used):
        if i==len(todo):
            return []
        t,c = todo[i]
        for x in choices[t,c]:
            origin = p["origins"][x]
            tag = (t,origin) if mode=="local" else origin
            if tag not in used:
                rest = step(i+1, used | {tag})
                if rest is not None:
                    return [[t,c,x]] + rest
        return None
    return step(0,set())


def legal(gone, p):
    for block in p["together"]:
        if gone.intersection(block) and not gone.issuperset(block):
            return False
    for x, y in p["requires"]:
        if x in gone and y not in gone:
            return False
    for x, y in p["excludes"]:
        if x in gone and y in gone:
            return False
    return True


def maintains(p, known, covers, gone):
    for t in known:
        if {p["sources"][x] for x,ts in covers.items() if t in ts and x not in gone} != {"A","B"}:
            return False
    return True


def scenarios(p,depth):
    known,_,_,covers = normal(p)
    roots = sorted({p["origins"][x] for x,obs in covers.items() if known & obs})
    return [frozenset(a) for i in range(depth+1) for a in combinations(roots,i)]


def matcher(p,depth):
    known,_,_,rows = normal(p)
    events = scenarios(p,depth)
    failures = {o:sum(1<<i for i,e in enumerate(events) if o in e)
                for o in set(p["origins"].values())}
    cuts = conditions(p,known,rows,"independent")
    all_cases = (1<<len(events))-1
    def passing(gone):
        # A nominal Hall clause must retain at least one usable report.
        possible = all_cases
        for cut in cuts:
            unavailable = all_cases
            for x in cut:
                if x not in gone:
                    unavailable &= failures[p["origins"][x]]
                    if not unavailable:
                        break
            possible &= ~unavailable
            if not possible:
                break
        return possible
    return events,all_cases,passing


def expansion(p):
    known,_,eligible,rows = normal(p)
    drag = {x:{x} for x in rows}
    for block in p["together"]:
        for x in block:
            drag[x].update(block)
    for x,y in p["requires"]:
        drag[x].add(y)
    for x in drag:
        for y in drag:
            if x in drag[y]:
                drag[y].update(drag[x])
    hits = [frozenset().union(*(drag[x] for x,v in rows.items() if t in v))
            for t in sorted(eligible)]
    return drag,hits


def wait_and_see(p,depth):
    events,all_cases,passing = matcher(p,depth)
    nB = sum(t=="B" for t in p["sources"].values())
    goals = {(h,q):{} for h in range(nB+1) for q in range(1,4)}
    if passing(set())!=all_cases:
        return {key:None for key in goals}
    _,hits = expansion(p)
    for q in range(1,4):
        seen = set()
        for selected in combinations(hits,q):
            gone = frozenset().union(*selected)
            if gone in seen or not legal(gone,p):
                continue
            seen.add(gone)
            blue = sum(p["sources"][x]=="B" for x in gone)
            cost = sum(p["costs"][x] for x in gone)
            valid = passing(gone)
            for cap in range(blue,nB+1):
                amounts = goals[cap,q]
                for o in range(len(events)):
                    if valid>>o & 1:
                        amounts[o] = min(cost,amounts.get(o,cost))
    return {k:max(x.values()) if len(x)==len(events) else None for k,x in goals.items()}


def project(p,query,budgets,certify=False):
    # Work backwards from legal final sets, in order of increasing cost.
    # Project each onto all legal prefixes within the addition allowance.
    # At any price, a prefix is feasible exactly when its union of reachable
    # scenarios is complete. This union counts neither choices of completions
    # nor ways of matching a position.
    cap,goal,depth = [query[k] for k in ("cap","threshold","losses")]
    ks = sorted(query["limits"])
    nominal = budgets[str(cap)]["robust" if depth==1 else "double"]["cost_targets"][str(goal)]
    ans = {str(k):dict(worst_cost=None,price_count=0,min_first=None,optimal_count=0) for k in ks}
    if nominal["adaptive_cost"] is None:
        return ans
    drag,hits = expansion(p)
    events,all_cases,passing = matcher(p,depth)
    ceiling = nominal["min_cost"]
    blue = {x for x,c in p["sources"].items() if c=="B"}
    weight = p["costs"]
    options = set()
    for z in combinations(hits,goal):
        end = frozenset().union(*z)
        if len(blue&end)<=cap and legal(end,p) and passing(end):
            options.add(end)
    # Intersecting all stages with this closed union preserves every
    # witness's chosen hits, can only increase support, and removes any
    # irrelevant first-stage expenditure in every scenario.
    relevant = frozenset().union(*options)
    labels = sorted(relevant,key=lambda x:-len(drag[x]))
    useful = {}
    def grow(i,end,missing,price):
        if ceiling is not None and price>ceiling:
            return
        if i==len(labels):
            if end not in useful:
                bits = passing(end)
                if bits:
                    useful[end] = (price,bits)
            return
        x = labels[i]
        if x not in end:
            plus = drag[x]-end
            if not plus & missing:
                extended = end|plus
                if len(extended&blue)<=cap and legal(extended,p):
                    grow(i+1,extended,missing,price+sum(weight[t]for t in plus))
            grow(i+1,end,missing|{x},price)
        else:
            grow(i+1,end,missing,price)
    for end in options:
        grow(0,end,set(),sum(weight[x]for x in end))
    reached = {k:{} for k in ks}
    winners = {}
    for end,(price,valid) in sorted(useful.items(),key=lambda item:item[1][0]):
        opened = [k for k in ks if ans[str(k)]["worst_cost"] in (None,price)]
        if not opened:
            break
        for extra in range(min(max(opened),len(end))+1):
            for removed in combinations(end,extra):
                first = end.difference(removed)
                if not legal(first,p):
                    continue
                for k in opened:
                    if extra>k:
                        continue
                    prev = reached[k].get(first,0)
                    if prev==all_cases:
                        continue
                    reached[k][first] = prev|valid
                    if prev|valid != all_cases:
                        continue
                    entry = ans[str(k)]
                    entry["worst_cost"] = price
                    entry["price_count"] += 1
                    if entry["min_first"] is None or len(first)<entry["min_first"]:
                        entry["min_first"] = len(first)
                        entry["optimal_count"] = 0
                    if len(first)==entry["min_first"]:
                        entry["optimal_count"] += 1
                        winners[k] = first
    if certify:
        known,_,_,covers = normal(p)
        for k,first in winners.items():
            row = ans[str(k)]
            row["first"] = sorted(first,reverse=True)
            row["responses"] = []
            for i in reversed(range(len(events))):
                end = next(end for end,(price,ok) in useful.items()
                           if price<=row["worst_cost"] and ok>>i&1 and
                           first<=end and len(end-first)<=k)
                off = {x for x in covers if p["origins"][x] in events[i]}
                row["responses"].append(dict(lost=sorted(events[i],reverse=True),
                    add=sorted(end-first),allocation=supply(p,known,covers,end|off,"independent")))
    return ans


def candidates(p,query,U,rows,known,drag,blues):
    cap,price = query["cap"],query["prices"]
    n = len(rows)
    # Only reports in U or with tariff zero are needed at time zero.
    domain = U | {x for x in rows if not price[x]}
    adj = {x:set() for x in domain}
    for edge in p["together"]+p["requires"]+p["excludes"]:
        part = domain.intersection(edge)
        for x in part:
            adj[x].update(part)
    def blocks():
        unseen = set(domain)
        while unseen:
            group = set()
            todo = [unseen.pop()]
            while todo:
                a = todo.pop()
                group.add(a)
                todo.extend(unseen & adj[a])
                unseen.difference_update(adj[a])
            yield group
    def allowed(group):
        # Enumerate assignments, propagating the chosen and the forbidden
        # values in opposite directions through requirements and cycles.
        conflicts = {x:set() for x in group}
        for x,y in p["excludes"]:
            if x in group and y in group:
                conflicts[x].add(y)
                conflicts[y].add(x)
        up = {x:{y for y in group if x in drag[y]} for x in group}
        def visit(live,chosen):
            if not live:
                yield chosen
                return
            x = max(live,key=lambda y:(len(drag[y]),y))
            yield from visit(live-up[x],chosen)
            force = drag[x]-chosen
            if not force<=live:
                return
            more = chosen|force
            ban = set().union(*(conflicts[t] for t in force))
            if not ban.intersection(more) and len(more&blues)<=cap:
                yield from visit(live-force-ban,more)
        yield from visit(group,frozenset())
    radix = 1<<(n+1)
    optional = 1
    starts = [frozenset()]
    sensors = set(query.get("probes",{}))
    for options in query.get("routes",{}).values():
        for path in options:
            sensors.update(path["records"])
    for group in blocks():
        if group & (U|blues|sensors) or any(known&rows[x] for x in group):
            pieces = list(allowed(group))
            starts = [a|b for a in starts for b in pieces if len((a|b)&blues)<=cap]
        else:
            # Integer convolution. No coefficient exceeds 2**n.
            optional *= sum(radix**len(b) for b in allowed(group))
    return starts,optional,radix


def cascade_paths(query):
    # Include every stopping point. The no-event path exists with or
    # without a supplied list of paths.
    tree = {()}
    if "paths" in query:
        for raw in query["paths"]:
            while raw:
                tree.add(tuple(raw))
                raw = raw[:-1]
    else:
        for level in range(3):
            tree |= {prefix+(name,) for prefix in tree for name in query["events"] if name not in prefix}
    return sorted(tree,reverse=True)


def tree_search(p,query,certify=False):
    """Forward search over observed prefixes. Retain previous distinctions."""
    from functools import lru_cache
    known,_,_,rows = normal(p)
    drag,hits = expansion(p)
    prices = query["prices"]
    cap = query["cap"]
    limits = query["limits"]
    n = len(rows)
    U = frozenset().union(*hits)
    blue = {x for x in rows if p["sources"][x]=="B"}
    starts,optional,base = candidates(p,query,U,rows,known,drag,blue)
    states = {v:sum(prices[x] for x in v) for v in starts}
    goals = {frozenset().union(*parts) for parts in combinations(hits,query["threshold"])}
    goals &= states.keys()
    tests = query["probes"]
    rules = query.get("routes")
    monitors = frozenset(tests)
    if rules:
        monitors |= frozenset(x for ways in rules.values() for way in ways for x in way["records"])
    info = query["events"]
    paths = cascade_paths(query)
    indices = tuple(range(len(paths)))
    full = (1<<len(paths))-1
    lost = []
    for path in paths:
        line = []
        curr = set()
        for j in range(3):
            if j<len(path):
                curr.update(info[path[j]]["origins"])
            line.append(frozenset(curr))
        lost.append(line)
    related = frozenset(x for x in rows if known&rows[x])
    available = {x:sum(1<<i for i in indices if p["origins"][x] not in lost[i][-1]) for x in related}
    clauses = conditions(p,known,rows,"independent")
    @lru_cache(None)
    def verified(f):
        hits = full
        for clause in clauses:
            usable = 0
            for x in clause-f:
                usable |= available[x]
            hits &= usable
            if not hits:
                break
        return hits

    @lru_cache(None)
    def next_choices(f,window):
        # Generate each legal action once, including the empty action.
        options = {f}
        todo = [f]
        while todo:
            u = todo.pop()
            if len(u)-len(f)<window:
                for x in U-u:
                    child = u|drag[x]
                    if len(child)-len(f)<=window and child in states and child not in options:
                        options.add(child)
                        todo.append(child)
        return sorted(options,key=lambda v:(states[v],-len(v),sorted(v)))

    @lru_cache(None)
    def finishes(f,room):
        # With no further observations required, any solution contains
        # f combined with at least one sufficient collection of gap closures.
        out = []
        for target in goals:
            if len(target-f)>room:
                continue
            end = f|target
            if end in states:
                out.append((states[end],verified(end&related),end))
        return sorted(out,key=lambda t:(t[0],sorted(t[2])))

    @lru_cache(None)
    def split(mode,stage,group,inactive,issued):
        options = defaultdict(list)
        visible = set(tests)-inactive
        if mode=="observed" and rules:
            for sensor in list(visible):
                for path in rules[sensor]:
                    if inactive.intersection(path["records"]):
                        continue
                    if all(tuple(fact) in issued for fact in path["prior"]):
                        break
                else:
                    visible.remove(sensor)
        for i in group:
            path = paths[i]
            memory = issued
            if mode=="advance":
                signal = path
            elif mode=="identified":
                signal = path[stage:stage+1]
            else:
                headline = info[path[stage]]["notice"] if stage<len(path) else None
                reads = frozenset((x,"down" if tests[x] in lost[i][stage] else "up") for x in visible)
                signal = (headline,reads)
                if rules:
                    memory = issued|reads
            options[signal,memory].append(i)
        return [(tuple(v),memory) for (_,memory),v in options.items()]

    @lru_cache(None)
    def mask(group):
        return sum(1<<i for i in group)

    def test(mode,budget):
        @lru_cache(None)
        def offer(f,stage,group,issued=frozenset()):
            # A lower bound for this information set allows all remaining
            # windows at once, with a potentially different end per history.
            need = mask(group)
            for c,allowed,end in finishes(f,sum(limits[stage:])):
                if c>budget:
                    break
                need &= ~allowed
                if not need:
                    break
            if need:
                return None
            actions = []
            for block,later in split(mode,stage,group,monitors&f,issued):
                goal = mask(block)
                if stage==2:
                    end = next((v for c,h,v in finishes(f,limits[stage])
                                if c<=budget and h&goal==goal),None)
                else:
                    end = next((v for v in next_choices(f,limits[stage])
                                if states[v]<=budget and offer(v,stage+1,block,later) is not None),None)
                if end is None:
                    return None
                actions.append((block,end,later))
            return actions
        winners = [f for f in starts if states[f]<=budget and verified(f&related)==full
                   and offer(f,0,indices) is not None]
        def trace(stage,gone,group,acts,issued=frozenset()):
            if stage==3:
                for i in group:
                    down = {x for x in rows if p["origins"][x] in lost[i][-1]}
                    yield dict(history=list(paths[i]),actions=acts,
                               allocation=supply(p,known,rows,gone|down,"independent"))
                return
            for part,end,later in offer(gone,stage,group,issued):
                yield from trace(stage+1,end,part,acts+[sorted(end-gone,reverse=True)],later)
        if not winners:
            offer.cache_clear()
            return None
        polynomial = sum(base**len(x) for x in winners)*optional
        hist = []
        for _ in range(n+1):
            polynomial,value = divmod(polynomial,base)
            hist.append(value)
        assert not polynomial
        size = min(map(len,winners))
        result = dict(worst_cost=budget,by_size=hist,price_count=sum(hist),
                      min_first=size,optimal_count=hist[size])
        if certify:
            f = max((z for z in winners if len(z)==size),key=sorted)
            result.update(first=sorted(f,reverse=True),leaves=list(trace(0,f,indices,[])))
        offer.cache_clear()
        return result

    budgets = sorted(set(states.values())) if goals and verified(frozenset())==full else []
    out = {}
    for mode in ("advance","identified","observed"):
        for price in budgets:
            result = test(mode,price)
            if result:
                out[mode] = result
                break
        else:
            out[mode] = dict(worst_cost=None,by_size=[0]*(n+1),price_count=0,
                             min_first=None,optimal_count=0)
            if certify:
                out[mode].update(first=None,leaves=None)
    return out


def process(p,query,certify=False):
    """Forward policy search. Count distinct initial sets, never paths."""
    from functools import lru_cache
    known,_,eligible,rows = normal(p)
    drag,hits = expansion(p)
    events,full,passing = matcher(p,2)
    cap,goal,m,k = (query[t] for t in ("cap","threshold","middle_limit","last_limit"))
    price = query["prices"]
    fee = lambda f:sum(price[x] for x in f)
    blues = {x for x in rows if p["sources"][x]=="B"}
    U = frozenset().union(*hits)
    n = len(rows)
    starts,optional,radix = candidates(p,query,U,rows,known,drag,blues)
    active = sorted({a for case in events for a in case},reverse=True)
    trees = {a:[(a,)]+[(a,b) for b in active if b!=a] for a in active}
    trees[None] = [()]
    lookup = {e:i for i,e in enumerate(events)}
    required = {a:sum(1<<lookup[frozenset(h)] for h in tree) for a,tree in trees.items()}
    passing = lru_cache(None)(passing)
    targets = {frozenset().union(*subset) for subset in combinations(hits,goal)}
    targets = sorted((v for v in targets if legal(v,p) and len(v&blues)<=cap),
                     key=lambda v:(len(v),sorted(v)))
    if not targets or passing(frozenset())!=full:
        starts = []
    @lru_cache(None)
    def tails(mid):
        # With a given middle decision, keep just enough additional
        # withdrawals to clear some q gaps. This is safe for reachability,
        # never used to restrict which initial sets are counted.
        results = {}
        for goal_set in targets:
            if len(goal_set-mid)>k:
                continue
            end = mid|goal_set
            if end in results or len(end&blues)>cap or not legal(end,p):
                continue
            if passing(end):
                results[end] = fee(end)
        return sorted(((c,end,passing(end)) for end,c in results.items()),
                      key=lambda x:(x[0],sorted(x[1])),reverse=False)

    @lru_cache(None)
    def moves(first):
        reached = {first}
        todo = [first]
        while todo:
            mid = todo.pop()
            if len(mid)-len(first)==m:
                continue
            for x in U-mid:
                y = mid|drag[x]
                if y not in reached and len(y-first)<=m and len(y&blues)<=cap and legal(y,p):
                    todo.append(y)
                    reached.add(y)
        return sorted(reached,key=lambda v:sorted(v),reverse=True)

    def possibilities(first):
        # For each information set, minimize the worst remaining price
        # over the common middle. In the advance control the minimization
        # is performed independently at each leaf.
        early = {}
        branch = {}
        for mid in moves(first):
            covered = 0
            for cost,end,mask in tails(mid):
                new = mask & ~covered
                if not new:
                    continue
                covered |= new
                while new:
                    b = new & -new
                    if b not in early or cost<early[b][0]:
                        early[b] = cost,mid,end
                    new ^= b
                for signal,need in required.items():
                    if need&covered==need and (signal not in branch or cost<branch[signal][0]):
                        branch[signal] = cost,mid
                if covered==full:
                    break
        return early,branch

    @lru_cache(None)
    def summarize(mid):
        # The best extension price can be shared by many leaves.
        offers = []
        covered = 0
        for c,end,mask in tails(mid):
            if mask&~covered:
                covered |= mask
                packed = sum(1<<i for i,need in enumerate(required.values()) if covered&need==need)
                offers.append((c,mask,packed))
        return offers

    def thresholds(f):
        costs = defaultdict(int)
        width = len(events)
        for mid in moves(f):
            for c,mask,branch in summarize(mid):
                costs[c] |= mask | (branch<<width)
        reached = 0
        advance = None
        for c in sorted(costs):
            reached |= costs[c]
            if advance is None and reached&full==full:
                advance = c
            if reached>>width==(1<<len(trees))-1:
                return advance,c
        return advance,None

    best = {}
    def save(mode,cost,gone):
        if mode not in best or cost<best[mode][0]:
            best[mode] = [cost,0,gone]
        if cost==best[mode][0]:
            best[mode][1] += radix**len(gone)
            old = best[mode][2]
            if len(gone)<len(old) or (len(gone)==len(old) and sorted(gone)>sorted(old)):
                best[mode][2] = gone

    for f in sorted(starts,key=fee):
        if passing(f)!=full:
            continue
        charge = fee(f)
        if any(g<=f for g in targets):
            for mode in ("fixed","advance","sequential"):
                save(mode,charge,f)
            continue
        if "sequential" in best and charge>best["sequential"][0]:
            continue
        now,later = thresholds(f)
        if now is not None:
            save("advance",now,f)
        if later is not None:
            save("sequential",later,f)

    def leaves(mode,first):
        out = []
        if mode!="fixed":
            early,branch = possibilities(first)
        for a,tree in trees.items():
            for history in tree:
                bit = 1<<lookup[frozenset(history)]
                if mode=="fixed":
                    mid = end = first
                elif mode=="advance":
                    _,mid,end = early[bit]
                else:
                    _,mid = branch[a]
                    end = next(v for _,v,mask in tails(mid) if bit&mask)
                down = {x for x in rows if p["origins"][x] in history}
                alloc = supply(p,known,rows,end|down,"independent")
                out.append(dict(history=list(history),middle=sorted(mid-first,reverse=True),
                                last=sorted(end-mid,reverse=True),allocation=alloc))
        return out[::-1]
    report = {}
    for mode in ("fixed","advance","sequential"):
        cost,poly,gone = best.get(mode,(None,0,None))
        poly *= optional
        dist = []
        for _ in range(n+1):
            poly,coeff = divmod(poly,radix)
            dist.append(coeff)
        assert not poly
        size = next((i for i,t in enumerate(dist) if t),None)
        item = dict(worst_cost=cost,price_count=sum(dist),by_size=dist,
                    min_first=size,optimal_count=0 if size is None else dist[size])
        if certify:
            item.update(first=None if gone is None else sorted(gone,reverse=True),
                        leaves=None if gone is None else leaves(mode,gone))
        report[mode] = item
    return report

def after_loss(p,known,covers,gone,mode):
    normal = supply(p,known,covers,gone,mode)
    if normal is None:
        return None
    certificates = {}
    for _,_,x in normal:
        origin = p["origins"][x]
        if origin in certificates:
            continue
        unavailable = gone | {k for k in covers if p["origins"][k]==origin}
        alternate = supply(p,known,covers,unavailable,mode)
        if alternate is None:
            return None
        certificates[origin] = alternate
    return normal,certificates


def limits(p, full, tables):
    adaptive = {"robust":wait_and_see(p,1),"double":wait_and_see(p,2)}
    # The marginal over all challenged counts matters. Aggregate disjoint
    # strata first. No state or source-count tie-break is allowed.
    nB = sum(x=="B" for x in p["sources"].values())
    out = {str(cap):{} for cap in range(nB+1)}
    for rule,table in tables.items():
        if rule=="local_backup":
            continue
        selected = defaultdict(int)
        for (b,_,u),hist in table.items():
            if b==full[0] and u:
                for (k,price,nb),value in hist.items():
                    selected[min(u,3),k,price,nb] += value
        for cap in range(nB+1):
            objectives = out[str(cap)][rule] = {"targets":{},"cost_targets":{}}
            for q in range(1,4):
                sizes = defaultdict(int)
                costs = defaultdict(int)
                for (u,k,price,nb),value in selected.items():
                    if u>=q and nb<=cap:
                        sizes[k] += value
                        costs[price,k] += value
                k = min(sizes,default=None)
                price,j = min(costs,default=(None,None))
                objectives["targets"][str(q)] = dict(min_withdrawals=k,optimal_count=sizes.get(k,0))
                objectives["cost_targets"][str(q)] = dict(min_cost=price,min_withdrawals=j,
                                                        optimal_count=costs.get((price,j),0))
                if rule in adaptive:
                    objectives["cost_targets"][str(q)]["adaptive_cost"] = adaptive[rule][cap,q]
    return out



def exhaust(p, state, covers, known):
    tables = {policy:defaultdict(lambda:defaultdict(int))
              for policy in ("baseline","diverse","local","independent","local_backup","robust","double")}
    """Small panel ground truth by complete enumeration of raw label vectors."""
    names = list(covers)
    outages = [{x for x in names if p["origins"][x] in loss} for loss in scenarios(p,2) if len(loss)==2]
    counts = tables["baseline"]
    for k in range(len(names)+1):
        for choices in combinations(names,k):
            dead = set(choices)
            if legal(dead,p):
                key = state(set().union(*(symbols for x,symbols in covers.items() if x not in dead)))
                price = sum(p["costs"][x] for x in dead)
                blue = sum(p["sources"][x]=="B" for x in dead)
                counts[key][k,price,blue] += 1
                if maintains(p,known,covers,dead):
                    tables["diverse"][key][k,price,blue] += 1
                    for policy in ("local","independent"):
                        if supply(p,known,covers,dead,policy) is not None:
                            tables[policy][key][k,price,blue] += 1
                            if after_loss(p,known,covers,dead,policy) is not None:
                                category = "local_backup" if policy=="local" else "robust"
                                tables[category][key][k,price,blue] += 1
                                if policy=="independent" and all(supply(p,known,covers,dead|bad,"independent") is not None for bad in outages):
                                    tables["double"][key][k,price,blue] += 1
    return tables


def expected(p,certify=False):
    known,gaps,eligible,groups = normal(p)
    def state(live):
        return len(known & live), len(gaps & live), len(eligible-live)
    n = len(groups)
    tables = exhaust(p,state,groups,known) if n<=14 else all_tables(p)[0]
    counts = tables["baseline"]
    dist = {}
    for st,hist in counts.items():
        ways = [0]*(n+1)
        for (k,price,blue),count in hist.items():
            assert 0<=blue<=k<=n and k<=price<=4*k and count>0
            ways[k] += count
        dist[st] = ways
    full = state(set().union(*groups.values()))
    assert dist[full][0] == 1 and sum(h[0] for h in dist.values())==1
    best = {st:next(k for k,c in enumerate(h) if c) for st,h in dist.items()}
    minimum = min((k for (b,c,u),k in best.items() if b==full[0] and u>0),default=None)
    audit = dict(backed=full[0],challenged=full[1],unopposed=full[2],min_withdrawals=minimum,
                 verdict={None:"no_feasible_support",0:"already_unopposed"}.get(minimum,"source_sensitive"))
    # Aggregate over states as well as source counts, exactly once per final set.
    goals = {}
    for q in (1,2,3):
        costs = defaultdict(int)
        for (b,c,u),hist in counts.items():
            if b==full[0] and u>=q:
                for (k,price,blue),freq in hist.items():
                    costs[price,k] += freq
        a,b = min(costs,default=(None,None))
        goals[str(q)] = dict(min_cost=a,min_withdrawals=b,optimal_count=costs.get((a,b),0))
    budgets = limits(p,full,tables)
    trials = {key:project(p,v,budgets,certify) for key,v in p.get("experiments",{}).items()}
    wave = {key:process(p,v,certify) for key,v in p.get("waves",{}).items()}
    cascades = {key:tree_search(p,q,certify) for key,q in p.get("cascades",{}).items()}
    return dict(cascades=cascades,waves=wave,groups=groups,state=state,dist=dist,shortest=best,panel=p,audit=audit,strata=counts,goals=goals,
                protected=tables,limits=budgets,staged=trials)
