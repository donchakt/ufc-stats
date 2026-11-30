"""Fit the overall-rating weights on past fights (tdizzy's rule: no hand-set weights).
Free weights: SKILL composite (Striking, Wrestling, Grappling, Defence, Cardio/Durability; sum 1) and the top-level blend
(Results, Skill, Ranking; sum 1), plus the logistic slope k of the win-probability estimate.
Data: winprob_hist_components.json = every UFC fight 2018+ with each fighter's inputs computed strictly before the fight
(point-in-time ranking proxy, see fit_overall.py). Fit = max likelihood of the winner on fights before 2022 (train);
validation = the same weights scored on 2022+ fights (held out, never seen by the fit). Production weights = refit on all
fights, accepted only if the held-out check beats the previous weights. Writes weights_fit.json; ratings.py reads it.
Usage: python3 fit_weights.py [--components path]"""
import json,math,os,sys,datetime as dt
import numpy as np
from scipy.optimize import minimize
HERE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,HERE)
import ratings as R
CF=sys.argv[sys.argv.index('--components')+1] if '--components' in sys.argv else HERE+'/winprob_hist_components.json'
if '--rebuild' in sys.argv:   # recompute the point-in-time inputs for every fight first (adds fights since the last refit)
    import fit_overall as FO; FO.build_components()
rows=[r for r in json.load(open(CF)) if 'g' in r['A'] and 'g' in r['B']]
KS=['STR','WRE','GRA','DEF','CDU']
def arr(side):
    g=np.array([[r[side]['g'][k] for k in KS] for r in rows]); Rr=np.array([r[side]['R'] for r in rows])
    n=np.array([r[side]['n'] for r in rows]); bn=np.array([r[side]['bn'] for r in rows])
    rk=np.array([R.rank10(r[side]['lab']) if r[side]['lab'] else np.nan for r in rows])
    return g,Rr,n,bn,rk
A=arr('A'); B=arr('B'); y=np.array([r['y'] for r in rows]); d=np.array([r['d'] for r in rows])
def ov(side,ws,wt,round1=False):
    g,Rr,n,bn,rk=side
    sk=g@ws; base=(wt[0]*Rr+wt[1]*sk)/(wt[0]+wt[1]); sh=np.minimum(1,(n+1)/R.SHRINK_D); perf=5.5+sh*(base-5.5)
    rkx=np.where(np.isnan(rk),np.minimum(R.UNRANKED_CAP,perf),rk)
    o=(wt[0]+wt[1])*perf+wt[2]*rkx
    o=np.minimum(9.8,o+bn)
    return np.round(o,1) if round1 else o
def sm(z): e=np.exp(z-z.max()); return e/e.sum()
def unpack(p): return sm(np.r_[0,p[0:4]]),sm(np.r_[0,p[4:6]]),math.exp(p[6])
def nll(p,mask):
    ws,wt,k=unpack(p); x=ov(A,ws,wt)-ov(B,ws,wt); z=k*x[mask]
    return float(np.mean(np.logaddexp(0,-z)*y[mask]+np.logaddexp(0,z)*(1-y[mask])))
def metrics(ws,wt,mask,k=None):
    x=ov(A,ws,wt,True)-ov(B,ws,wt,True)
    if k is None:   # slope fit on the same mask
        k=minimize(lambda q:np.mean(np.logaddexp(0,-q[0]*x[mask])*y[mask]+np.logaddexp(0,q[0]*x[mask])*(1-y[mask])),[0.4]).x[0]
    return x,k
def score(x,k,mask):
    xm,ym=x[mask],y[mask]; p=1/(1+np.exp(-k*xm)); dec=xm!=0
    return dict(n=int(mask.sum()),logloss=round(float(np.mean(-np.log(np.where(ym==1,p,1-p)))),4),brier=round(float(np.mean((p-ym)**2)),4),
                accuracy=round(float(np.mean((xm[dec]>0)==(ym[dec]==1))),3),ties=int((~dec).sum()))
