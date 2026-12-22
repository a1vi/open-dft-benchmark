import subprocess, json
from concurrent.futures import ThreadPoolExecutor
D=["alu8","mac4","fir8","crc32","mult8p","cmp32","matchfsm"]
jobs=[(d,k,[]) for d in D for k in (1,2,4,8)]+[(d,4,["neg"]) for d in ("alu8","cmp32","matchfsm")]
def j(a):
    d,k,x=a
    p=subprocess.run(["python3","-I","shiftsim.py",d,str(k),"64"]+x,capture_output=True,text=True)
    return p.stdout.strip().splitlines()[-1] if p.stdout.strip() else p.stderr[-300:]
out=[]
with ThreadPoolExecutor(4) as ex:
    for r in ex.map(j,jobs): print(r,flush=True); out.append(r)
json.dump([json.loads(r) for r in out if r.startswith("{")],open("log/shift_results.json","w"),indent=1)
