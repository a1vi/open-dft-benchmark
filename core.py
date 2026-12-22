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


def parse_aliases(s):
    """assign lhs = rhs; with optional [hi:lo] slices; whole-vector aliases are expanded bit by bit using declared widths."""
    wid = {}
    for m in re.finditer(r'^\s*(?:input|output|wire)\s+(?:\[(\d+):(\d+)\]\s+)?(\\?\S+?);', s, re.M):
        hi, lo, n = m.groups(); n = n.lstrip('\\')
        if hi is not None and not (hi == lo == '0'): wid[n] = (int(hi), int(lo))
    al = {}
    def tok(t):
        t = t.strip()
        if t.startswith('\\'): return (t[1:].strip(), None, None)
        m = re.fullmatch(r'([\w$.]+)\s*\[(\d+):(\d+)\]', t)
        if m: return (m.group(1), int(m.group(2)), int(m.group(3)))
        return (re.sub(r'\s+', '', t), None, None)
    for m in re.finditer(r'^\s*assign\s+(.+?)\s*=\s*(.+?)\s*;', s, re.M):
        (a, ah, alo), (b, bh, blo) = tok(m.group(1)), tok(m.group(2))
        if ah is not None:
            for i in range(alo, ah + 1): al[f"{a}[{i}]"] = f"{b}[{i - alo + blo}]"
        elif a in wid and b in wid:
            hi, lo = wid[a]
            for i in range(lo, hi + 1): al[f"{a}[{i}]"] = f"{b}[{i}]"
        else: al[a] = b
    return al

def parse_netlist(path):
    s = open(path).read()
    top = re.search(r'module (\w+)\s*\(', s).group(1)
    ins, outs = [], []
    for m in re.finditer(r'^\s*(input|output) (?:\[(\d+):(\d+)\] )?(\\?\S+?);', s, re.M):
        kind, hi, lo, name = m.groups()
        if hi is None or (hi == lo == '0'):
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
    alias = parse_aliases(s)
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

class Net:
    """Combinational model of a full-scan netlist (flop Q = pseudo-PI, flop D = pseudo-PO)."""
    def __init__(self, path):
        _, pis, pos, insts, alias = parse_netlist(path)
        cells = sorted({c for c, _, _ in insts})
        lib = load_lib_funcs(cells)
        self.PI = [n for n in pis if n != 'clk']
        gates = []; self.ppi = []; self.ppo = []; self.flops = []; self.const = {}
        for cell, iname, pins in insts:
            if 'dfxtp' in cell:
                if 'DE' in pins:   # enable flop: next state = DE ? D : Q, modelled as a mux gate observed at the pseudo-output
                    nx = 'nxt__' + iname
                    gates.append(dict(fn=(lambda DE, D, Q: ((DE & D) | (~DE & Q))), ins=[pins['DE'], pins['D'], pins['Q']], out=nx, cell='enflop_mux'))
                    self.ppi.append(pins['Q']); self.ppo.append(nx); self.flops.append((iname, pins['Q'], nx, pins)); continue
                self.ppi.append(pins['Q']); self.ppo.append(pins['D']); self.flops.append((iname, pins['Q'], pins['D'], pins)); continue
            pdefs = lib[cell]
            outpins = [p for p, (d, f) in pdefs.items() if d == 'output' and f and p in pins]
            if cell.endswith('conb_1'):
                for p in outpins: self.const[pins[p]] = 1 if p == 'HI' else 0
                continue
            for op in outpins:
                f = pdefs[op][1]
                inpins = [x for x in sorted(set(re.findall(r'[A-Za-z_]\w*', f))) if x in pins]
                fn = eval(f"lambda {','.join(inpins)}: ({pyexpr(f)})")
                gates.append(dict(fn=fn, ins=[pins[x] for x in inpins], out=pins[op], cell=cell))
        self.PO = [alias.get(n, n) for n in pos]
        self.pos_names = pos
        self.obs = self.PO + self.ppo
        producers = {g['out']: gi for gi, g in enumerate(gates)}
        srcs = set(self.PI) | set(self.ppi) | set(self.const)
        order, state = [], {}
        sys.setrecursionlimit(100000)
        def visit(gi):
            if state.get(gi) == 2: return
            for n in gates[gi]['ins']:
                if n in producers: visit(producers[n])
                else: assert n in srcs, n
            state[gi] = 2; order.append(gi)
        for gi in range(len(gates)): visit(gi)
        self.G = [gates[gi] for gi in order]
        for k, g in enumerate(self.G): g['k'] = k
        self.fanout = defaultdict(list)
        for k, g in enumerate(self.G):
            for p, n in enumerate(g['ins']): self.fanout[n].append((k, p))
        self.obs_set = set(self.obs)

    def evaluate(self, assign, nbits=1):
        """assign: net -> int bitvector (nbits wide) for PI+ppi; returns dict of all nets."""
        M = (1 << nbits) - 1
        v = dict(assign)
        for n, c in self.const.items(): v[n] = M if c else 0
        for g in self.G: v[g['out']] = g['fn'](*[v[n] for n in g['ins']]) & M
        return v

    def faults(self):
        fl = []
        for n in self.PI + self.ppi + [g['out'] for g in self.G]:
            for sa in (0, 1): fl.append(('stem', n, sa))
            if len(self.fanout[n]) + (1 if n in self.obs_set else 0) > 1:
                for (k, p) in self.fanout[n]:
                    for sa in (0, 1): fl.append(('br', k, p, sa))
        return fl

    def fsim(self, fault, good, nbits):
        """event-driven faulty simulation, returns diff mask over observation points."""
        M = (1 << nbits) - 1
        over = {}; heap = []; queued = set()
        if fault[0] == 'stem':
            _, net, sa = fault
            fv = M if sa else 0
            if fv == good[net]: return 0
            over[net] = fv
            for (k, p) in self.fanout[net]:
                if k not in queued: queued.add(k); heapq.heappush(heap, k)
        else:
            queued.add(fault[1]); heapq.heappush(heap, fault[1])
        while heap:
            k = heapq.heappop(heap); g = self.G[k]
            args = []
            for p, n in enumerate(g['ins']):
                if fault[0] == 'br' and k == fault[1] and p == fault[2]: args.append(M if fault[3] else 0)
                else: args.append(over.get(n, good[n]))
            nv = g['fn'](*args) & M; o = g['out']
            if nv != over.get(o, good[o]):
                over[o] = nv
                for (k2, p2) in self.fanout[o]:
                    if k2 not in queued: queued.add(k2); heapq.heappush(heap, k2)
            elif o in over and nv == good[o]: del over[o]
        d = 0
        for n in self.obs:
            if n in over: d |= over[n] ^ good[n]
        return d
