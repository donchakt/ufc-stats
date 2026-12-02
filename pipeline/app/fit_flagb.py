"""Weekly (Monday) refit of the flagb5 base coefficients (Nov 30, 2026; tdizzy) and, from Dec 2, 2026, of the flagr50 pick of record (main_r50 below).
P(a) = logistic(a_market * logit(no-vig P(a)) + b_ratings * z + c_flag * max(0, g) * s + d_five * five * s [+ e_hit * hit_d if the live mode is flagb5h])
  five = 1 for a scheduled 5-round bout (r9, Nov 30, 2026: favourites underperform the line in 5-rounders; fitted, not hand-set).
  e_hit is the flagb5h TRIAL term (r34, Nov 30, 2026). It is frozen from the 2019-23 fit and is NOT refit here.
  z = v0.5-fit ratings logit, g = odds-free stats estimate P(fav) - no-vig P(fav), s = +1 toward the market favourite.
  The stats estimate never sees odds; this term only compares it with the line afterwards.
Data: model/flagb_hist.csv (2019 - Nov 21, 2026: walk-forward stats estimate, out-of-fold ratings z, vig-free close; built by
/workspace/ufc-exp/r8/flag_fm.py) + every graded locked pick in picks.json (est_a, z, mkt_a logged at lock).
Gate (stability + held-out, nothing hand-set): W = last 365 days of graded fights. Candidate = fit on fights before W.
PROMOTE only if (1) candidate log loss on W <= current on W, (2) c_flag > 0 and d_five < 0, (3) both terms' signs agree on 3 expanding refits
(ending 2 yrs before W, 1 yr before W, at W), (4) |delta a|,|delta b| <= 0.25, |delta c| <= 1.5, |delta d| <= 0.5 vs current. Else keep current.
Writes model/flagb.json (history appended) and prints FLAGB_PROMOTED=0/1."""
import os,json,csv,math,datetime as dt
import numpy as np
from scipy.optimize import minimize
HERE=os.path.dirname(os.path.abspath(__file__)); FJ=HERE+'/model/flagb.json'
def rows():
    R=[]
    for r in csv.DictReader(open(HERE+'/model/flagb_hist.csv')): R.append((r['date'],int(r['y']),float(r['p_mkt']),float(r['z']),float(r['est']),int(r.get('five') or 0)))
    last=max(r[0] for r in R)
    try: P=json.load(open(HERE+'/picks.json'))['picks']
    except Exception: P={}
    for v in P.values():
        if v.get('result') not in ('W','L') or v.get('est_gapage',v.get('est_a')) is None or v.get('z_v05',v.get('z')) is None or not v.get('frozen_at') or v['ev_iso']<=last: continue
        R.append((v['ev_iso'],1 if v['winner']=='a' else 0,v['mkt_a']/100,float(v.get('z_v05',v['z'])),float(v.get('est_gapage',v['est_a'])),int(v.get('five') or 0)))   # flagr50 picks log the flagb5 inputs as z_v05 / est_gapage
    R.sort(); return R
def design(R):
    pm=np.array([r[2] for r in R]); pm=np.clip(pm,1e-4,1-1e-4); m=np.log(pm/(1-pm)); z=np.array([r[3] for r in R]); est=np.array([r[4] for r in R])/100
    fa=pm>=.5; g=np.where(fa,est-pm,pm-est); s=np.where(fa,1.,-1.)
    f5=np.array([r[5] for r in R],float)
    return np.c_[m,z,np.maximum(0,g)*s,f5*s],np.array([r[1] for r in R],float)
def fit(X,y):
    f=lambda b:np.mean(np.logaddexp(0,-(X@b))*y+np.logaddexp(0,X@b)*(1-y))
    return minimize(f,np.array([1.,.2,1.,0.]),method='BFGS').x
