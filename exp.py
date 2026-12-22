"""Experiments on full-scan combinational models: ISCAS'89 cores (.bench), fault collapsing, random+SAT ATPG,
launch-on-capture transition faults, LFSR/MISR LBIST. Works on core.Net objects and BenchNet."""
import sys, re, json, time, random, heapq, bisect, itertools
sys.path.insert(0, '.')
from core import *
from pysat.solvers import Cadical153

class BenchNet(Net):
    def __init__(self, path):
        PI, PO, gates = [], [], []
        fn_map = {'AND': lambda *a: _red(a, lambda x, y: x & y), 'NAND': None, 'OR': lambda *a: _red(a, lambda x, y: x | y), 'NOR': None,
                  'XOR': lambda *a: _red(a, lambda x, y: x ^ y), 'XNOR': None, 'NOT': None, 'BUF': lambda a: a, 'BUFF': lambda a: a}
        for line in open(path):
            line = line.strip()
            if not line or line.startswith('#'): continue
            m = re.match(r'INPUT\((\S+)\)', line)
            if m: PI.append(m.group(1)); continue
            m = re.match(r'OUTPUT\((\S+)\)', line)
            if m: PO.append(m.group(1)); continue
            m = re.match(r'(\S+)\s*=\s*(\w+)\((.*)\)', line)
            if m:
                out, t, ins = m.group(1), m.group(2).upper(), [x.strip() for x in m.group(3).split(',')]
                gates.append((out, t, ins))
        self.PI = PI; self.ppi = []; self.ppo = []; self.flops = []; self.const = {}
        self.PO = PO; self.pos_names = PO; self.obs = PO; self.obs_set = set(PO)
        G = []
        for out, t, ins in gates:
            base = t.replace('N', '', 1) if t in ('NAND', 'NOR', 'XNOR') else t
            inv = t in ('NAND', 'NOR', 'XNOR', 'NOT')
            if t == 'NOT': base = 'BUF'
            f0 = {'AND': lambda *a: _red(a, lambda x, y: x & y), 'OR': lambda *a: _red(a, lambda x, y: x | y),
                  'XOR': lambda *a: _red(a, lambda x, y: x ^ y), 'BUF': lambda a: a, 'BUFF': lambda a: a}[base]
            fn = (lambda f0: (lambda *a: ~f0(*a)))(f0) if inv else f0
            G.append(dict(fn=fn, ins=ins, out=out, cell=t))
        producers = {g['out']: i for i, g in enumerate(G)}
        order, state = [], {}
        sys.setrecursionlimit(1000000)
        # iterative topological sort
        for i0 in range(len(G)):
            if state.get(i0) == 2: continue
            stack = [(i0, 0)]
            while stack:
                gi, st = stack.pop()
                if st == 0:
                    if state.get(gi) == 2: continue
                    stack.append((gi, 1))
                    for n in G[gi]['ins']:
                        if n in producers and state.get(producers[n]) != 2: stack.append((producers[n], 0))
                else:
                    if state.get(gi) != 2: state[gi] = 2; order.append(gi)
        self.G = [G[i] for i in order]
        for k, g in enumerate(self.G): g['k'] = k
        self.fanout = defaultdict(list)
        for k, g in enumerate(self.G):
            for p, n in enumerate(g['ins']): self.fanout[n].append((k, p))

def _red(a, f):
    r = a[0]
    for x in a[1:]: r = f(r, x)
    return r

