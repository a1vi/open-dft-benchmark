import json,glob,math,ast,re,csv
import numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from scipy.optimize import least_squares
from scipy.special import gammaln
out={}
names=['alu8','mac4','fir8','crc32','mult8p','cmp32','matchfsm']
# M1
rows=[]
for f in sorted(glob.glob('log2/replay_*_k*_f*.json')):
    r=json.load(open(f)); ff=r['fault_free']; ff=ast.literal_eval(ff) if isinstance(ff,str) else ff
    P=r['patterns']; L=r['Lmax']; rows.append(dict(design=r['design'],frac=r['frac'],k=r['k'],P=P,L=L,meas=ff['cycles'],pred=(P+1)*L+P))
out['tt_runs']=len(rows); out['tt_exact']=sum(1 for r in rows if r['pred']==r['meas'])
byd={}
for r in rows:
    if r['frac']==1.0 or r['frac']>=0.99: byd[r['design']]=r
out['tt_full']=byd
# speedup table (exported pattern counts)
a=json.load(open('log/all_results.json')); sp={}
for n in names:
    P=len(json.load(open(f'log2/real_{n}_patterns.json'))['patterns']); N=a[n]['scan']['1']['flops']
    T={k:(P+1)*max(a[n]['scan'][k]['chain_lens'])+P for k in '1248'}
    sp[n]=dict(P=P,N=N,T=T,S8=T['1']/T['8'],eff=T['1']/T['8']/8,Smax=((P+1)*N+P)/((P+1)+P))
out['speed']=sp
# data volume
vol={}
for n,k in (('picorv32',4),('serv_top',4)):
    r=json.load(open(f'log2/real_{n}.json')); P=len(json.load(open(f'log2/real_{n}_patterns.json'))['patterns']); N=r['flops']
    L=math.ceil(N/k); vol[n]=dict(P=P,N=N,pi=r['pi'],po=r['po'],V=P*(2*N+r['pi']+r['po']),L=L,T=(P+1)*L+P)
out['vol']=vol
# k_min example picorv32: budget 10 ms at 50 MHz
v=vol['picorv32']; Tmax=10e-3*50e6; Lm=math.floor((Tmax-v['P'])/(v['P']+1)); kmin=math.ceil(v['N']/Lm); out['kmin']=dict(budget_ms=10,f_MHz=50,Lmax=Lm,kmin=kmin,Lbal=math.ceil(v['N']/kmin),T=(v['P']+1)*math.ceil(v['N']/kmin)+v['P'])
# area OOS
oos={}
for n,N in (('picorv32',1597),('serv_top',163)):
    t=open(f'log/{n}.stat.txt').read(); A=float(re.findall(r'Chip area[^:]*:\s*([0-9.]+)',t)[-1]); oos[n]=dict(A=A,pred=100*6.256*N/A)
oos['picorv32']['meas']=12.9; oos['serv_top']['meas']=14.2; out['area']=oos
# SAT law
src=[(n,f'log2/real_{n}.json') for n in names+['serv_top','picorv32']]+[(c,f'log2/iscas_{c}.json') for c in ['s9234tc','s13207tc','s15850tc','s35932tc','s38417tc','s38584tc']]
D=[]
for n,f in src:
    r=json.load(open(f)); D.append((n,r['gates'],r['t_total']))
g=np.array([d[1] for d in D],float); t=np.array([d[2] for d in D],float)
b,c=np.polyfit(np.log(g),np.log(t),1); r2=np.corrcoef(np.log(g),np.log(t))[0,1]**2
loo=[]
for i in range(len(D)):
    m=np.arange(len(D))!=i; bb,cc=np.polyfit(np.log(g[m]),np.log(t[m]),1); loo.append(math.exp(cc)*g[i]**bb)
ratio=np.array(loo)/t
iscas=[i for i,d in enumerate(D) if d[0].startswith('s') and d[0].endswith('tc')]
b6,c6=np.polyfit(np.log(g[iscas]),np.log(t[iscas]),1)
out['sat']=dict(b=b,c=math.exp(c),r2=r2,geo=float(math.exp(np.mean(np.abs(np.log(ratio))))),rmin=float(ratio.min()),rmax=float(ratio.max()),b6=b6,
  rows=[dict(n=D[i][0],g=D[i][1],t=D[i][2],loo=loo[i],ratio=float(ratio[i])) for i in range(len(D))],
  oos6={n:dict(pred=math.exp(c6)*gg**b6,meas=tt,ratio=math.exp(c6)*gg**b6/tt) for n,gg,tt in D if n in('serv_top','picorv32')})
