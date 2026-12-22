"""Scan shift/capture verification of OpenROAD-stitched netlists with Verilator.
usage: python3 -I shiftsim.py <design> <k> [npat] [mutate]
Stimulus = random full-scan patterns; expected values from the functional (pre-scan) netlist model."""
import sys, re, random, subprocess, os, json
sys.path.insert(0, '.')
from core import *

VER = "/usr/local/bin/verilator-cli"

def cells_v(scan_path, outpath):
    s = open(scan_path).read()
    insts = {}
    for m in re.finditer(r'^\s*(sky130_fd_sc_hd__\w+)\s+(\S+)\s*\((.*?)\);', s, re.M | re.S):
        c, _, body = m.groups()
        insts.setdefault(c, set()).update(re.findall(r'\.(\w+)\(', body))
    lib = load_lib_funcs(sorted(insts))
    out = []
    for c, pins in sorted(insts.items()):
        pins = sorted(pins)
        ports = ", ".join(pins)
        decl = "".join(f"  {'output reg' if (c.split('__')[1].startswith(('dfxtp','sdfxtp','edfxtp','sedfxtp')) and p=='Q') else ('output' if lib[c][p][0]=='output' else 'input')} {p};\n" for p in pins)
        body = ""
        base = c.split('__')[1]
        if base.startswith('sedfxtp'): body = "  always @(posedge CLK) Q <= SCE ? SCD : (DE ? D : Q);\n"
        elif base.startswith('edfxtp'): body = "  always @(posedge CLK) Q <= DE ? D : Q;\n"
        elif base.startswith('sdfxtp'): body = "  always @(posedge CLK) Q <= SCE ? SCD : D;\n"
        elif base.startswith('dfxtp'): body = "  always @(posedge CLK) Q <= D;\n"
        elif base.startswith('conb'): body = "  assign HI = 1'b1; assign LO = 1'b0;\n"
        else:
            for p in pins:
                d, f = lib[c][p]
                if d == 'output': body += f"  assign {p} = {f.replace('!', '~')};\n"
        out.append(f"module {c}({ports});\n{decl}{body}endmodule\n")
    open(outpath, "w").write("\n".join(out))

def ports(path):
    s = open(path).read()
    res = []
    for m in re.finditer(r'^\s*(input|output) (?:\[(\d+):(\d+)\] )?(\S+?);', s, re.M):
        kind, hi, lo, name = m.groups()
        sc = hi is None or (hi == lo == '0')
        w = 1 if sc else int(hi) - int(lo) + 1
        res.append((kind, name.lstrip('\\'), w, None if sc else int(lo)))
    return res

def chains_of(scan_path, net):
    s = open(scan_path).read()
    insts = {}
    for m in re.finditer(r'^\s*(sky130_fd_sc_hd__s(?:e)?dfxtp\w*)\s+(\S+)\s*\((.*?)\);', s, re.M | re.S):
        pins = {}
        for pm in re.finditer(r'\.(\w+)\((.*?)\)\s*[,\n]', m.group(3) + "\n", re.S):
            pins[pm.group(1)] = pm.group(2).strip().lstrip('\\').strip()
        insts[m.group(2)] = pins
    by_scd = {p['SCD']: n for n, p in insts.items()}
    ins = {p[1] for p in ports(scan_path) if p[0] == 'input'}
    heads = [n for n, p in insts.items() if p['SCD'] in ins or re.fullmatch(r'scan_in_\d+', p['SCD'])]
    qnext = by_scd
    chains = []
    for h in heads:
        ch = [h]
        while insts[ch[-1]]['Q'] in qnext: ch.append(qnext[insts[ch[-1]]['Q']])
        chains.append(dict(flops=ch, si=insts[h]['SCD'], endq=insts[ch[-1]]['Q']))
    assert sum(len(c['flops']) for c in chains) == len(insts), "flops not on chains"
    return chains, insts