# ---------------------------------------------------------------- collapsing (local equivalence by truth table)
def collapse(net):
    """Returns (n_total, n_collapsed). Faults: stem/branch as in Net.faults(). Two faults are merged when they are local functional equivalents."""
    fl = net.faults()
    idx = {f: i for i, f in enumerate(fl)}
    par = list(range(len(fl)))
    def find(x):
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    def union(a, b): par[find(a)] = find(b)
    def inpin_fault(k, p, sa):
        g = net.G[k]; n = g['ins'][p]
        br = ('br', k, p, sa)
        if br in idx: return idx[br]
        return idx.get(('stem', n, sa))      # fanout-free net: stem fault is the pin fault
    for k, g in enumerate(net.G):
        nin = len(g['ins'])
        if nin > 10: continue
        def table(forced_pin=None, forced_val=None, out_force=None):
            t = 0
            for m in range(1 << nin):
                args = [(m >> i) & 1 for i in range(nin)]
                if forced_pin is not None: args[forced_pin] = forced_val
                r = (g['fn'](*args) & 1) if out_force is None else out_force
                t |= r << m
            return t
        sig = {}
        for sa in (0, 1):
            o = idx.get(('stem', g['out'], sa))
            if o is not None: sig.setdefault(table(out_force=sa), []).append(o)
            for p in range(nin):
                f = inpin_fault(k, p, sa)
                if f is not None: sig.setdefault(table(p, sa), []).append(f)
        for _, lst in sig.items():
            # only valid to merge the output stem fault of a gate whose net is read exactly through this gate output (always true: stem fault on gate output)
            for a in lst[1:]: union(lst[0], a)
    rep = {f: find(i) for i, f in enumerate(fl)}
    return len(fl), len(set(rep.values())), rep

# ---------------------------------------------------------------- random ATPG + SAT top-up
def random_atpg(net, NP, seed=12345, faults=None):
    rng = random.Random(seed); M = (1 << NP) - 1
    a = {n: rng.getrandbits(NP) for n in net.PI + net.ppi}
    good = net.evaluate(a, NP)
    faults = faults or net.faults()
    det = {f: net.fsim(f, good, NP) for f in faults}
    return a, good, det, faults

def curve_of(det, faults, NP):
    firsts = sorted(((d & -d).bit_length() - 1) for d in det.values() if d)
    out = []; n = 1
    while n <= NP:
        out.append((n, bisect.bisect_left(firsts, n) / len(faults))); n *= 2
    return out

def greedy_compact(det):
    detected = [f for f, d in det.items() if d]
    fid = {f: i for i, f in enumerate(detected)}
    pat = defaultdict(int)
    for f in detected:
        d = det[f]; b = 1 << fid[f]
        while d:
            low = d & -d; pat[low.bit_length() - 1] |= b; d ^= low
    remaining = (1 << len(detected)) - 1; chosen = []
    while remaining:
        best = max(pat, key=lambda p: bin(pat[p] & remaining).count('1'))
        gain = pat[best] & remaining
        if not gain: break
        chosen.append(best); remaining &= ~gain; del pat[best]
    return chosen