def ll(X,y,b): z=X@b; return float(np.mean(np.logaddexp(0,-z)*y+np.logaddexp(0,z)*(1-y)))
def main():
    J=json.load(open(FJ)); R=rows(); X,y=design(R); d=np.array([r[0] for r in R])
    asof=dt.date.fromisoformat(max(d)); w0=(asof-dt.timedelta(days=364)).isoformat()
    tr=d<w0; W=~tr; cur=np.array([J['a_market'],J['b_ratings'],J['c_flag'],J.get('d_five',0.0)])
    cand=fit(X[tr],y[tr])
    sg=[]
    for yrs in (2,1,0):
        e=(dt.date.fromisoformat(w0)-dt.timedelta(days=365*yrs)).isoformat(); k=d<e
        if k.sum()>=500: q=fit(X[k],y[k]); sg.append((float(q[2]),float(q[3])))
    ll_c,ll_o=ll(X[W],y[W],cand),ll(X[W],y[W],cur)
    gate=dict(heldout_ll=ll_c<=ll_o,c_positive=cand[2]>0,d_negative=cand[3]<0,sign_stable=bool(sg) and all(c>0 and d<0 for c,d in sg),
              bounded=bool(abs(cand[0]-cur[0])<=.25 and abs(cand[1]-cur[1])<=.25 and abs(cand[2]-cur[2])<=1.5 and abs(cand[3]-cur[3])<=.5),enough=int(W.sum())>=150)
    gate={k:bool(v) for k,v in gate.items()}; promote=all(gate.values()); now=dt.datetime.now().astimezone().isoformat(timespec='seconds')
    entry=dict(at=now,n_fit=int(tr.sum()),n_window=int(W.sum()),window=f"{w0}..{asof}",candidate=[round(float(v),4) for v in cand],current=cur.round(4).tolist(),
               ll_candidate=round(ll_c,4),ll_current=round(ll_o,4),cd_on_expanding_refits=[[round(c,3),round(d,3)] for c,d in sg],gate=gate,promoted=promote)
    if promote:
        ver=('flagb5h-' if J.get('e_hit') is not None or str(J.get('version','')).startswith('flagb5h') else 'flagb-')+now[:10]
        J.update(a_market=round(float(cand[0]),4),b_ratings=round(float(cand[1]),4),c_flag=round(float(cand[2]),4),d_five=round(float(cand[3]),4),fitted=now,
                 fitted_on=f"{min(d)}..{max(d[tr])} (n={int(tr.sum())}; held-out {w0}..{asof} passed the gate)",version=ver)
        # e_hit (flagb5h trial) is frozen; do not overwrite it
    J.setdefault('history',[]).append(entry); json.dump(J,open(FJ,'w'),indent=1)
    print(json.dumps(entry)); print('FLAGB_PROMOTED='+('1' if promote else '0'))

# ---------------------------------------------------------------- flagr50 (pick of record from Dec 2, 2026; tdizzy pt503u)
# P(a)=logistic(a_market*logit(no-vig P(a)) + b_stats*logit(p50) + c_flag*max(0,g50)*s + d_five*five*s + e_hit*hit_d)
# Data: model/r50_hist.csv (2019 - Nov 21, 2026: walk-forward p50 from /workspace/ufc-exp/r50, closing no-vig odds) + every graded
# locked flagr50 pick in picks.json (p50, est_sd, hit_d, five, mkt_a logged at lock). Same gate as flagb5: candidate fitted on fights
# before the last-365-day window W must have log loss on W <= current, c>0 and d<0 on 3 expanding refits, bounded steps, >=150 in W.
# The display blend (shown stats estimate) is refit too, only if it beats the current display weights on W (log loss).
FR=HERE+'/model/flagr50.json'
def rows_r50():
    R=[]
    for r in csv.DictReader(open(HERE+'/model/r50_hist.csv')):
        R.append((r['date'],int(r['y']),float(r['p_mkt']),float(r['p50']),int(r['five'] or 0),float(r['hit'] or 0),float(r['est_sd'])))
    last=max(r[0] for r in R)
    try: P=json.load(open(HERE+'/picks.json'))['picks']
    except Exception: P={}
    for v in P.values():
        if v.get('result') not in ('W','L') or v.get('used')!='flagr50' or v.get('p50') is None or not v.get('frozen_at') or v['ev_iso']<=last: continue
        R.append((v['ev_iso'],1 if v['winner']=='a' else 0,v['mkt_a']/100,float(v['p50']),int(v.get('five') or 0),float(v.get('hit_d') or 0),float(v.get('est_sd') or v['p50'])))
    R.sort(); return R