def main():
    d, k = sys.argv[1], sys.argv[2]
    NPAT = int(sys.argv[3]) if len(sys.argv) > 3 else 64
    mutate = len(sys.argv) > 4
    scan = f"net/{d}_scan{k}.v"
    M = Net(f"net/{d}.v")
    chains, insts = chains_of(scan, M)
    fl = {n: (q, dd) for n, q, dd, _ in M.flops}
    P = ports(scan)
    # which output port shows each chain end
    src = open(scan).read()
    alias = parse_aliases(src)
    # map each output port bit -> internal net
    obs_port = {}
    for kind, name, w, lo in P:
        if kind != 'output': continue
        for i in range(w):
            pn = name if lo is None else f"{name}[{lo+i}]"
            obs_port[pn] = alias.get(pn, pn)
    net2port = {}
    for pn, nn in obs_port.items(): net2port.setdefault(nn, []).append(pn)
    for c in chains:
        assert c['endq'] in net2port, ("chain end not visible at a port", c['endq'])
        c['obs'] = sorted(net2port[c['endq']], key=lambda x: (not x.startswith('scan_out'), x))[0]
    Lmax = max(len(c['flops']) for c in chains)
    in_ports = [p for p in P if p[0] == 'input' and p[1] != 'clk']
    out_ports = [p for p in P if p[0] == 'output']
    in_bits = []   # names of every input bit in vector order
    for _, name, w, lo in in_ports:
        for i in range(w): in_bits.append(name if lo is None else f"{name}[{lo+i}]")
    out_bits = []
    for _, name, w, lo in out_ports:
        for i in range(w): out_bits.append(name if lo is None else f"{name}[{lo+i}]")
    ioff = {b: i for i, b in enumerate(in_bits)}
    ooff = {b: i for i, b in enumerate(out_bits)}
    se = 'scan_enable_0'
    rng = random.Random(777)
    stim, expc = [], []
    def cyc(inv, exp):
        stim.append("".join(str(inv[b]) for b in in_bits)[::-1] if False else "".join(str(inv[b]) for b in reversed(in_bits)))
        expc.append("".join(exp.get(b, 'x') for b in reversed(out_bits)))
    state_prev = None; pi_cur = {n: 0 for n in M.PI}
    def pi_bits(pi): return {n: pi[n] for n in pi}
    pis_orig = [n for n in M.PI]
    prev_resp = None
    npat_total = NPAT
    for p in range(npat_total + 1):
        # load values for pattern p (or zeros for final unload)
        load = {n: (rng.getrandbits(1) if p < npat_total else 0) for n in fl}
        pi = {n: rng.getrandbits(1) for n in pis_orig}
        lstim = load
        if mutate and p == 3:   # negative control: corrupt one load bit
            lstim = {n: v ^ 1 for n, v in load.items()}
        # shift phase with overlapped unload of previous response
        for t in range(Lmax):
            inv = {b: 0 for b in in_bits}; inv[se] = 1
            for n in pis_orig: inv[n] = pi_cur[n]
            exp = {}
            for c in chains:
                L = len(c['flops'])
                j_feed = Lmax - 1 - t          # flop index that receives this bit
                inv[c['si']] = lstim[c['flops'][j_feed]] if j_feed < L else 0
                if prev_resp is not None and t < L:
                    exp[c['obs']] = str(prev_resp[c['flops'][L - 1 - t]])
            cyc(inv, exp)
        if p == npat_total: break
        # capture
        assign = {}
        for n, (q, dd) in fl.items(): assign[q] = load[n]
        for n in pis_orig: assign[n] = pi[n]
        v = M.evaluate(assign)
        inv = {b: 0 for b in in_bits}; inv[se] = 0
        for n in pis_orig: inv[n] = pi[n]
        exp = {}
        for pn, nn in zip(M.pos_names, M.PO):
            if pn in ooff: exp[pn] = str(v[nn] if nn in v else 0)
        cyc(inv, exp)
        prev_resp = {n: v[fl[n][1]] for n in fl}
        pi_cur = pi
    # chain ends that also feed functional outputs: functional PO check only on capture lines (exp set above)
    tag = f"{d}_s{k}" + ("_neg" if mutate else "")
    os.makedirs("vsim", exist_ok=True)
    open(f"vsim/{tag}.stim", "w").write("\n".join(stim) + "\n")
    open(f"vsim/{tag}.exp", "w").write("\n".join(e.replace('x','0') for e in expc) + "\n")
    open(f"vsim/{tag}.msk", "w").write("\n".join("".join('0' if ch=='x' else '1' for ch in e) for e in expc) + "\n")
    cells_v(scan, f"vsim/{tag}_cells.v")
    conn = [".clk(clk)"]
    for _, name, w, lo in in_ports:
        hi_i = ioff[name if lo is None else f"{name}[{lo}]"]
        conn.append(f".{name}(iv[{hi_i + w - 1}:{hi_i}])" if lo is not None else f".{name}(iv[{hi_i}])")
    for _, name, w, lo in out_ports:
        o = ooff[name if lo is None else f"{name}[{lo}]"]
        conn.append(f".{name}(ov[{o + w - 1}:{o}])" if lo is not None else f".{name}(ov[{o}])")
    NI, NO = len(in_bits), len(out_bits)
    top = d
    tb = f"""module tb;
  reg clk = 0; reg [{NI-1}:0] iv = 0; wire [{NO-1}:0] ov;
  {top} dut({', '.join(conn)});
  reg [{NI-1}:0] sm [0:{len(stim)-1}];
  reg [{NO-1}:0] em [0:{len(stim)-1}];
  reg [{NO-1}:0] mm [0:{len(stim)-1}];
  reg [{NO-1}:0] ev, mv; integer i, j, errs, checks, n;
  initial begin
    n = {len(stim)}; errs = 0; checks = 0;
    $readmemb("vsim/{tag}.stim", sm);
    $readmemb("vsim/{tag}.exp", em);
    $readmemb("vsim/{tag}.msk", mm);
    for (i = 0; i < n; i = i + 1) begin
      iv = sm[i]; #2;
      for (j = 0; j < {NO}; j = j + 1) begin
        ev = em[i]; mv = mm[i];
        if (mv[j]) begin checks = checks + 1; if (ov[j] !== ev[j]) begin errs = errs + 1; if (errs < 6) $display("ERR line %0d bit %0d got %b exp %b", i, j, ov[j], ev[j]); end end
      end
      clk = 1; #2; clk = 0; #1;
    end
    $display("RESULT cycles=%0d checks=%0d errors=%0d", n, checks, errs);
    $finish;
  end
endmodule
"""
    open(f"vsim/{tag}_tb.sv", "w").write(tb)
    r = subprocess.run([VER, "--binary", "--timing", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--top-module", "tb", "-Mdir", f"vsim/obj_{tag}",
                        f"vsim/{tag}_tb.sv", scan, f"vsim/{tag}_cells.v", "-o", "sim"], capture_output=True, text=True)
    if r.returncode: print(r.stdout[-1500:], r.stderr[-1500:]); sys.exit(1)
    o = subprocess.run([f"vsim/obj_{tag}/sim"], capture_output=True, text=True).stdout
    m = re.search(r"RESULT cycles=(\d+) checks=(\d+) errors=(\d+)", o)
    res = dict(design=d, k=int(k), chains=len(chains), Lmax=Lmax, patterns=NPAT, neg=mutate, cycles=int(m[1]), checks=int(m[2]), errors=int(m[3]))
    json.dump(res, open(f"vsim/{tag}.json", "w"))
    print(json.dumps(res))
if __name__ == "__main__": main()
