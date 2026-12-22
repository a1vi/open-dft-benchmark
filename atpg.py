"""Full-scan stuck-at ATPG study on Yosys-mapped SKY130HD netlists.
Re-implements the methodology of Fault's flow (random-pattern ATPG + bit-parallel stuck-at fault simulation +
static compaction) and adds a SAT-based deterministic top-up (PySAT) to separate random-resistant from untestable faults.
usage: python3 -I atpg.py <top> [npat]
"""
import re, sys, json, random, heapq, time
from collections import defaultdict
from pysat.solvers import Cadical153

LIB = "pdk/sky130_fd_sc_hd__tt_025C_1v80.lib"

def load_lib_funcs(cells):
    s = open(LIB).read()
    out = {}
    for c in cells:
        i = s.find(f'cell ("{c}")')
        assert i >= 0, c
        j = s.find('\n    cell (', i + 10)
        seg = s[i:j if j > 0 else len(s)]
        pins = {}
        for m in re.finditer(r'pin \("(\w+)"\) \{', seg):
            name = m.group(1)
            k = seg.find('pin ("', m.end())
            blk = seg[m.end(): k if k > 0 else len(seg)]
            d = re.search(r'direction : "(\w+)"', blk)
            f = re.search(r'function : "([^"]*)"', blk)
            pins[name] = (d.group(1) if d else None, f.group(1) if f else None)
        out[c] = pins
    return out

def parse_netlist(path):
    s = open(path).read()
    top = re.search(r'module (\w+)\(', s).group(1)
    ins, outs = [], []
    for m in re.finditer(r'^\s*(input|output) (?:\[(\d+):(\d+)\] )?(\\?\S+?);', s, re.M):
        kind, hi, lo, name = m.groups()
        if hi is None:
            names = [name]
        else:
            names = [f"{name}[{i}]" for i in range(int(lo), int(hi) + 1)]
        (ins if kind == 'input' else outs).extend(names)
    insts = []
    for m in re.finditer(r'^\s*(sky130_fd_sc_hd__\w+)\s+(\S+)\s*\((.*?)\);', s, re.M | re.S):
        cell, iname, body = m.groups()
        pins = {}
        for pm in re.finditer(r'\.(\w+)\((.*?)\)\s*[,\n]', body + "\n", re.S):
            net = pm.group(2).strip()
            if net.startswith('\\'):
                net = net[1:].strip()
            pins[pm.group(1)] = net
        insts.append((cell, iname, pins))
    # assigns (alias nets, e.g. output = internal net)
    alias = {}
    for m in re.finditer(r'^\s*assign\s+(\\?\S+)\s*=\s*(\\?\S+)\s*;', s, re.M):
        a, b = m.group(1).lstrip('\\').strip(), m.group(2).lstrip('\\').strip()
        alias[a] = b
    ins = [n.lstrip('\\') for n in ins]; outs = [n.lstrip('\\') for n in outs]
    return top, ins, outs, insts, alias

def pyexpr(f):
    assert re.fullmatch(r'[A-Za-z0-9_!&|^() ]+', f), f
    assert not re.search(r'\w\s+\w', f), f
    return f.replace('!', '~')

