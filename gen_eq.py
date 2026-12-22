import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
EQ = {
1: r"$\mathrm{FC}=\frac{D}{F},\quad \mathrm{TC}=\frac{D}{F-U},\quad \mathrm{AE}=\frac{D+U}{F}$",
2: r"$\rho=\frac{F_c}{F}$",
3: r"$\mathrm{FC}(N)=1-\frac{1}{F}\sum_{f=1}^{F}\left(1-p_f\right)^{N}$",
4: r"$N_{\epsilon}\geq\frac{\ln\epsilon}{\ln\left(1-p\right)}\approx\frac{\ln(1/\epsilon)}{p}$",
5: r"$T(k)=\left(P+1\right)L(k)+P\,c,\qquad L(k)=\left\lceil N_{ff}/k\right\rceil$",
6: r"$S(k)=\frac{T(1)}{T(k)},\qquad S_{\max}=\lim_{k\to N_{ff}}S(k)=\frac{(P+1)N_{ff}+Pc}{P+1+Pc}$",
7: r"$k_{\min}=\left\lceil\frac{N_{ff}}{L_{\max}}\right\rceil,\qquad L_{\max}=\left\lfloor\frac{B f-Pc}{P+1}\right\rfloor$",
8: r"$V=P\left(2N_{ff}+n_{pi}+n_{po}\right)$",
9: r"$A_{scan}=A_{0}+\delta N_{ff},\qquad \eta=\frac{\delta N_{ff}}{A_{0}}\times100\%$",
10: r"$t=c\,G^{\beta}\quad\Longleftrightarrow\quad \ln t=\ln c+\beta\ln G$",
11: r"$\mathrm{DL}=1-Y^{\,1-T}$",
12: r"$T_{req}=1-\frac{\ln\left(1-\mathrm{DL}\right)}{\ln Y}$",
13: r"$P_{al}\approx2^{-m}$",
14: r"$\mathrm{CI}_{95}=\frac{\hat{p}+\frac{z^{2}}{2n}\pm z\sqrt{\frac{\hat{p}(1-\hat{p})}{n}+\frac{z^{2}}{4n^{2}}}}{1+\frac{z^{2}}{n}},\quad z=1.96$",
15: r"$\kappa=\frac{p_o-p_e}{1-p_e}$",
16: r"$Q=\sum_{i=1}^{5}q_i,\qquad q_i\in\{0,1\}$",
}
for n,t in EQ.items():
    fig=plt.figure(figsize=(7,0.9)); fig.text(0.5,0.5,t,ha="center",va="center",fontsize=15)
    fig.savefig(f"fig/eq_{n}.png",dpi=220,bbox_inches="tight",pad_inches=0.06,transparent=False,facecolor="white"); plt.close(fig)
print("ok")