class SAT:
    def __init__(self, net, frames=1):
        self.net = net; self.frames = frames; self.prod = {g['out']: g['k'] for g in net.G}
        self.nv = 0; self.base = []
        self.gv = [dict() for _ in range(frames)]; self.gcl = {}
        for n in net.PI + net.ppi + list(net.const):
            self.gv[0][n] = self.new()
        for n, c in net.const.items(): self.base.append([self.gv[0][n] if c else -self.gv[0][n]])
        for fr in range(frames):
            if fr > 0:
                for n in net.PI: self.gv[fr][n] = self.gv[0][n]
                for n, c in net.const.items(): self.gv[fr][n] = self.gv[0][n]
                for q, d in zip(net.ppi, net.ppo): self.gv[fr][q] = self.gv[fr - 1][d]
            for g in net.G:
                o = self.new(); self.gv[fr][g['out']] = o
                cl_ = []; self.gate(g, [self.gv[fr][n] for n in g['ins']], o, cl_)
                self.base.extend(cl_); self.gcl[(fr, g['k'])] = cl_
    def new(self): self.nv += 1; return self.nv
    def gate(self, g, iv, ov, out):
        k = len(iv)
        for m in range(1 << k):
            args = [(m >> i) & 1 for i in range(k)]
            r = g['fn'](*args) & 1
            out.append([(-v if a else v) for v, a in zip(iv, args)] + [ov if r else -ov])
    def cone(self, f):
        net = self.net
        seeds = [k for (k, p) in net.fanout[f[1]]] if f[0] == 'stem' else [f[1]]
        seen = set(); st = list(seeds)
        while st:
            k = st.pop()
            if k in seen: continue
            seen.add(k)
            for (k2, p2) in net.fanout[net.G[k]['out']]: st.append(k2)
        return sorted(seen)
    def solve(self, f, init=None):
        """Find a pattern (assign to PI+ppi of frame 0) detecting fault f in the last frame; init=(net,val) extra frame-0 condition (transition launch)."""
        net = self.net; gv = self.gv[-1]
        cone = self.cone(f); conet = {net.G[k]['out'] for k in cone}
        if self.frames == 1:
            # cone-limited good circuit: transitive fan-in of every net read by the faulty cone or observed
            prod = self.prod
            need = set()
            for k in cone:
                need.update(net.G[k]['ins'])
            need.update(n for n in net.obs if n in conet)
            if f[0] == 'stem': need.add(f[1])
            stack = list(need); gates_needed = set()
            while stack:
                n = stack.pop()
                k = prod.get(n)
                if k is None or k in gates_needed: continue
                gates_needed.add(k); stack.extend(net.G[k]['ins'])
            cl = []
            for n, c in net.const.items(): cl.append([self.gv[0][n] if c else -self.gv[0][n]])
            for k in gates_needed: cl.extend(self.gcl[(0, k)])
        else:
            cl = list(self.base)
        if init is not None: n0, v0 = init; cl.append([self.gv[0][n0] if v0 else -self.gv[0][n0]])
        T = self.new(); cl.append([T]); fv = {}
        base_nv = self.nv
        def fin(k, p, n):
            if f[0] == 'br' and k == f[1] and p == f[2]: return T if f[3] else -T
            if f[0] == 'stem' and n == f[1]: return T if f[2] else -T
            return fv.get(n, gv[n])
        for k in cone:
            g = net.G[k]; ov = self.new(); fv[g['out']] = ov
            self.gate(g, [fin(k, p, n) for p, n in enumerate(g['ins'])], ov, cl)
        obsv = []
        def xor(a, b):
            d = self.new(); cl.extend([[-d, a, b], [-d, -a, -b], [d, -a, b], [d, a, -b]]); return d
        if f[0] == 'stem' and f[1] in net.obs_set: obsv.append(xor(gv[f[1]], T if f[2] else -T))
        for n in net.obs:
            if n in conet: obsv.append(xor(gv[n], fv[n]))
        if not obsv:
            self.nv = base_nv; return None
        cl.append(obsv)
        s = Cadical153(bootstrap_with=cl)
        ok = s.solve()
        res = None
        if ok:
            model = set(l for l in s.get_model() if l > 0)
            g0 = self.gv[0]
            res = {n: (1 if g0[n] in model else 0) for n in net.PI + net.ppi}
        s.delete(); self.nv = base_nv
        return res if ok else False    # dict = pattern, False = untestable, None = unobservable (untestable)

def sat_topup(net, undet, budget_s, det_fn, frames=1, init_fn=None):
    """Returns (patterns, untestable list, aborted list, detected-by-sat count)."""
    S = SAT(net, frames); t0 = time.time()
    pats, unt, abort, covered = [], [], [], set()
    for f in undet:
        if f in covered: continue
        if time.time() - t0 > budget_s: abort.append(f); continue
        r = S.solve(f, init_fn(f) if init_fn else None)
        if r is None or r is False: unt.append(f); continue
        assert det_fn(f, r), ('SAT pattern does not detect target', f)
        pats.append(r); covered.add(f)
        for f2 in undet:
            if f2 not in covered and f2 not in abort and det_fn(f2, r): covered.add(f2)
    return pats, unt, [f for f in abort if f not in covered], len(covered)

def sa_detects(net):
    cache = {}
    def fn(f, pat):
        if cache.get('id') != id(pat): cache['id'] = id(pat); cache['v'] = net.evaluate(pat, 1); cache['pat'] = pat
        return net.fsim(f, cache['v'], 1) != 0
    return fn

# ---------------------------------------------------------------- transition (LOC)
def loc_random(net, NP, seed=4242):
    rng = random.Random(seed); M = (1 << NP) - 1
    a1 = {n: rng.getrandbits(NP) for n in net.PI + net.ppi}
    v1 = net.evaluate(a1, NP)
    a2 = dict(a1)
    for q, d in zip(net.ppi, net.ppo): a2[q] = v1[d]
    v2 = net.evaluate(a2, NP)
    return a1, v1, a2, v2

def tf_init_net(net, f):
    return f[1] if f[0] == 'stem' else net.G[f[1]]['ins'][f[2]]