def main():
    top = sys.argv[1]
    NP = int(sys.argv[2]) if len(sys.argv) > 2 else 8192
    rng = random.Random(12345)
    M = (1 << NP) - 1
    t0 = time.time()
    _, pis, pos, insts, alias = parse_netlist(f"net/{top}.v")
    cells = sorted({c for c, _, _ in insts})
    lib = load_lib_funcs(cells)
    # ---- build gate list
    PI = [n for n in pis if n != 'clk']
    gates = []     # (fn, in_nets list, out_net, cellname)
    ppi, ppo = [], []   # flop Q nets, flop D nets
    const = {}
    drv = {}
    for cell, iname, pins in insts:
        if 'dfxtp' in cell:
            ppi.append(pins['Q']); ppo.append(pins['D']); continue
        pdefs = lib[cell]
        outpins = [p for p, (d, f) in pdefs.items() if d == 'output' and f and p in pins]
        if cell.endswith('conb_1'):
            for p in outpins:
                const[pins[p]] = 1 if p == 'HI' else 0
            continue
        for op in outpins:
            f = pdefs[op][1]
            inpins = sorted({x for x in re.findall(r'[A-Za-z_]\w*', f)}, key=lambda x: x)
            inpins = [x for x in inpins if x in pins]
            code = f"lambda {','.join(inpins)}: ({pyexpr(f)})"
            fn = eval(code)
            gates.append(dict(fn=fn, ins=[pins[x] for x in inpins], pnames=inpins, out=pins[op], cell=cell, f=f))
    # outputs aliased to internal nets
    PO = [alias.get(n, n) for n in pos]
    obs = PO + ppo
    # topological order
    producers = {g['out']: gi for gi, g in enumerate(gates)}
    srcs = set(PI) | set(ppi) | set(const)
    order, state = [], {}
    sys.setrecursionlimit(100000)
    def visit(gi):
        if state.get(gi) == 2: return
        for n in gates[gi]['ins']:
            if n in producers: visit(producers[n])
            else: assert n in srcs, (n, gates[gi]['cell'])
        state[gi] = 2; order.append(gi)
    for gi in range(len(gates)): visit(gi)
    idx = {gi: k for k, gi in enumerate(order)}
    G = [gates[gi] for gi in order]
    for k, g in enumerate(G): g['k'] = k
    producers = {g['out']: k for k, g in enumerate(G)}
    fanout = defaultdict(list)          # net -> [(gate k, pin position)]
    for k, g in enumerate(G):
        for pi_, n in enumerate(g['ins']): fanout[n].append((k, pi_))
    obs_set = set(obs)
    # ---- good simulation
    val = {}
    for n in PI + ppi: val[n] = rng.getrandbits(NP)
    for n, c in const.items(): val[n] = M if c else 0
    for g in G:
        val[g['out']] = g['fn'](*[val[n] for n in g['ins']]) & M
    good = val

    # ---- fault list
    faults = []   # ('stem', net, sa) | ('br', gate k, pin pos, sa)
    stem_nets = [n for n in PI + ppi] + [g['out'] for g in G]
    for n in stem_nets:
        for sa in (0, 1): faults.append(('stem', n, sa))
        nfan = len(fanout[n]) + (1 if n in obs_set else 0)
        if nfan > 1:
            for (k, p) in fanout[n]:
                for sa in (0, 1): faults.append(('br', k, p, sa))

    def simulate(fault, vals_good, nbits, MM):
        """event-driven faulty sim; returns diff bitmask at observation points."""
        over = {}
        heap = []
        queued = set()
        if fault[0] == 'stem':
            _, net, sa = fault
            fv = MM if sa else 0
            if fv == vals_good[net]: return 0
            over[net] = fv
            for (k, p) in fanout[net]:
                if k not in queued: queued.add(k); heapq.heappush(heap, k)
            start_gate = None
        else:
            _, k0, p0, sa = fault
            queued.add(k0); heapq.heappush(heap, k0)
        while heap:
            k = heapq.heappop(heap)
            g = G[k]
            args = []
            for pi_, n in enumerate(g['ins']):
                if fault[0] == 'br' and k == fault[1] and pi_ == fault[2]:
                    args.append(MM if fault[3] else 0)
                else:
                    args.append(over.get(n, vals_good[n]))
            nv = g['fn'](*args) & MM
            o = g['out']
            if nv != over.get(o, vals_good[o]):
                over[o] = nv
                for (k2, p2) in fanout[o]:
                    if k2 not in queued: queued.add(k2); heapq.heappush(heap, k2)
            elif o in over and nv == vals_good[o]:
                del over[o]
        d = 0
        for n in obs:
            if n in over: d |= over[n] ^ vals_good[n]
        return d

    # ---- random-pattern fault simulation (no dropping -> full detection mask per fault)
    det = {}
    for f in faults:
        det[f] = simulate(f, good, NP, M)
    detected = [f for f in faults if det[f]]
    undet = [f for f in faults if not det[f]]
    # coverage vs #patterns
    firsts = [(d & -d).bit_length() - 1 for d in (det[f] for f in detected)]
    firsts.sort()
    curve = []
    n = 1
    import bisect
    while n <= NP:
        curve.append((n, bisect.bisect_left(firsts, n) / len(faults)))
        n *= 2
    first_set = set(firsts)
    last_set = {det[f].bit_length() - 1 for f in detected}
    # greedy set-cover compaction (exact detection masks): iterate picks of patterns
    # build pattern -> fault bitmask via transposition on demand
    fid = {f: i for i, f in enumerate(detected)}
    pat_cov = defaultdict(int)
    for f in detected:
        d = det[f]; b = 1 << fid[f]
        while d:
            low = d & -d
            pat_cov[low.bit_length() - 1] |= b
            d ^= low
    remaining = (1 << len(detected)) - 1
    chosen = []
    cand = dict(pat_cov)
    while remaining:
        best = max(cand, key=lambda p: bin(cand[p] & remaining).count('1'))
        gain = cand[best] & remaining
        if not gain: break
        chosen.append(best); remaining &= ~gain
        del cand[best]
    # ---- SAT top-up for undetected faults
    nvars = [0]
    gv = {}
    def newv():
        nvars[0] += 1; return nvars[0]
    base_clauses = []
    for n in PI + ppi + list(const): gv[n] = newv()
    for n, c in const.items(): base_clauses.append([gv[n] if c else -gv[n]])
    def gate_clauses(g, in_vars, out_var, out):
        k = len(in_vars)
        for m in range(1 << k):
            args = [(m >> i) & 1 for i in range(k)]
            r = g['fn'](*args) & 1
            cl = [(-v if a else v) for v, a in zip(in_vars, args)]
            cl.append(out_var if r else -out_var)
            out.append(cl)
    for g in G:
        gv[g['out']] = newv()
        gate_clauses(g, [gv[n] for n in g['ins']], gv[g['out']], base_clauses)
    sat_patterns = []
    untestable = []
    sat_det = 0
    remaining_faults = list(undet)
    def cone_from_fault(f):
        if f[0] == 'stem':
            seeds = [k for (k, p) in fanout[f[1]]]
        else:
            seeds = [f[1]]
        seen = set(); stack = list(seeds)
        while stack:
            k = stack.pop()
            if k in seen: continue
            seen.add(k)
            for (k2, p2) in fanout[G[k]['out']]: stack.append(k2)
        return sorted(seen)
    pending = list(undet)
    covered = set()
    for f in pending:
        if f in covered: continue
        cone = cone_from_fault(f)
        conet = {G[k]['out'] for k in cone}
        cl = list(base_clauses)
        fv = {}
        T = newv(); cl.append([T])
        def faulty_in(k, pi_, n):
            if f[0] == 'br' and k == f[1] and pi_ == f[2]:
                return T if f[3] else -T
            if f[0] == 'stem' and n == f[1]:
                return T if f[2] else -T
            return fv.get(n, gv[n])
        obsv = []
        # for stem fault on a gate-output net inside cone/driven net: handle override of output var
        for k in cone:
            g = G[k]
            ov = newv(); fv[g['out']] = ov
            gate_clauses(g, [faulty_in(k, pi_, n) for pi_, n in enumerate(g['ins'])], ov, cl)
        if f[0] == 'stem' and f[1] in obs_set:
            # stem observed directly
            d = newv(); a = gv[f[1]]; b = (T if f[2] else -T)
            cl += [[-d, a, b], [-d, -a, -b], [d, -a, b], [d, a, -b]]
            obsv.append(d)
        for n in obs:
            if n in conet:
                d = newv(); a = gv[n]; b = fv[n]
                cl += [[-d, a, b], [-d, -a, -b], [d, -a, b], [d, a, -b]]
                obsv.append(d)
        # excite: for stem, good value must differ from sa; (implied by observation)
        if not obsv:
            untestable.append(f); continue
        cl.append(obsv)
        # stem fault on a gate-driven net whose consumers are in the cone: faulty copies read T via faulty_in
        sol = Cadical153(bootstrap_with=cl)
        if sol.solve():
            model = set(l for l in sol.get_model() if l > 0)
            pat = {n: (1 if gv[n] in model else 0) for n in PI + ppi}
            sat_patterns.append(pat)
            # simulate this single pattern against all not-yet-covered faults
            v1 = {n: pat[n] for n in pat}
            for n_, c in const.items(): v1[n_] = c
            for g in G: v1[g['out']] = g['fn'](*[v1[n] for n in g['ins']]) & 1
            for f2 in pending:
                if f2 not in covered and simulate(f2, v1, 1, 1):
                    covered.add(f2)
            assert simulate(f, v1, 1, 1), ('SAT pattern failed to detect', f)
            covered.add(f)
        else:
            untestable.append(f)
        sol.delete()
    sat_det = len(covered)

    # ---- self-validation
    full_ok = True
    for f in rng.sample(faults, min(60, len(faults))):
        vv = dict(good)
        for g in G:
            ins = []
            for pi_, n in enumerate(g['ins']):
                if f[0] == 'br' and g['k'] == f[1] and pi_ == f[2]: ins.append(M if f[3] else 0)
                elif f[0] == 'stem' and n == f[1]: ins.append(M if f[2] else 0)
                else: ins.append(vv[n])
            vv[g['out']] = g['fn'](*ins) & M
        d = 0
        for n in obs:
            x = vv[n]
            if f[0] == 'stem' and n == f[1]: x = M if f[2] else 0
            d |= x ^ good[n]
        if d != det[f]: full_ok = False
    # untestable faults must survive a much larger random simulation
    NP2 = 1 << 16; M2 = (1 << NP2) - 1
    v2 = {}
    for n in PI + ppi: v2[n] = rng.getrandbits(NP2)
    for n_, c in const.items(): v2[n_] = M2 if c else 0
    for g in G: v2[g['out']] = g['fn'](*[v2[n] for n in g['ins']]) & M2
    unt_ok = all(simulate(f, v2, NP2, M2) == 0 for f in untestable)
    print("VALIDATION fullsim_match", full_ok, "untestable_survive_64k_random", unt_ok)
    nF = len(faults)
    nU = len(untestable)
    res = dict(
        design=top, n_gates=len(G), n_flops=len(ppi), n_pi=len(PI), n_po=len(PO),
        n_faults=nF, n_rand_patterns=NP,
        rand_detected=len(detected), rand_fc=len(detected) / nF,
        curve=curve,
        pat_first_detect=len(first_set), pat_last_detect=len(last_set), pat_greedy=len(chosen),
        sat_patterns=len(sat_patterns), sat_detected=sat_det, untestable=nU,
        final_fc=(len(detected) + sat_det) / nF,
        final_tc=(len(detected) + sat_det) / max(1, nF - nU),
        total_patterns_compacted=len(chosen) + len(sat_patterns),
        validated=bool(full_ok and unt_ok),
        runtime_s=round(time.time() - t0, 1),
    )
    json.dump(res, open(f"log/{top}_atpg.json", "w"), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'curve'}))

main()
