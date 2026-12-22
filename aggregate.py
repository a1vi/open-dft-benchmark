import json, re, math
designs = ["alu8","mac4","fir8","crc32","mult8p","cmp32","matchfsm"]
ks=[1,2,4,8]
scan = json.load(open("log/scan_results.json"))
out = {}
def chain_check(d,k):
    s = open(f"net/{d}_scan{k}.v").read()
    flops = {}
    for m in re.finditer(r'sky130_fd_sc_hd__sdfxtp_1\s+(\S+)\s*\((.*?)\);', s, re.S):
        pins = {pm.group(1): pm.group(2).strip().lstrip('\\').strip() for pm in re.finditer(r'\.(\w+)\((.*?)\)\s*[,\n]', m.group(2)+"\n", re.S)}
        flops[m.group(1)] = pins
    assigns = {}
    for m in re.finditer(r'assign\s+(\\?\S+)\s*=\s*(\\?\S+)\s*;', s):
        assigns[m.group(1).lstrip('\\').strip()] = m.group(2).lstrip('\\').strip()
    outbits=set()
    for m in re.finditer(r'^\s*output (?:\[(\d+):(\d+)\] )?(\S+?);', s, re.M):
        hi,lo,nm=m.groups(); nm=nm.lstrip('\\')
        outbits |= {nm} if hi is None else {f"{nm}[{i}]" for i in range(int(lo),int(hi)+1)}
    declared=set(re.findall(r'output (scan_out_\d+);', s))
    shared=0
    scn = re.findall(r'input (scan_in_\d+);', s)
    sce = {p['SCE'] for p in flops.values()}
    seen=set(); lens=[]
    ok = len(sce)==1
    for si in sorted(scn):
        # follow chain
        cur=[n for n,p in flops.items() if p['SCD']==si]
        if len(cur)!=1: ok=False; continue
        n=cur[0]; L=0
        while True:
            if n in seen: ok=False; break
            seen.add(n); L+=1
            nxt=[m for m,p in flops.items() if p['SCD']==flops[n]['Q']]
            if not nxt: break
            n=nxt[0]
        so = 'scan_out_'+si.split('_')[-1]
        if so in declared:
            ok &= (flops[n]['Q']==so or assigns.get(so)==flops[n]['Q'])
        else:
            ok &= (flops[n]['Q'] in outbits); shared+=1
        lens.append(L)
    ok &= len(seen)==len(flops)
    return ok, lens, shared
for d in designs:
    a = json.load(open(f"log/{d}_atpg.json"))
    o = dict(atpg=a, scan={})
    for k in ks:
        r = scan[d][str(k)]
        ok,lens,shared = chain_check(d,k)
        r['chain_ok']=ok; r['chain_lens_check']=lens; r['shared_scan_out']=shared
        N = a['total_patterns_compacted']
        L = max(r['chain_lens'])
        r['cycles_compacted'] = N*(L+1)+L
        r['cycles_random8192'] = a['n_rand_patterns']*(L+1)+L
        r['area_overhead_pct'] = 100*(r['area_stitch']-r['area_pre'])/r['area_pre']
        o['scan'][k]=r
    out[d]=o
json.dump(out,open("log/all_results.json","w"),indent=1)
for d in designs:
    a=out[d]['atpg']; r=out[d]['scan'][1]
    print(f"{d:9s} flops={a['n_flops']:3d} gates={a['n_gates']:4d} F={a['n_faults']:5d} randFC={100*a['rand_fc']:.2f} finalFC={100*a['final_fc']:.2f} TC={100*a['final_tc']:.2f} unt={a['untestable']} patRand={a['pat_greedy']} patSAT={a['sat_patterns']} area+={r['area_overhead_pct']:.1f}% chain_ok={[out[d]['scan'][k]['chain_ok'] for k in ks]}")