def tf_detect_mask(net, f, v1, v2, NP):
    M = (1 << NP) - 1
    n = tf_init_net(net, f); sa = f[2] if f[0] == 'stem' else f[3]
    launch = (~v1[n] & M) if sa == 0 else v1[n]        # STR (sa0 in frame 2) needs 0 in frame 1; STF needs 1
    if not launch: return 0
    return launch & net.fsim(f, v2, NP)

# ---------------------------------------------------------------- LBIST
def lfsr_patterns(net, NP, chains, width=32, taps=(31, 21, 1, 0), seed=0xACE1B7E5):
    """STUMPS-style: LFSR (Fibonacci), phase shifter = XOR of 3 LFSR bits per chain input, PI driven from phase-shifter outputs too.
    chains: list of lists of ppi nets (scan order, index 0 nearest scan-in). Returns assignment dict of NP-bit ints."""
    state = seed & ((1 << width) - 1)
    mask = (1 << width) - 1
    rngp = random.Random(99)
    nsrc = len(chains) + max(1, len(net.PI))
    ps = [tuple(rngp.sample(range(width), 3)) for _ in range(nsrc)]
    Lmax = max((len(c) for c in chains), default=0)
    bits = defaultdict(int)   # net -> int over patterns
    def step():
        nonlocal state
        fb = 0
        for t in taps: fb ^= (state >> t) & 1
        state = ((state << 1) | fb) & mask
    def out(i):
        a, b, c = ps[i]; return ((state >> a) ^ (state >> b) ^ (state >> c)) & 1
    for p in range(NP):
        for t in range(Lmax):
            step()
            for ci, ch in enumerate(chains):
                L = len(ch); j = Lmax - 1 - t
                if j < L: bits[ch[j]] |= out(ci) << p
        step()
        for i, n in enumerate(net.PI): bits[n] |= out(len(chains) + i) << p
    return {n: bits[n] for n in net.PI + net.ppi}

def misr_alias(net, good, det_faults, NP, w, obs_order=None, seed=5):
    """Empirical aliasing of a w-bit MISR (poly taps fixed) with XOR-fold of observation points onto stages."""
    polys = {8: 0x1D, 16: 0x1021, 32: 0x04C11DB7}
    poly = polys[w]
    def step_vec(v):    # A * v : shift left with feedback
        hi = (v >> (w - 1)) & 1
        v = (v << 1) & ((1 << w) - 1)
        return v ^ (poly if hi else 0)
    # influence of an input bit at stage s at time t on the final signature
    inf = [[0] * w for _ in range(NP)]
    for s in range(w):
        v = 1 << s
        for k in range(NP):
            inf[NP - 1 - k][s] = v; v = step_vec(v)
    obs = net.obs
    alias = 0; tot = 0
    for f in det_faults:
        # recompute faulty responses to get the error stream per observation point
        err = net.fsim_err(f, good, NP)
        sig = 0
        for j, n in enumerate(obs):
            e = err.get(n, 0); s = j % w
            while e:
                low = e & -e; t = low.bit_length() - 1; sig ^= inf[t][s]; e ^= low
        tot += 1
        if sig == 0: alias += 1
    return alias, tot

def _fsim_err(self, fault, good, nbits):
    M = (1 << nbits) - 1
    over = {}; heap = []; queued = set()
    if fault[0] == 'stem':
        _, net, sa = fault; fv = M if sa else 0
        if fv == good[net]: return {}
        over[net] = fv
        for (k, p) in self.fanout[net]:
            if k not in queued: queued.add(k); heapq.heappush(heap, k)
    else:
        queued.add(fault[1]); heapq.heappush(heap, fault[1])
    while heap:
        k = heapq.heappop(heap); g = self.G[k]; args = []
        for p, n in enumerate(g['ins']):
            if fault[0] == 'br' and k == fault[1] and p == fault[2]: args.append(M if fault[3] else 0)
            else: args.append(over.get(n, good[n]))
        nv = g['fn'](*args) & M; o = g['out']
        if nv != over.get(o, good[o]):
            over[o] = nv
            for (k2, p2) in self.fanout[o]:
                if k2 not in queued: queued.add(k2); heapq.heappush(heap, k2)
        elif o in over and nv == good[o]: del over[o]
    return {n: over[n] ^ good[n] for n in self.obs if n in over}
Net.fsim_err = _fsim_err
