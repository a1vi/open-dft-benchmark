import json, glob, os, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt, numpy as np
plt.rcParams.update({"font.size":9,"font.family":"DejaVu Sans","axes.spines.top":False,"axes.spines.right":False})
D=["alu8","mac4","fir8","crc32","mult8p","cmp32","matchfsm"]
cols=["#1f77b4","#ff7f0e","#2ca02c","#9467bd","#8c564b","#d62728","#17becf"]
# Fig 6 ISCAS curves
I=[json.load(open(f)) for f in sorted(glob.glob("log2/iscas_*.json"))]
if I:
    fig,ax=plt.subplots(figsize=(6.2,3.4))
    for c,r in zip(cols,I):
        cv=r["curve"]; ax.plot([x for x,_ in cv],[100*y for _,y in cv],marker="o",ms=3,lw=1.3,color=c,label=r["name"])
        ax.plot([r["NP"]],[100*r["final_fc"]],marker="*",ms=9,color=c,ls="none")
    ax.set_xscale("log",base=2); ax.set_xlabel("Random patterns applied (log scale); star = after SAT top-up (time-limited)")
    ax.set_ylabel("Stuck-at fault coverage (%)"); ax.set_ylim(0,102); ax.grid(alpha=.25); ax.legend(ncol=2,fontsize=7.5,frameon=False,loc="lower right")
    fig.savefig("fig/f6_iscas.png",dpi=220,bbox_inches="tight"); plt.close(fig)
# Fig 7 LBIST curves + TF bars
L={d:json.load(open(f"log2/lbist_{d}.json")) for d in D}
T={d:json.load(open(f"log2/tf_{d}.json")) for d in D}
fig,axs=plt.subplots(1,2,figsize=(7.4,3.2))
ax=axs[0]
for c,d in zip(cols,D):
    cv=L[d]["curve"]; ax.plot([x for x,_ in cv],[100*y for _,y in cv],marker="o",ms=2.5,lw=1.2,color=c,label=d)
ax.set_xscale("log",base=2); ax.set_xlabel("LBIST patterns"); ax.set_ylabel("Stuck-at coverage (%)"); ax.set_ylim(0,102); ax.grid(alpha=.25)
ax.legend(ncol=2,fontsize=6.5,frameon=False,loc="lower right"); ax.set_title("(a) LFSR-driven scan patterns",fontsize=8.5)
ax=axs[1]; x=np.arange(len(D)); w=.27
sa=[100*T[d]["sa_same_patterns_fc"] for d in D]; tr=[100*T[d]["tf_random_fc"] for d in D]; tt=[100*T[d]["final_tc"] for d in D]
ax.bar(x-w,sa,w,label="Stuck-at FC",color="#9bb7d4"); ax.bar(x,tr,w,label="LOC transition FC (random)",color="#1f4e79")
tf=[100*T[d]["final_fc"] for d in D]; ax.bar(x+w,tf,w,label="LOC FC after SAT",color="#e08a2e")
ax.set_xticks(x); ax.set_xticklabels(D,rotation=40,ha="right",fontsize=7); ax.set_ylabel("Coverage (%)"); ax.set_ylim(0,128); ax.grid(axis="y",alpha=.25)
ax.legend(fontsize=6.3,frameon=False,loc="upper center",ncol=1); ax.set_title("(b) Stuck-at vs launch-on-capture",fontsize=8.5)
fig.tight_layout(); fig.savefig("fig/f7_lbist_tf.png",dpi=220,bbox_inches="tight"); plt.close(fig)
print("figs ok", len(I))