def fit(mask,starts=8):
    best=None; rng=np.random.default_rng(7)
    for i in range(starts):
        p0=np.r_[rng.normal(0,.5,6),math.log(.4)] if i else np.r_[np.log(np.array(list(R.W.values()))[1:]/R.W['STR']),np.log(np.array([.3,.3])/.4),math.log(.4)]
        r=minimize(nll,p0,args=(mask,),method='Nelder-Mead',options=dict(maxiter=6000,xatol=1e-5,fatol=1e-8))
        r=minimize(nll,r.x,args=(mask,),method='Powell')
        if best is None or r.fun<best.fun: best=r
    return unpack(best.x)
tr=d<'2022'; te=d>='2022'; al=np.ones_like(tr,bool)
cur_ws=np.array([R.W_DEFAULT[k] for k in KS]) if hasattr(R,'W_DEFAULT') else np.array([R.W[k] for k in KS])
cur_wt=np.array([R.W2_DEFAULT[k] for k in ('RES','SKILL','RANK')]) if hasattr(R,'W2_DEFAULT') else np.array([R.W2[k] for k in ('RES','SKILL','RANK')])
out=dict(fitted=dt.datetime.now().isoformat(timespec='seconds'),components=os.path.basename(CF),n_all=int(al.sum()),n_train=int(tr.sum()),n_test=int(te.sum()),
         range=f"{min(d)}..{max(d)}",train='2018-2021',test='2022+')
# previous (hand-set) weights: slope fit on train, scored on test
x,k=metrics(cur_ws,cur_wt,tr); out['previous']=dict(skill=dict(zip(KS,cur_ws.round(3).tolist())),blend=dict(zip(('RES','SKILL','RANK'),cur_wt.round(3).tolist())),k_train=round(k,3),test=score(x,k,te),train=score(x,k,tr))
ws,wt,k=fit(tr); x,k2=metrics(ws,wt,tr)
out['train_fit']=dict(skill=dict(zip(KS,ws.round(3).tolist())),blend=dict(zip(('RES','SKILL','RANK'),wt.round(3).tolist())),k_train=round(k2,3),test=score(x,k2,te),train=score(x,k2,tr))
# bootstrap the held-out log-loss difference (new - previous); negative = new is better
xp,kp=metrics(cur_ws,cur_wt,tr); rng=np.random.default_rng(11); idx=np.where(te)[0]
def ll_vec(x,k): p=1/(1+np.exp(-k*x)); return -np.log(np.where(y==1,p,1-p))
diff=ll_vec(x,k2)[idx]-ll_vec(xp,kp)[idx]
bs=[float(np.mean(diff[rng.integers(0,len(idx),len(idx))])) for _ in range(2000)]
out['test_logloss_diff']=dict(mean=round(float(diff.mean()),4),ci95=[round(float(np.percentile(bs,2.5)),4),round(float(np.percentile(bs,97.5)),4)])
wsA,wtA,_=fit(al); xA,kA=metrics(wsA,wtA,al)
out['production']=dict(skill=dict(zip(KS,wsA.round(3).tolist())),blend=dict(zip(('RES','SKILL','RANK'),wtA.round(3).tolist())),k=round(kA,3),all=score(xA,kA,al))
out['accepted']=bool(out['train_fit']['test']['logloss']<out['previous']['test']['logloss'])
json.dump(out,open(HERE+'/weights_fit.json','w'),indent=1)
print(json.dumps(out,indent=1))
if out['accepted']:   # refit the win-probability slope on the displayed overall with the new weights
    R.W.update(out['production']['skill']); R.W2.update(out['production']['blend'])
    import fit_overall as FO; f=FO.fit(force=True); print('win-prob fit:',{k:f[k] for k in ('k','n','logloss','accuracy')},'holdout',f['holdout'])
