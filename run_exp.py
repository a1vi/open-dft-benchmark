import sys, json, time, os
sys.path.insert(0, '.')
from exp import *
mode, name = sys.argv[1], sys.argv[2]
os.makedirs("log2", exist_ok=True)
t0 = time.time()

def coll_fc(det, rep):
    cls = defaultdict(list)
    for f, r in rep.items(): cls[r].append(f)
    dc = sum(1 for r, fs in cls.items() if det[fs[0]])
    return dc / len(cls), len(cls)

if mode == "iscas":
    NP = int(sys.argv[3]) if len(sys.argv) > 3 else 2048
    budget = float(sys.argv[4]) if len(sys.argv) > 4 else 240
    net = BenchNet(f"iscas/{name}.bench")
    a, good, det, faults = random_atpg(net, NP)
    nF = len(faults); nd = sum(1 for d in det.values() if d)
    nt, nc, rep = collapse(net)
    fc_c, ncls = coll_fc(det, rep)
    chosen = greedy_compact(det)
    res = dict(name=name, gates=len(net.G), pi=len(net.PI), po=len(net.PO), faults=nF, collapsed=nc, collapse_ratio=nc / nF, NP=NP,
               rand_fc=nd / nF, rand_fc_collapsed=fc_c, curve=curve_of(det, faults, NP), pat_greedy=len(chosen), t_rand=round(time.time() - t0, 1))
    # Atalanta-distributed pattern file, fault-simulated with our simulator
    pf = f"atalanta/data/{name}.test"
    if os.path.exists(pf):
        txt = open(pf).read()
        m = re.search(r"Primary inputs\s*:(.*?)\n\s*\n\* Primary outputs", txt, re.S)
        pis = m.group(1).split()
        pats = re.findall(r"^\s*\d+:\s*([01xX]+)\s", txt, re.M)
        if pis == net.PI and pats:
            NPa = len(pats)
            asg = {n: 0 for n in net.PI}
            for i, pv in enumerate(pats):
                for n, ch in zip(pis, pv):
                    if ch == '1': asg[n] |= 1 << i
            ga = net.evaluate(asg, NPa)
            deta = {f: net.fsim(f, ga, NPa) for f in faults}
            nda = sum(1 for d in deta.values() if d)
            res.update(atalanta_patterns=NPa, atalanta_fc=nda / nF, atalanta_fc_collapsed=coll_fc(deta, rep)[0])
        else:
            res["atalanta_note"] = "pattern file input order differs or no patterns"
    # SAT top-up on a time budget
    undet = [f for f, d in det.items() if not d]
    pats, unt, ab, nsat = sat_topup(net, undet, budget, sa_detects(net))
    res.update(undetected_after_random=len(undet), sat_patterns=len(pats), sat_detected=nsat, untestable=len(unt), aborted=len(ab),
               final_fc=(nd + nsat) / nF, final_tc=(nd + nsat) / max(1, nF - len(unt)), t_total=round(time.time() - t0, 1))
    json.dump(res, open(f"log2/iscas_{name}.json", "w"), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'curve'}))

elif mode == "design":
    net = Net(f"net/{name}.v")
    NP = 8192
    a, good, det, faults = random_atpg(net, NP, seed=12345)
    nt, nc, rep = collapse(net)
    fc_c, ncls = coll_fc(det, rep)
    res = dict(name=name, faults=nt, collapsed=nc, ratio=nc / nt, rand_fc=sum(1 for d in det.values() if d) / nt, rand_fc_collapsed=fc_c)
    # collapsed-class consistency check: all members of a class must have identical detection masks
    cls = defaultdict(list)
    for f, r in rep.items(): cls[r].append(f)
    res["class_mismatch"] = sum(1 for fs in cls.values() if len({det[f] for f in fs}) > 1)
    json.dump(res, open(f"log2/coll_{name}.json", "w")); print(json.dumps(res))

