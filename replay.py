"""Replay an exported ATPG test set through the stitched scan netlist in Verilator and inject gate-level stuck-at faults.
usage: python3 -I replay.py <design> <k> <patterns.json> <nfaults> [seed]
 1. fault-free replay: shift in each pattern, capture, shift out; compare with responses of the pre-scan model.
 2. fault injection: sampled gate-output stuck-at faults forced in the scan netlist; observed detection = any mismatch.
    Predicted detection = fault simulation of the same test set on the pre-scan model (and, for SAT-proved untestable faults, 'not detected')."""
import sys, re, json, random, subprocess, os, time
sys.path.insert(0, '.')
from core import *
from shiftsim import cells_v, ports, chains_of, VER

d, k, pf, NF = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
seed = int(sys.argv[5]) if len(sys.argv) > 5 else 2026
frac = float(sys.argv[6]) if len(sys.argv) > 6 else 1.0
scan = f"net/{d}_scan{k}.v"
M = Net(f"net/{d}.v")
TS = json.load(open(pf)); srcs = TS['srcs']; pats = TS['patterns']; pats = pats[:max(1, int(len(pats) * frac))]; NPAT = len(pats)
chains, insts = chains_of(scan, M)
fl = {n: (q, dd) for n, q, dd, _ in M.flops}
P = ports(scan)
src = open(scan).read()
alias = parse_aliases(src)
obs_port = {}
for kind, name, w, lo in P:
    if kind != 'output': continue
    for i in range(w):
        pn = name if lo is None else f"{name}[{lo+i}]"; obs_port[pn] = alias.get(pn, pn)
net2port = {}
for pn, nn in obs_port.items(): net2port.setdefault(nn, []).append(pn)
for c in chains:
    assert c['endq'] in net2port, ("chain end not visible", c['endq'])
    c['obs'] = sorted(net2port[c['endq']], key=lambda x: (not x.startswith('scan_out'), x))[0]
Lmax = max(len(c['flops']) for c in chains)
in_ports = [p for p in P if p[0] == 'input' and p[1] != 'clk']; out_ports = [p for p in P if p[0] == 'output']
in_bits = [n if lo is None else f"{n}[{lo+i}]" for _, n, w, lo in in_ports for i in range(w)]
out_bits = [n if lo is None else f"{n}[{lo+i}]" for _, n, w, lo in out_ports for i in range(w)]
ioff = {b: i for i, b in enumerate(in_bits)}; ooff = {b: i for i, b in enumerate(out_bits)}
se = 'scan_enable_0'
stim, expc = [], []
def cyc(inv, exp):
    stim.append("".join(str(inv[b]) for b in reversed(in_bits))); expc.append("".join(exp.get(b, 'x') for b in reversed(out_bits)))
pi_cur = {n: 0 for n in M.PI}; prev_resp = None
for p in range(NPAT + 1):
    pat = pats[p] if p < NPAT else None
    load = {n: (pat[fl[n][0]] if pat else 0) for n in fl}
    pi = {n: (pat[n] if pat else 0) for n in M.PI}
    for t in range(Lmax):
        inv = {b: 0 for b in in_bits}; inv[se] = 1
        for n in M.PI: inv[n] = pi_cur[n]
        exp = {}
        for c in chains:
            L = len(c['flops']); j = Lmax - 1 - t
            inv[c['si']] = load[c['flops'][j]] if j < L else 0
            if prev_resp is not None and t < L: exp[c['obs']] = str(prev_resp[c['flops'][L - 1 - t]])
        cyc(inv, exp)
    if p == NPAT: break
    assign = {fl[n][0]: load[n] for n in fl}; assign.update(pi)
    v = M.evaluate(assign)
    inv = {b: 0 for b in in_bits}; inv[se] = 0
    for n in M.PI: inv[n] = pi[n]
    exp = {pn: str(v[nn] if nn in v else 0) for pn, nn in zip(M.pos_names, M.PO) if pn in ooff}
    cyc(inv, exp)
    prev_resp = {n: v[fl[n][1]] for n in fl}; pi_cur = pi

