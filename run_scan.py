import subprocess, json, re, sys
from concurrent.futures import ThreadPoolExecutor
designs = ["alu8","mac4","fir8","crc32","mult8p","cmp32","matchfsm"]
ks = [1,2,4,8]
def job(a):
    d,k = a
    try:
        p = subprocess.run(["python3","-I","scan_or.py",d,str(k)],capture_output=True,text=True,timeout=900)
    except subprocess.TimeoutExpired:
        return d,k,{"err":"timeout"}
    out = p.stdout + p.stderr
    r = {}
    m = re.search(r"MARK pre area=([\d.]+) cells=(\d+) flops=(\d+)",out)
    if m: r.update(area_pre=float(m[1]),cells_pre=int(m[2]),flops=int(m[3]))
    m = re.search(r"MARK post_replace area=([\d.]+) cells=(\d+) scan_flops=(\d+)",out)
    if m: r.update(area_replace=float(m[1]),scan_flops=int(m[3]))
    m = re.search(r"MARK post_stitch area=([\d.]+) cells=(\d+)",out)
    if m: r.update(area_stitch=float(m[1]),cells_post=int(m[2]))
    r["stitch_ok"] = "MARK stitch=execute_dft_plan ok" in out
    m = re.search(r"Number of chains: (\d+)",out); r["chains"]=int(m[1]) if m else None
    r["chain_lens"] = [int(x) for x in re.findall(r"has (\d+) cells",out)]
    m = re.search(r"MARK scan_ports (.*)",out); r["ports"]=m[1].strip() if m else ""
    r["warn_clock"] = out.count("DFT-0005")
    if not m: r["tail"]=out[-400:]
    return d,k,r
jobs=[(d,k) for d in designs for k in ks]
res={}
with ThreadPoolExecutor(4) as ex:
    for d,k,r in ex.map(job,jobs):
        res.setdefault(d,{})[k]=r
        print(d,k,{x:r.get(x) for x in ("chains","chain_lens","area_pre","area_stitch","stitch_ok","warn_clock")},flush=True)
json.dump(res,open("log/scan_results.json","w"),indent=1)