def design_r50(R):
    pm=np.clip(np.array([r[2] for r in R]),1e-4,1-1e-4); p50=np.clip(np.array([r[3] for r in R])/100,1e-4,1-1e-4)
    lg=lambda p:np.log(p/(1-p)); fa=pm>=.5; s=np.where(fa,1.,-1.); g=np.where(fa,p50-pm,pm-p50)
    f5=np.array([r[4] for r in R],float); hit=np.array([r[5] for r in R]); sd=np.clip(np.array([r[6] for r in R])/100,1e-4,1-1e-4)
    return np.c_[lg(pm),lg(p50),np.maximum(0,g)*s,f5*s,hit],np.c_[lg(p50),lg(sd),hit],np.array([r[1] for r in R],float)
def fitb(X,y,b0):
    f=lambda b:np.mean(np.logaddexp(0,-(X@b))*y+np.logaddexp(0,X@b)*(1-y))
    return minimize(f,np.array(b0,float),method='BFGS').x
def main_r50():
    J=json.load(open(FR)); R=rows_r50(); X,Xd,y=design_r50(R); d=np.array([r[0] for r in R])
    asof=dt.date.fromisoformat(max(d)); w0=(asof-dt.timedelta(days=364)).isoformat(); tr=d<w0; W=~tr
    K=['a_market','b_stats','c_flag','d_five','e_hit']; cur=np.array([J[k] for k in K]); cand=fitb(X[tr],y[tr],cur)
    sg=[]
    for yrs in (2,1,0):
        e=(dt.date.fromisoformat(w0)-dt.timedelta(days=365*yrs)).isoformat(); k=d<e
        if k.sum()>=500: q=fitb(X[k],y[k],cur); sg.append((float(q[2]),float(q[3])))
    ll_c,ll_o=ll(X[W],y[W],cand),ll(X[W],y[W],cur)
    lim=np.array([.25,.25,1.5,.5,.3])
    gate=dict(heldout_ll=ll_c<=ll_o,c_positive=cand[2]>0,d_negative=cand[3]<0,sign_stable=bool(sg) and all(c>0 and dd<0 for c,dd in sg),
              bounded=bool(np.all(np.abs(cand-cur)<=lim)),enough=int(W.sum())>=150)
    gate={k:bool(v) for k,v in gate.items()}; promote=all(gate.values()); now=dt.datetime.now().astimezone().isoformat(timespec='seconds')
    D_=J['display']; dcur=np.array([D_['w_p50'],D_['w_sd'],D_['w_hit']]); dcand=fitb(Xd[tr],y[tr],dcur)
    dpromote=bool(ll(Xd[W],y[W],dcand)<=ll(Xd[W],y[W],dcur))
    entry=dict(at=now,n_fit=int(tr.sum()),n_window=int(W.sum()),window=f"{w0}..{asof}",candidate=[round(float(v),4) for v in cand],current=cur.round(4).tolist(),
               ll_candidate=round(ll_c,4),ll_current=round(ll_o,4),cd_on_expanding_refits=[[round(c,3),round(dd,3)] for c,dd in sg],gate=gate,promoted=promote,
               display_candidate=[round(float(v),4) for v in dcand],display_promoted=dpromote)
    if promote:
        J.update({k:round(float(v),4) for k,v in zip(K,cand)}); J.update(fitted=now,version='flagr50-'+now[:10],fitted_on=f"{min(d)}..{max(d[tr])} (n={int(tr.sum())}; held-out {w0}..{asof} passed the gate)")
    if dpromote:
        # final display weights refit on everything once the candidate passed on W
        dall=fitb(Xd,y,dcand); D_.update(w_p50=round(float(dall[0]),4),w_sd=round(float(dall[1]),4),w_hit=round(float(dall[2]),4),fitted_on=f"{min(d)}..{max(d)} (n={len(d)}; refit {now[:10]})")
    J.setdefault('history',[]).append(entry); json.dump(J,open(FR,'w'),indent=1)
    print(json.dumps(entry)); print('FLAGR50_PROMOTED='+('1' if promote else '0'))
if __name__=='__main__':
    main()   # flagb5 / flagb5h coefficients (shadow + fallback)
    try: mode=json.load(open(HERE+'/model/LIVE.json')).get('pick_of_record')
    except Exception: mode=None
    if mode=='flagr50': main_r50()
