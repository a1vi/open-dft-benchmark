import json, math, os
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
D=["alu8","mac4","fir8","crc32","mult8p","cmp32","matchfsm"]
ISN=["s9234tc","s13207tc","s15850tc","s35932tc","s38417tc","s38584tc"]
A=json.load(open("log/all_results.json"))
TF={d:json.load(open(f"log2/tf_{d}.json")) for d in D}
LB={d:json.load(open(f"log2/lbist_{d}.json")) for d in D}
IS={n:json.load(open(f"log2/iscas_{n}.json")) for n in ISN}
def wilson(k,n,z=1.96):
    p=k/n; den=1+z*z/n; c=(p+z*z/(2*n))/den; h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return 100*(c-h),100*(c+h)
out={}
# 1 Wilson CI on random-pattern stuck-at coverage
out["ci"]={}
for d in D:
    a=A[d]["atpg"]; lo,hi=wilson(a["rand_detected"],a["n_faults"])
    out["ci"][d]=dict(fc=100*a["rand_fc"],lo=lo,hi=hi,n=a["n_faults"])
# 2 patterns to reach coverage thresholds (first curve point >= thr)
def first(curve,thr):
    for n,f in curve:
        if f>=thr: return n
    return None
out["p2c"]={}
for d in D:
    out["p2c"][d]={"sa":[first(A[d]["atpg"]["curve"],t) for t in (.9,.95,.99)],
                   "loc":[first(TF[d]["curve"],t) for t in (.5,.7,.8)],
                   "lbist":[first(LB[d]["curve"],t) for t in (.9,.95,.99)]}
# 3 Williams-Brown defect level (DPPM) for yields and coverage
def dl(Y,T): return 1e6*(1-Y**(1-T))
out["dl"]={}
cases={"random 8192 (alu8)":A["alu8"]["atpg"]["rand_fc"],"random 8192 (cmp32)":A["cmp32"]["atpg"]["rand_fc"],
       "random 8192 (matchfsm)":A["matchfsm"]["atpg"]["rand_fc"],"ISCAS s9234 random 4096":IS["s9234tc"]["rand_fc"],
       "ISCAS s9234 Atalanta file":IS["s9234tc"]["atalanta_fc"],"SAT-complete (TC=100%)":1.0}
for k,T in cases.items():
    out["dl"][k]=dict(T=100*T,**{f"Y{int(Y*100)}":dl(Y,T) for Y in (.5,.8,.9,.95)})
# 4 Regression area overhead vs flop share (single chain): overhead = a*flops/area*1e3
x=[];y=[]
for d in D:
    s=A[d]["scan"]["1"]; x.append(s["flops"]/s["area_pre"]*1000); y.append(s["area_overhead_pct"])
x=np.array(x);y=np.array(y); b,a0=np.polyfit(x,y,1); r2=1-((y-(b*x+a0))**2).sum()/((y-y.mean())**2).sum()
from scipy import stats
rho=stats.spearmanr(x,y)
out["reg"]=dict(slope=b,intercept=a0,r2=r2,spearman=rho.correlation,p=rho.pvalue,x=x.tolist(),y=y.tolist())
# per-flop area delta implied by SKY130 (um^2)
out["reg"]["delta_per_flop_um2"]=b/100*1000  # slope %/ (flops/1000um2) => um2 per flop
# 5 SAT runtime scaling on ISCAS
g=np.array([IS[n]["gates"] for n in ISN]);t=np.array([IS[n]["t_total"] for n in ISN]);f=np.array([IS[n]["faults"] for n in ISN])
sl,ic,rv,pv,se=stats.linregress(np.log10(g),np.log10(t))
out["scal"]=dict(exp_gates=sl,r2=rv**2,p=pv,gates=g.tolist(),t=t.tolist())
# 6 test-time model: cycles(P,L) per chain count at several ATE clocks
out["tt"]={}
for d in D:
    out["tt"][d]={c:A[d]["scan"][c]["cycles_compacted"] for c in ("1","2","4","8")}
json.dump(out,open("log2/analysis.json","w"),indent=1)
# figure
fig,ax=plt.subplots(1,3,figsize=(11,3.3))
for k,T in cases.items():
    Ys=np.linspace(.5,.99,50); ax[0].plot(Ys*100,[dl(Y,T) for Y in Ys],label=k.replace("random","rnd"))
ax[0].set_yscale("log"); ax[0].set_xlabel("process yield Y (%)"); ax[0].set_ylabel("defect level (DPPM)"); ax[0].legend(fontsize=5.5); ax[0].set_title("(a) Williams-Brown",fontsize=8)
ax[1].scatter(x,y); xs=np.linspace(x.min(),x.max(),10); ax[1].plot(xs,b*xs+a0,"k--",lw=1)
for d,xx,yy in zip(D,x,y): ax[1].annotate(d,(xx,yy),fontsize=6)
ax[1].set_xlabel("flops per 1000 um$^2$"); ax[1].set_ylabel("scan area overhead (%)"); ax[1].set_title(f"(b) overhead fit, R$^2$={r2:.2f}",fontsize=8)
ax[2].loglog(g,t,"o")
for n,xx,yy in zip(ISN,g,t): ax[2].annotate(n[:-2],(xx,yy),fontsize=6)
gs=np.linspace(g.min(),g.max(),10); ax[2].loglog(gs,10**ic*gs**sl,"k--",lw=1)
ax[2].set_xlabel("gates"); ax[2].set_ylabel("ATPG time (s)"); ax[2].set_title(f"(c) SAT-flow time ~ gates$^{{{sl:.2f}}}$",fontsize=8)
for a_ in ax: a_.tick_params(labelsize=7); a_.xaxis.label.set_size(7.5); a_.yaxis.label.set_size(7.5)
plt.tight_layout(); plt.savefig("fig/f8_analysis.png",dpi=200)
print(json.dumps({k:out[k] for k in ("reg","scal")},indent=1)[:900]); print(out["dl"]); print(out["p2c"]["cmp32"],out["ci"]["cmp32"])
