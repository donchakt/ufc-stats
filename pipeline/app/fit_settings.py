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
FREE=['K','NEWK','IDLE0','TAU','FIN','SPLIT']
BOUNDS=dict(K=(8,160),NEWK=(0,4),IDLE0=(0,3),TAU=(0.5,10),FIN=(0.8,2.5),SPLIT=(0.1,1.2))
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
    p={k:EL.P_DEFAULT[k] for k in FREE}; best=evaluate(p)['train_ll']; step={k:0.25 for k in FREE}
    for it in range(40):
        moved=False
        for k in FREE:
            for f in (1+step[k],1/(1+step[k])) if k not in ('IDLE0',) else (None,None):
                q=dict(p)
                if f is None: q[k]=min(BOUNDS[k][1],max(BOUNDS[k][0],p[k]+(step[k] if not moved else -step[k])))
                else: q[k]=min(BOUNDS[k][1],max(BOUNDS[k][0],p[k]*f))
                v=evaluate(q)['train_ll']
                if v<best-1e-6: p,best,moved=q,v,True
        if not moved:
            step={k:v/2 for k,v in step.items()}
            if max(step.values())<0.02: break
        print('iter',it,round(best,5),{k:round(v,3) for k,v in p.items()},flush=True)
    return p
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