# ---- fault sample: gate-output stems; predicted detection from the pre-scan model on the same test set
rng = random.Random(seed)
srcv = {n: 0 for n in srcs}
a = {n: sum(((pats[i][n]) << i) for i in range(NPAT)) for n in srcs}
good = M.evaluate(a, NPAT)
gate_outs = [g['out'] for g in M.G if not g['out'].startswith('nxt__')]
cand = [('stem', n, sa) for n in gate_outs for sa in (0, 1)]
rng.shuffle(cand)
go = set(gate_outs)
unt = [tuple(f) for f in TS.get('untestable', []) if frac >= 1.0 and f[0] == 'stem' and f[1] in go][:max(10, NF // 5)]
cand = unt + cand
sample = []; seen = set()
for f in cand:
    if f[1] in seen: continue
    seen.add(f[1]); sample.append(f)
    if len(sample) >= NF: break
pred = {f: bool(M.fsim(f, good, NPAT)) for f in sample}
# locate each sampled net's driver pin in the scan netlist text
cellins = list(re.finditer(r'^(\s*)(sky130_fd_sc_hd__\w+)\s+(\S+)\s*\((.*?)\);', src, re.M | re.S))
lib = load_lib_funcs(sorted({m.group(2) for m in cellins}))
drv = {}
for m in cellins:
    cell = m.group(2)
    for pm in re.finditer(r'\.(\w+)\(\s*(\S+?)\s*\)', m.group(4)):
        pin, net = pm.group(1), pm.group(2)
        if lib[cell][pin][0] == 'output': drv[net.lstrip('\\')] = (m, pin, net)
inj = []; fid_of = {}
text = src; repl = []
for kf, f in enumerate(sample):
    n = f[1]
    if n not in drv: continue
    m, pin, raw = drv[n]
    fid_of[f] = kf
    inj.append((f, kf, raw, pin, m))
# rebuild text: for every injected driver, reconnect the pin to a fresh wire and add the override assign
edits = []
for f, kf, raw, pin, m in inj:
    body = m.group(4); bs = m.start(4)
    pm = re.search(r'\.' + pin + r'\(\s*' + re.escape(raw) + r'\s*\)', body)
    edits.append((bs + pm.start(), bs + pm.end(), f".{pin}(fw_{kf})"))
edits.sort(reverse=True)
for s0, e0, rep in edits: text = text[:s0] + rep + text[e0:]
decls = "".join(f"  wire fw_{kf};\n" for _, kf, *_ in inj)
assigns = "".join(f"  assign {raw} = (fid == {kf}) ? {1 if f[2] else 0}'b{f[2]} : fw_{kf};\n".replace(f"{1 if f[2] else 0}'b", "1'b") for f, kf, raw, pin, m in inj)
# simplest: one fid per (net, sa)
assigns = "".join(f"  assign {raw} = (fid == {kf}) ? 1'b{f[2]} : fw_{kf};\n" for f, kf, raw, pin, m in inj)
extra = "  reg [31:0] fid; initial if (!$value$plusargs(\"fid=%d\", fid)) fid = 32'hFFFFFFFF;\n" + decls + assigns
i = text.rindex("endmodule"); text = text[:i] + extra + text[i:]
tag = f"{d}_k{k}_replay{int(frac*100)}"; os.makedirs("vsim", exist_ok=True)
fscan = f"vsim/{tag}_faulty.v"; open(fscan, "w").write(text)
open(f"vsim/{tag}.stim", "w").write("\n".join(stim) + "\n")
open(f"vsim/{tag}.exp", "w").write("\n".join(e.replace('x', '0') for e in expc) + "\n")
open(f"vsim/{tag}.msk", "w").write("\n".join("".join('0' if ch == 'x' else '1' for ch in e) for e in expc) + "\n")
cells_v(scan, f"vsim/{tag}_cells.v")
conn = [".clk(clk)"]
for _, name, w, lo in in_ports:
    h = ioff[name if lo is None else f"{name}[{lo}]"]; conn.append(f".{name}(iv[{h + w - 1}:{h}])" if lo is not None else f".{name}(iv[{h}])")
for _, name, w, lo in out_ports:
    o = ooff[name if lo is None else f"{name}[{lo}]"]; conn.append(f".{name}(ov[{o + w - 1}:{o}])" if lo is not None else f".{name}(ov[{o}])")
NI, NO = len(in_bits), len(out_bits)
tb = f"""module tb;
  reg clk = 0; reg [{NI-1}:0] iv = 0; wire [{NO-1}:0] ov;
  {d} dut({', '.join(conn)});
  reg [{NI-1}:0] sm [0:{len(stim)-1}]; reg [{NO-1}:0] em [0:{len(stim)-1}]; reg [{NO-1}:0] mm [0:{len(stim)-1}];
  reg [{NO-1}:0] ev, mv; integer i, j, errs, checks, n;
  initial begin
    n = {len(stim)}; errs = 0; checks = 0;
    $readmemb("vsim/{tag}.stim", sm); $readmemb("vsim/{tag}.exp", em); $readmemb("vsim/{tag}.msk", mm);
    for (i = 0; i < n && errs == 0; i = i + 1) begin
      iv = sm[i]; #2;
      ev = em[i]; mv = mm[i];
      for (j = 0; j < {NO}; j = j + 1) if (mv[j]) begin checks = checks + 1; if (ov[j] !== ev[j]) begin errs = errs + 1; if (errs < 8) $display("ERR line %0d bit %0d", i, j); end end
      clk = 1; #2; clk = 0; #1;
    end
    $display("RESULT cycles=%0d checks=%0d errors=%0d", i, checks, errs);
    $finish;
  end
endmodule
"""
open(f"vsim/{tag}_tb.sv", "w").write(tb)
def build(netfile, out):
    r = subprocess.run([VER, "--binary", "--timing", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-CFLAGS", "-fcoroutines", "-MAKEFLAGS", "VK_PCH_I_FAST= VK_PCH_I_SLOW=", "--top-module", "tb", "-Mdir", f"vsim/obj_{out}_{os.getpid()}",
                        f"vsim/{tag}_tb.sv", netfile, f"vsim/{tag}_cells.v", "-o", "sim"], capture_output=True, text=True)
    if r.returncode: print(r.stdout[-1500:], r.stderr[-1500:]); sys.exit(1)
    return f"vsim/obj_{out}_{os.getpid()}/sim"
def run(exe, fid=None):
    o = subprocess.run([exe] + ([f"+fid={fid}"] if fid is not None else []), capture_output=True, text=True).stdout
    if fid is None and 'ERR' in o: print(o[:600], 'OUTBITS', out_bits[:60])
    m = re.search(r"RESULT cycles=(\d+) checks=(\d+) errors=(\d+)", o)
    run.last = o
    return int(m[1]), int(m[2]), int(m[3])
t0 = time.time()
exe = build(fscan, tag)
ff = run(exe, None)            # fid unset: fault-free
res = dict(design=d, k=int(k), chains=len(chains), Lmax=Lmax, patterns=NPAT, frac=frac, fault_free=dict(cycles=ff[0], checks=ff[1], errors=ff[2]), sampled=len(inj))
rows = []
for f, kf, raw, pin, m in inj:
    c, ch, e = run(exe, kf)
    rows.append(dict(net=f[1], sa=f[2], predicted=pred[f], observed=e > 0))
    if (e > 0) != pred[f]: print('MISMATCH', f, run.last[:400], [(out_bits[int(x)], 'chain' if any(c['obs']==out_bits[int(x)] for c in chains) else 'func') for x in re.findall(r'bit (\d+)', run.last)])
agree = sum(1 for r in rows if r['predicted'] == r['observed'])
res.update(rows=rows, agree=agree, n=len(rows), pred_det=sum(r['predicted'] for r in rows), obs_det=sum(r['observed'] for r in rows),
           pred_det_obs_miss=sum(1 for r in rows if r['predicted'] and not r['observed']), pred_undet_obs_det=sum(1 for r in rows if (not r['predicted']) and r['observed']),
           t=round(time.time() - t0, 1))
json.dump(res, open(f"log2/replay_{d}_k{k}_f{int(frac*100)}.json", "w"), indent=1)
print({x: res[x] for x in res if x != 'rows'})
