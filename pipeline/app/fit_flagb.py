"""Weekly (Monday) refit of the flagb pick-of-record coefficients (Nov 30, 2026; tdizzy).
P(a) = logistic(a_market * logit(no-vig P(a)) + b_ratings * z + c_flag * max(0, g) * s)
  z = v0.5-fit ratings logit, g = odds-free stats estimate P(fav) - no-vig P(fav), s = +1 toward the market favourite.
  The stats estimate never sees odds; this term only compares it with the line afterwards.
Data: model/flagb_hist.csv (2019 - Nov 21, 2026: walk-forward stats estimate, out-of-fold ratings z, vig-free close; built by
/workspace/ufc-exp/r8/flag_fm.py) + every graded locked pick in picks.json (est_a, z, mkt_a logged at lock).
Gate (stability + held-out, nothing hand-set): W = last 365 days of graded fights. Candidate = fit on fights before W.
PROMOTE only if (1) candidate log loss on W <= current on W, (2) c_flag > 0, (3) the term's sign agrees on 3 expanding refits
(ending 2 yrs before W, 1 yr before W, at W), (4) |delta a|,|delta b| <= 0.25 and |delta c| <= 1.5 vs current. Else keep current.
Writes model/flagb.json (history appended) and prints FLAGB_PROMOTED=0/1."""
import os,json,csv,math,datetime as dt
import numpy as np
from scipy.optimize import minimize
HERE=os.path.dirname(os.path.abspath(__file__)); FJ=HERE+'/model/flagb.json'
def rows():
    R=[]
    for r in csv.DictReader(open(HERE+'/model/flagb_hist.csv')): R.append((r['date'],int(r['y']),float(r['p_mkt']),float(r['z']),float(r['est'])))
    last=max(r[0] for r in R)
    try: P=json.load(open(HERE+'/picks.json'))['picks']
    except Exception: P={}
    for v in P.values():
        if v.get('result') not in ('W','L') or v.get('est_a') is None or v.get('z') is None or not v.get('frozen_at') or v['ev_iso']<=last: continue
        R.append((v['ev_iso'],1 if v['winner']=='a' else 0,v['mkt_a']/100,float(v['z']),float(v['est_a'])))
    R.sort(); return R
def design(R):
    pm=np.array([r[2] for r in R]); pm=np.clip(pm,1e-4,1-1e-4); m=np.log(pm/(1-pm)); z=np.array([r[3] for r in R]); est=np.array([r[4] for r in R])/100
    fa=pm>=.5; g=np.where(fa,est-pm,pm-est); s=np.where(fa,1.,-1.)
    return np.c_[m,z,np.maximum(0,g)*s],np.array([r[1] for r in R],float)
def fit(X,y):
    f=lambda b:np.mean(np.logaddexp(0,-(X@b))*y+np.logaddexp(0,X@b)*(1-y))
    return minimize(f,np.array([1.,.2,1.]),method='BFGS').x
def ll(X,y,b): z=X@b; return float(np.mean(np.logaddexp(0,-z)*y+np.logaddexp(0,z)*(1-y)))
def main():
    J=json.load(open(FJ)); R=rows(); X,y=design(R); d=np.array([r[0] for r in R])
    asof=dt.date.fromisoformat(max(d)); w0=(asof-dt.timedelta(days=364)).isoformat()
    tr=d<w0; W=~tr; cur=np.array([J['a_market'],J['b_ratings'],J['c_flag']])
    cand=fit(X[tr],y[tr])
    sg=[]
    for yrs in (2,1,0):
        e=(dt.date.fromisoformat(w0)-dt.timedelta(days=365*yrs)).isoformat(); k=d<e
        if k.sum()>=500: sg.append(float(fit(X[k],y[k])[2]))
    ll_c,ll_o=ll(X[W],y[W],cand),ll(X[W],y[W],cur)
    gate=dict(heldout_ll=ll_c<=ll_o,c_positive=cand[2]>0,sign_stable=bool(sg) and all(v>0 for v in sg),
              bounded=bool(abs(cand[0]-cur[0])<=.25 and abs(cand[1]-cur[1])<=.25 and abs(cand[2]-cur[2])<=1.5),enough=int(W.sum())>=150)
    gate={k:bool(v) for k,v in gate.items()}; promote=all(gate.values()); now=dt.datetime.now().astimezone().isoformat(timespec='seconds')
    entry=dict(at=now,n_fit=int(tr.sum()),n_window=int(W.sum()),window=f"{w0}..{asof}",candidate=[round(float(v),4) for v in cand],current=cur.round(4).tolist(),
               ll_candidate=round(ll_c,4),ll_current=round(ll_o,4),c_on_expanding_refits=[round(v,3) for v in sg],gate=gate,promoted=promote)
    if promote:
        J.update(a_market=round(float(cand[0]),4),b_ratings=round(float(cand[1]),4),c_flag=round(float(cand[2]),4),fitted=now,
                 fitted_on=f"{min(d)}..{max(d[tr])} (n={int(tr.sum())}; held-out {w0}..{asof} passed the gate)",version='flagb-'+now[:10])
    J.setdefault('history',[]).append(entry); json.dump(J,open(FJ,'w'),indent=1)
    print(json.dumps(entry)); print('FLAGB_PROMOTED='+('1' if promote else '0'))
if __name__=='__main__': main()
