"""Fit the Elo settings (K, new-fighter boost, inactivity decay, finish / split multipliers) on past fights, train/test like
fit_weights.py: the Elo runs over the whole UFC history; its pre-fight win chance (with a fitted slope) is scored on 2018-2021
fights (train, used to choose the settings) and on 2022+ fights (test, never used to choose). Accepted only if the test log loss
beats the old hand-set settings. Writes settings_fit.json['elo']; elo.py reads it. Run before fit_weights.py (which refits the
rating-level settings: rank scale, unranked cap, résumé bonus, peak blend, shrink, results scale)."""
import json,math,os,sys,datetime as dt
import numpy as np
from scipy.optimize import minimize_scalar
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
import elo as EL
FP=HERE+'/settings_fit.json'
B=EL.bouts()
# Free settings. Layoff decay = steady regression to the mean (RHO per year) + extra decay after an IDLE0-year layoff (TAU).
# IDLE0 is kept >= 0.75 yr: normal UFC gaps are 4-8 months, and on Nov 30, 2026 a free start (0.25 yr, i.e. "decay" after 3
# months) only won by noise at the Elo level and lost on the held-out overall rating. Opponent-tier terms (ELITE/EW/LS in
# elo.update) were tested the same day and rejected (held-out worse), so they stay neutral and are not fitted.
FREE=['K','NEWK','FIN','SPLIT','IDLE0','TAU','RHO']
BOUNDS=dict(K=(8,160),NEWK=(0,4),IDLE0=(0.75,3),TAU=(0.5,10),FIN=(0.5,2.5),SPLIT=(0.05,1.2),RHO=(0,1))
def run(p):
    old=dict(EL.P); e=EL.Elo(B,**{**EL.P_DEFAULT,**p}); EL.P.clear(); EL.P.update(old)
    x=[];y=[];d=[]
    for dd,a,b,ra,rb,S,na,nb in e.hist:
        if dd<dt.date(2018,1,1) or S==.5 or na<1 or nb<1: continue
        x.append((ra-rb)/400*math.log(10)); y.append(S); d.append(dd.isoformat())
    return np.array(x),np.array(y),np.array(d)
def ll(x,y,c): z=c*x; return float(np.mean(np.logaddexp(0,-z)*y+np.logaddexp(0,z)*(1-y)))
def fitc(x,y): return minimize_scalar(lambda c:ll(x,y,c),bounds=(0.05,3),method='bounded').x
def evaluate(p):
    x,y,d=run(p); tr=d<'2022'; te=~tr; c=fitc(x[tr],y[tr])
    acc=lambda m:float(np.mean((x[m]>0)==(y[m]==1)))
    return dict(train_ll=ll(x[tr],y[tr],c),test_ll=ll(x[te],y[te],c),test_brier=float(np.mean((1/(1+np.exp(-c*x[te]))-y[te])**2)),test_acc=acc(te&(x!=0)),c=c,n_train=int(tr.sum()),n_test=int(te.sum()))
def search():
    from scipy.optimize import minimize
    lo=np.array([BOUNDS[k][0] for k in FREE]); hi=np.array([BOUNDS[k][1] for k in FREE])
    tp=lambda u:dict(zip(FREE,lo+(hi-lo)/(1+np.exp(-np.clip(u,-30,30)))))
    def u0(p): return np.array([math.log((min(max(p[k],lo[i]+1e-3),hi[i]-1e-3)-lo[i])/(hi[i]-min(max(p[k],lo[i]+1e-3),hi[i]-1e-3))) for i,k in enumerate(FREE)])
    best=None
    for st in (dict(K=64,NEWK=1.0,FIN=1.25,SPLIT=0.5,IDLE0=0.8,TAU=2.5,RHO=0.05),dict(K=65,NEWK=0.25,FIN=0.9,SPLIT=0.1,IDLE0=0.8,TAU=1.1,RHO=0.13)):
        r=minimize(lambda u:evaluate(tp(u))['train_ll'],u0(st),method='Powell',options=dict(xtol=1e-3,ftol=1e-6,maxfev=800))
        if best is None or r.fun<best.fun: best=r
    return tp(best.x)
if __name__=='__main__':
    base=evaluate({k:EL.P_DEFAULT[k] for k in FREE}); p=search(); new=evaluate(p)
    out=json.load(open(FP)) if os.path.exists(FP) else {}
    prev=out.get('elo') if (out.get('elo') or {}).get('accepted') else None
    out['elo']=dict(fitted=dt.datetime.now().isoformat(timespec='seconds'),train='2018-2021',test='2022+',
        previous=dict(settings={k:EL.P_DEFAULT[k] for k in FREE},**{k:round(v,4) for k,v in base.items()}),
        fit=dict(settings={k:round(v,4) for k,v in p.items()},**{k:round(v,4) for k,v in new.items()}),
        production={k:round(v,4) for k,v in p.items()},accepted=bool(new['test_ll']<base['test_ll']))
    if not out['elo']['accepted'] and prev:   # keep the last accepted settings in production
        out['elo'].update(rejected_fit=out['elo']['fit'],fit=prev['fit'],production=prev['production'],accepted=True,kept_previous=prev['fitted'])
    json.dump(out,open(FP,'w'),indent=1); print(json.dumps(out['elo'],indent=1))
