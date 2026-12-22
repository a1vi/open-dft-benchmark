import re, sys, collections
lib = open("pdk/sky130_fd_sc_hd__tt_025C_1v80.lib").read()
area = {}
for chunk in re.split(r'\n\s*cell \(', lib)[1:]:
    nm = re.match(r'"?(sky130_fd_sc_hd__\w+)', chunk)
    m = re.search(r'\n\s*area\s*:\s*([\d.]+)', chunk)
    if nm and m: area[nm.group(1)] = float(m.group(1))
def stat(p):
    s = open(p).read(); c = collections.Counter(re.findall(r'^\s*(sky130_fd_sc_hd__\w+)\s+\S+\s*\(', s, re.M))
    return c, sum(area.get(k, 0) * v for k, v in c.items())
if __name__ == "__main__":
    for p in sys.argv[1:]:
        c, a = stat(p); print(p, "cells", sum(c.values()), "area %.2f" % a)
        for k, v in c.most_common(): 
            if 'df' in k or 'mux' in k or 'conb' in k: print("  ", k, v)