elif mode == "tf":
    net = Net(f"net/{name}.v"); NP = 8192
    a1, v1, a2, v2 = loc_random(net, NP)
    faults = net.faults()
    det = {f: tf_detect_mask(net, f, v1, v2, NP) for f in faults}
    nd = sum(1 for d in det.values() if d)
    sa_det = {f: net.fsim(f, net.evaluate(a1, NP), NP) for f in faults}     # stuck-at under plain full scan, same patterns
    nsa = sum(1 for d in sa_det.values() if d)
    res = dict(name=name, faults=len(faults), tf_random_fc=nd / len(faults), sa_same_patterns_fc=nsa / len(faults), curve=curve_of(det, faults, NP))
    undet = [f for f, d in det.items() if not d]
    S_unt = []
    def det_fn(f, pat):
        v1_ = net.evaluate(pat, 1); a2_ = dict(pat)
        for q, d in zip(net.ppi, net.ppo): a2_[q] = v1_[d]
        v2_ = net.evaluate(a2_, 1)
        return tf_detect_mask(net, f, v1_, v2_, 1) != 0
    def init_fn(f):
        n = tf_init_net(net, f); sa = f[2] if f[0] == 'stem' else f[3]
        return (n, sa)
    pats, unt, ab, nsat = sat_topup(net, undet, 150, det_fn, frames=2, init_fn=init_fn)
    # validation: LOC-untestable faults must survive 32768 fresh random LOC patterns
    NP2 = 32768; b1, w1, b2, w2 = loc_random(net, NP2, seed=99)
    unt_ok = all(tf_detect_mask(net, f, w1, w2, NP2) == 0 for f in unt)
    res["unt_validated"] = bool(unt_ok)
    res.update(undetected_after_random=len(undet), sat_patterns=len(pats), sat_detected=nsat, untestable_loc=len(unt), aborted=len(ab),
               final_fc=(nd + nsat) / len(faults), final_tc=(nd + nsat) / max(1, len(faults) - len(unt)), t=round(time.time() - t0, 1))
    json.dump(res, open(f"log2/tf_{name}.json", "w"), indent=1); print(json.dumps({k: v for k, v in res.items() if k != 'curve'}))

elif mode == "lbist":
    from shiftsim import chains_of
    net = Net(f"net/{name}.v"); NP = 8192
    ch, insts = chains_of(f"net/{name}_scan4.v", net)
    q = {n: qq for n, qq, dd, _ in net.flops}
    chains = [[q[i] for i in c['flops']] for c in ch]
    asg = lfsr_patterns(net, NP, chains)
    good = net.evaluate(asg, NP)
    faults = net.faults()
    det = {f: net.fsim(f, good, NP) for f in faults}
    nd = sum(1 for d in det.values() if d)
    res = dict(name=name, faults=len(faults), lbist_fc=nd / len(faults), curve=curve_of(det, faults, NP))
    detl = [f for f, d in det.items() if d]
    rng = random.Random(3); samp = detl if len(detl) <= 400 else rng.sample(detl, 400)
    NPm = 1024
    asg_m = {n: v & ((1 << NPm) - 1) for n, v in asg.items()}
    gm = net.evaluate(asg_m, NPm)
    for w in (8, 16):
        # faults detected within the first NPm patterns only are meaningful for the MISR check
        sm = [f for f in samp if net.fsim(f, gm, NPm)]
        al, tot = misr_alias(net, gm, sm, NPm, w)
        res[f"alias{w}"] = [al, tot]
    json.dump(res, open(f"log2/lbist_{name}.json", "w"), indent=1); print(json.dumps({k: v for k, v in res.items() if k != 'curve'}))

if mode == "real":
    NP = int(sys.argv[3]) if len(sys.argv) > 3 else 1024
    budget = float(sys.argv[4]) if len(sys.argv) > 4 else 900
    net = Net(f"net/{name}.v")
    a, good, det, faults = random_atpg(net, NP)
    nF = len(faults); nd = sum(1 for d in det.values() if d); t_r = time.time() - t0
    nt, nc, rep = collapse(net); fc_c, ncls = coll_fc(det, rep)
    chosen = greedy_compact(det)
    res = dict(name=name, gates=len(net.G), flops=len(net.flops), pi=len(net.PI), po=len(net.PO), faults=nF, collapsed=nc, collapse_ratio=nc / nF, NP=NP,
               rand_fc=nd / nF, rand_fc_collapsed=fc_c, curve=curve_of(det, faults, NP), pat_greedy=len(chosen), t_rand=round(t_r, 1))
    undet = [f for f, d in det.items() if not d]
    pats, unt, ab, nsat = sat_topup(net, undet, budget, sa_detects(net))
    res.update(undetected_after_random=len(undet), sat_patterns=len(pats), sat_detected=nsat, untestable=len(unt), aborted=len(ab),
               final_fc=(nd + nsat) / nF, final_tc=(nd + nsat) / max(1, nF - len(unt)), t_total=round(time.time() - t0, 1))
    json.dump(res, open(f"log2/real_{name}.json", "w"), indent=1)
    # export the test set: compacted random patterns + SAT patterns (net -> bit), plus predicted detection of each fault
    srcs = net.PI + net.ppi
    tset = [{n: (a[n] >> i) & 1 for n in srcs} for i in chosen] + [{n: int(p.get(n, 0)) for n in srcs} for p in pats]
    json.dump(dict(srcs=srcs, patterns=tset, untestable=[list(f) for f in unt]), open(f"log2/real_{name}_patterns.json", "w"))
    print(json.dumps({k: v for k, v in res.items() if k != 'curve'}))
