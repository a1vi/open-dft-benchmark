import subprocess, re, json, time, os, sys
res = {}
def q(name, bench):
    t = time.time()
    p = subprocess.run(["quaigh", "atpg", bench, "-o", f"{name}.pat"], capture_output=True, text=True)
    out = re.sub(r"\r|[^\n]*progress[^\n]*", "", p.stderr + p.stdout)
    txt = p.stderr + p.stdout
    m1 = re.search(r"(\d+) inputs, (\d+) outputs, (\d+) gates, (\d+) possible faults, (\d+) unique faults", txt)
    m2 = re.findall(r"Kept (\d+) patterns, detecting (\d+)/(\d+) faults \(([\d.]+)% coverage\)", txt)
    unobs = re.findall(r"unobservable=(\d+)", txt)
    if not (m1 and m2): res[name] = dict(error=txt[-300:]); return
    res[name] = dict(inputs=int(m1[1]), outputs=int(m1[2]), gates=int(m1[3]), possible=int(m1[4]), unique=int(m1[5]), patterns=int(m2[-1][0]), detected=int(m2[-1][1]), total=int(m2[-1][2]),
                     cov=float(m2[-1][3]), unobservable=int(unobs[-1]) if unobs else 0, secs=round(time.time() - t, 2))
D = ["alu8", "mac4", "fir8", "crc32", "mult8p", "cmp32", "matchfsm"]
for d in D:
    subprocess.run(["fault", "cut", "--clock", "clk", "--reset", "rst", "--dff", "sky130_fd_sc_hd__dfxtp_1", f"{d}.v"], capture_output=True)
    subprocess.run(["nl2bench", "-o", f"{d}.bench", "-l", "../pdk/sky130_fd_sc_hd__tt_025C_1v80.lib", f"{d}.v.cut.v"], capture_output=True)
    q(d, f"{d}.bench")
for n in ["s9234tc", "s13207tc", "s15850tc", "s35932tc", "s38417tc", "s38584tc"]:
    q(n, f"../iscas/{n}.bench")
json.dump(res, open("../log2/quaigh.json", "w"), indent=1)
for k, v in res.items(): print(k, v)
