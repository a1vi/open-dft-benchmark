#!/usr/bin/env python3
"""PRISMA 2020 step 3: read the completed screening sheet, count each stage, and draw the flow diagram.
usage: python3 prisma_flow.py prisma_out"""
import csv, json, sys, collections
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
d = sys.argv[1]; log = json.load(open(f"{d}/search_log.json"))
rows = list(csv.DictReader(open(f"{d}/screening.csv", encoding="utf-8")))
c1, c2 = "stage1_decision(include/exclude)", "stage2_decision(include/exclude)"
s1 = [r for r in rows if r[c1].strip().lower() in ("include", "exclude")]
assert len(s1) == len(rows), f"{len(rows) - len(s1)} records have no stage-1 decision"
ex1 = [r for r in rows if r[c1].strip().lower() == "exclude"]; inc1 = [r for r in rows if r[c1].strip().lower() == "include"]
s2 = [r for r in inc1 if r[c2].strip().lower() in ("include", "exclude")]
assert len(s2) == len(inc1), f"{len(inc1) - len(s2)} stage-1 inclusions have no stage-2 decision"
ex2 = [r for r in s2 if r[c2].strip().lower() == "exclude"]; inc = [r for r in s2 if r[c2].strip().lower() == "include"]
rs = collections.Counter(r["stage2_reason"].strip() or "unspecified" for r in ex2)
n = dict(identified=log["records_identified"], duplicates=log["duplicates_removed"], screened=len(rows), excluded1=len(ex1), assessed=len(inc1), excluded2=len(ex2), included=len(inc),
         reasons2=dict(rs), by_db=collections.Counter(s["db"] for s in log["searches"] for _ in range(s["retrieved"])))
th = collections.Counter(r["theme"].strip() or "unassigned" for r in inc)
def sc(r):
    v = [r[k].strip() for k in ("q1_aim", "q2_method", "q3_open_tools", "q4_benchmarks", "q5_claims")]
    return sum(1 for x in v if x == "1") if all(x in ("0", "1") for x in v) else None
scores = [sc(r) for r in inc]
n["themes"] = dict(th); n["quality_scored"] = sum(1 for x in scores if x is not None)
n["quality_distribution"] = dict(collections.Counter(x for x in scores if x is not None)); n["quality_basis"] = dict(collections.Counter(r["quality_basis(abstract/full text)"].strip() or "unspecified" for r in inc))
json.dump(n, open(f"{d}/prisma_counts.json", "w"), indent=1)
fig, ax = plt.subplots(figsize=(8, 7)); ax.axis("off"); ax.set_xlim(0, 10); ax.set_ylim(0, 10)
def box(x, y, w, h, t): ax.add_patch(plt.Rectangle((x, y), w, h, fill=False, lw=1)); ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=8)
box(0.3, 8.6, 5.2, 1.1, f"Records identified from databases\n(n = {n['identified']})")
box(6.0, 8.6, 3.7, 1.1, f"Duplicates removed\n(n = {n['duplicates']})")
box(0.3, 6.9, 5.2, 1.1, f"Records screened (title and abstract)\n(n = {n['screened']})")
box(6.0, 6.9, 3.7, 1.1, f"Records excluded\n(n = {n['excluded1']})")
box(0.3, 5.2, 5.2, 1.1, f"Reports assessed for eligibility\n(n = {n['assessed']})")
box(6.0, 4.4, 3.7, 2.0, "Reports excluded (n = %d)\n" % n["excluded2"] + "\n".join(f"{k}: {v}" for k, v in list(rs.items())[:5]))
box(0.3, 3.4, 5.2, 1.1, f"Studies included in review\n(n = {n['included']})")
for y0, y1 in ((8.6, 8.0), (6.9, 6.3), (5.2, 4.5)): ax.annotate("", xy=(2.9, y1), xytext=(2.9, y0), arrowprops=dict(arrowstyle="->"))
for y in (9.15, 7.45): ax.annotate("", xy=(6.0, y), xytext=(5.5, y), arrowprops=dict(arrowstyle="->"))
ax.annotate("", xy=(6.0, 5.6), xytext=(5.5, 5.75), arrowprops=dict(arrowstyle="->"))
plt.savefig(f"{d}/prisma_flow.png", dpi=200, bbox_inches="tight"); print(json.dumps({k: v for k, v in n.items() if k != "by_db"}, indent=1))