# DPPM
Y=[0.5,0.8,0.9,0.95]; DP=[1000,100,10]
out['req']={str(d):{str(y):100*(1-math.log(1-d/1e6)/math.log(y)) for y in Y} for d in DP}
# cmp32 example
p=2.0**-32; out['cmp']=dict(p=p,N99=math.log(0.01)/math.log(1-p))
# Beta-geometric negative result
def B(a_,b_,N): return np.exp(gammaln(b_+N)+gammaln(a_+b_)-gammaln(b_)-gammaln(a_+b_+N))
def mod(th,N): w0,la,lb=th; return 1-(w0+(1-w0)*B(np.exp(la),np.exp(lb),N))
def fit(N,fc):
    best=None
    for a0 in (0.05,0.2,0.5):
        for b0 in (0.5,2,10):
            try: r=least_squares(lambda th:mod(th,N)-fc,[max(1-fc[-1]-0.02,0),np.log(a0),np.log(b0)],bounds=([0,-6,-6],[1,3,8]))
            except Exception: continue
            if best is None or r.cost<best.cost: best=r
    return best
maes=[];mxs=[];rm=[]
for n,f in src:
    cv=json.load(open(f))['curve']; cv=np.array(ast.literal_eval(cv) if isinstance(cv,str) else cv,float); N=cv[:,0]; fc=cv[:,1]
    r=fit(N,fc); rm.append(100*np.sqrt(np.mean((mod(r.x,N)-fc)**2)))
    m=N<=N.max()/4; rh=fit(N[m],fc[m]); ph=mod(rh.x,N[~m]); maes.append(100*np.mean(np.abs(ph-fc[~m]))); mxs.append(100*np.max(np.abs(ph-fc[~m])))
out['beta']=dict(n=len(src),rmse_min=min(rm),rmse_max=max(rm),mae_min=min(maes),mae_max=max(maes),max_hold=max(mxs))
# kappa from spot check
csv.field_size_limit(10**9)
O={}
for i in range(1,7):
    for x in json.load(open(f'../screen/out/o{i}.json')): O[x['id']]=x
S={x['id']:x for x in json.load(open('../screen/out/spot_out.json'))}; K=json.load(open('../screen/spot_key.json'))['read']
n=len(K); po=sum(1 for i in K if O[i]['decision']==S[i]['decision'])/n
a1=sum(1 for i in K if O[i]['decision']=='include')/n; b1=sum(1 for i in K if S[i]['decision']=='include')/n
pe=a1*b1+(1-a1)*(1-b1); out['kappa']=dict(n=n,po=po,pe=pe,k=(po-pe)/(1-pe))
json.dump(out,open('log3/models.json','w'),indent=1,default=float)
print(json.dumps({k:out[k] for k in ('tt_runs','tt_exact','kmin','area','req','cmp','beta','kappa')},indent=0,default=float)[:1800])
print('SAT',{k:v for k,v in out['sat'].items() if k not in('rows',)})
print({n:(round(v['S8'],2),round(v['eff'],2),round(v['Smax'],1)) for n,v in sp.items()})
print(vol)
# figure
fig,ax=plt.subplots(1,3,figsize=(13,3.9))
plt.rcParams.update({'font.size':9,'font.family':'serif'})
ks=np.array([1,2,4,8])
for n,v in sp.items(): ax[0].plot(ks,[v['T']['1']/v['T'][str(k)] for k in ks],marker='o',lw=1,label=n)
ax[0].plot(ks,ks,'k--',lw=1,label='ideal'); ax[0].set_xlabel('Scan chains k'); ax[0].set_ylabel('Speedup S(k)'); ax[0].set_xscale('log',base=2); ax[0].set_yscale('log',base=2); ax[0].set_title('(a) Test-time speedup (Eq. 6)',fontsize=9); ax[0].legend(fontsize=6,ncol=2)
for i,d in enumerate(D):
    ax[1].scatter(t[i],loo[i],s=18,c='tab:red' if d[0] in('serv_top','picorv32') else 'tab:blue')
lim=[0.3,500]; ax[1].plot(lim,lim,'k--',lw=1); ax[1].set_xscale('log'); ax[1].set_yscale('log'); ax[1].set_xlabel('Measured ATPG time (s)'); ax[1].set_ylabel('Leave-one-out prediction (s)'); ax[1].set_title('(b) Runtime law (Eq. 10), 15 designs',fontsize=9)
yy=np.linspace(0.4,0.97,200)
for d in (1000,100,10): ax[2].plot(yy,[100*(1-math.log(1-d/1e6)/math.log(y)) for y in yy],label=f'{d} DPPM')
ax[2].set_xlabel('Process yield Y'); ax[2].set_ylabel('Required coverage T (%)'); ax[2].set_ylim(97,100.02); ax[2].set_title('(c) Required coverage (Eq. 12)',fontsize=9); ax[2].legend(fontsize=7)
for a_ in ax: a_.grid(alpha=0.3,lw=0.4)
plt.tight_layout(); plt.savefig('fig/f11_models.png',dpi=220); print('fig ok')
