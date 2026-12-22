import json, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
A=json.load(open("log/all_results.json"))
D=["alu8","mac4","fir8","crc32","mult8p","cmp32","matchfsm"]
plt.rcParams.update({"font.size":9,"font.family":"DejaVu Sans","axes.spines.top":False,"axes.spines.right":False})
cols=["#1f77b4","#ff7f0e","#2ca02c","#9467bd","#8c564b","#d62728","#17becf"]
# Fig1 flow
fig,ax=plt.subplots(figsize=(7.2,2.6)); ax.axis("off"); ax.set_xlim(0,100); ax.set_ylim(0,40)
boxes=[(1,"Verilog RTL\n(7 designs)"),(17,"Yosys 0.71\nsynth + ABC\n(SKY130HD)"),(34,"OpenROAD dft\nscan_replace\n+ stitching"),(51,"Scan netlist\nchain check\n(structural)"),]
for x,t in boxes:
    ax.add_patch(FancyBboxPatch((x,22),14,14,boxstyle="round,pad=0.3",fc="#eef3fa",ec="#1f4e79"))
    ax.text(x+7,29,t,ha="center",va="center",fontsize=7.5)
for x in (15.6,32.6,49.6):
    ax.add_patch(FancyArrowPatch((x,29),(x+1.6,29),arrowstyle="-|>",mutation_scale=9,color="#555"))
ax.add_patch(FancyBboxPatch((17,2),48,14,boxstyle="round,pad=0.3",fc="#fdf3e7",ec="#a65e00"))
ax.text(41,9,"Full-scan stuck-at study (Python)\nrandom-pattern ATPG + bit-parallel fault simulation\n-> static compaction -> SAT top-up (CaDiCaL)\n-> untestable-fault proof",ha="center",va="center",fontsize=7.5)
ax.add_patch(FancyArrowPatch((24,22),(24,16.6),arrowstyle="-|>",mutation_scale=9,color="#555"))
ax.add_patch(FancyBboxPatch((72,8),26,26,boxstyle="round,pad=0.3",fc="#eaf6ea",ec="#2e7d32"))
ax.text(85,21,"Metrics\nfault / test coverage\npattern count\nscan area overhead\ntest cycles vs chains",ha="center",va="center",fontsize=7.5)
ax.add_patch(FancyArrowPatch((65.6,9),(71.6,16),arrowstyle="-|>",mutation_scale=9,color="#555"))
ax.add_patch(FancyArrowPatch((65.6,29),(71.6,26),arrowstyle="-|>",mutation_scale=9,color="#555"))
fig.savefig("fig/f1_flow.png",dpi=220,bbox_inches="tight"); plt.close(fig)
# Fig2 curves
fig,ax=plt.subplots(figsize=(6.2,3.4))
for c,d in zip(cols,D):
    cv=A[d]["atpg"]["curve"]
    ax.plot([x for x,_ in cv],[100*y for _,y in cv],marker="o",ms=3,lw=1.3,color=c,label=d)
ax.set_xscale("log",base=2); ax.set_xlabel("Random patterns applied (log scale)"); ax.set_ylabel("Stuck-at fault coverage (%)")
ax.set_ylim(0,102); ax.grid(alpha=.25); ax.legend(ncol=2,fontsize=7.5,frameon=False,loc="lower right")
fig.savefig("fig/f2_curves.png",dpi=220,bbox_inches="tight"); plt.close(fig)
# Fig3 random vs final
import numpy as np
fig,ax=plt.subplots(figsize=(6.2,3.2)); x=np.arange(len(D)); w=.38
r=[100*A[d]["atpg"]["rand_fc"] for d in D]; f=[100*A[d]["atpg"]["final_fc"] for d in D]
ax.bar(x-w/2,r,w,label="Random-only (8192 patterns)",color="#9bb7d4"); ax.bar(x+w/2,f,w,label="Random + SAT top-up",color="#1f4e79")
for i,(a,b) in enumerate(zip(r,f)):
    if abs(a-b)<0.05: ax.text(i,a+1.2,f"{a:.1f}",ha="center",fontsize=6.5)
    else:
        ax.text(i-w/2,a+1.2,f"{a:.1f}",ha="center",fontsize=6.5); ax.text(i+w/2,b+1.2,f"{b:.1f}",ha="center",fontsize=6.5)
ax.set_xticks(x); ax.set_xticklabels(D,rotation=20); ax.set_ylabel("Fault coverage (%)"); ax.set_ylim(0,108); ax.legend(frameon=False,fontsize=7.5,loc="upper center",bbox_to_anchor=(0.5,1.14),ncol=2)
fig.savefig("fig/f3_rand_vs_sat.png",dpi=220,bbox_inches="tight"); plt.close(fig)
# Fig4 area overhead
fig,ax=plt.subplots(figsize=(6.2,3.0))
ov=[A[d]["scan"]["1"]["area_overhead_pct"] for d in D]
ax.bar(D,ov,color="#c0504d")
for i,v in enumerate(ov): ax.text(i,v+.3,f"{v:.1f}",ha="center",fontsize=7)
ax.set_ylabel("Cell-area overhead of scan (%)"); ax.set_xticklabels(D,rotation=20); ax.set_ylim(0,max(ov)+3)
fig.savefig("fig/f4_area.png",dpi=220,bbox_inches="tight"); plt.close(fig)
# Fig5 test cycles vs chains
fig,ax=plt.subplots(figsize=(6.2,3.2))
for c,d in zip(cols,D):
    ks=["1","2","4","8"]; base=A[d]["scan"]["1"]["cycles_compacted"]
    ax.plot([1,2,4,8],[A[d]["scan"][k]["cycles_compacted"]/base for k in ks],marker="o",ms=3.5,lw=1.3,color=c,label=d)
ax.set_xscale("log",base=2); ax.set_yscale("log"); ax.set_xticks([1,2,4,8]); ax.set_xticklabels(["1","2","4","8"])
ax.set_xlabel("Target number of scan chains"); ax.set_ylabel("Test cycles (relative to 1 chain)"); ax.grid(alpha=.25,which="both"); ax.legend(ncol=2,fontsize=7.5,frameon=False)
fig.savefig("fig/f5_cycles.png",dpi=220,bbox_inches="tight"); plt.close(fig)
print("ok")
