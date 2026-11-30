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
rows=[r for r in json.load(open(CF)) if 'g' in r['A'] and 'g' in r['B'] and 'w' in r['A']]
KS=['STR','WRE','GRA','DEF','CDU']
def arr(side):
    g=np.array([[r[side]['g'][k] for k in KS] for r in rows]); e=np.array([r[side]['e'] for r in rows])
    pk=np.array([np.nan if r[side]['pk'] is None else r[side]['pk'] for r in rows]); q=np.array([r[side]['q'] for r in rows])
    n=np.array([r[side]['n'] for r in rows])
    lab=[r[side]['lab'] for r in rows]
    champ=np.array([bool(l) and l.startswith('Champion') for l in lab]); num=np.array([int(l[1:]) if l and l.startswith('#') else np.nan for l in lab])
    unr=np.array([not l for l in lab])
    M=max(1,max(len(r[side].get('w',[])) for r in rows)); WO=np.zeros((len(rows),M)); WY=np.full((len(rows),M),99.0)
    for i,r in enumerate(rows):
        for j,(o_,y_) in enumerate(r[side].get('w',[])): WO[i,j]=o_; WY[i,j]=y_
    return dict(g=g,e=e,pk=pk,q=q,n=n,champ=champ,num=num,unr=unr,WO=WO,WY=WY)
A=arr('A'); B=arr('B'); y=np.array([r['y'] for r in rows]); d=np.array([r['d'] for r in rows])
def ov(S,ws,wt,st,round1=False):
    gap=np.where(np.isnan(S['pk']),0,np.maximum(0,S['pk']-S['e'])); el=S['e']+st['PEAK']*gap
    Rr=1+9/(1+np.exp(-(el-st['RES_C'])/st['RES_S']))
    q=(np.maximum(0,(S['WO']-st['Q0'])/100)*np.exp(-S['WY']/st['QT'])).sum(1)
    bn=st['BMAX']*(1-np.exp(-q/st['BQ']))*np.minimum(1,(S['n']+1)/5)
    sk=S['g']@ws; base=(wt[0]*Rr+wt[1]*sk)/(wt[0]+wt[1]); sh=np.minimum(1,(S['n']+1)/st['SHRINK_D']); perf=5.5+sh*(base-5.5)
    rk=np.where(S['champ'],st['RANK_C'],st['RANK_1']-(np.nan_to_num(S['num'],nan=1)-1)*(st['RANK_1']-st['RANK_15'])/14)
    rkx=np.where(S['unr'],np.minimum(st['UCAP'],perf),rk)
    o=np.minimum(9.8,(wt[0]+wt[1])*perf+wt[2]*rkx+bn)
    return np.round(o,1) if round1 else o
sg=lambda z:1/(1+math.exp(-max(-700.0,min(700.0,z)))); lg=lambda p:math.log(p/(1-p))
# settings live inside display-sane ranges (they only shape how the 1-10 numbers read; inside them every value is fitted):
# champion = 10 anchors the ranking scale, #1 8-9.8, #15 between 6.5 and #1, unranked cap 5-7.5 (below #15), results scale
# not a near on/off switch (spread 60-250 Elo), bonus <= 1 point. Without these the pure fit pushes #1 to ~5/10 (unstable
# between train and all-data refits) for a ~0.001 log-loss gain, which would make the app's ratings unreadable.
SK=['RES_C','RES_S','PEAK','BMAX','BQ','Q0','QT','RANK_1','RANK_15','UCAP','SHRINK_D']
RNG=dict(RES_C=(1400,1700),RES_S=(60,250),PEAK=(0,1),BMAX=(0,1),BQ=(0.5,30),Q0=(1450,1800),QT=(1,20),RANK_1=(8,9.8),RANK_15=(0,1),UCAP=(5,7.5),SHRINK_D=(1,10))
if not os.environ.get('FIT_Q'): SK=[k for k in SK if k not in ('Q0','QT')]   # résumé threshold/decay: tested Nov 30, 2026, no held-out gain (bonus fits to 0) -> fixed; FIT_Q=1 to test again
def to_st(z):
    st={k:RNG[k][0]+(RNG[k][1]-RNG[k][0])*sg(v) for k,v in zip(SK,z)}
    st.setdefault('Q0',R.SET_DEFAULT['Q0']); st.setdefault('QT',R.SET_DEFAULT['QT'])
    st['RANK_15']=6.5+(st['RANK_1']-6.5)*st['RANK_15']; st['UCAP']=min(st['UCAP'],st['RANK_15']); st['RANK_C']=10.0; return st
def from_st(st):
    st=dict(st); st['RANK_15']=(st['RANK_15']-6.5)/max(1e-6,st['RANK_1']-6.5)
    return np.array([lg(min(.999,max(.001,(st[k]-RNG[k][0])/(RNG[k][1]-RNG[k][0])))) for k in SK])
def sm(z): e=np.exp(z-z.max()); return e/e.sum()
def unpack(p): return sm(np.r_[0,p[0:4]]),sm(np.r_[0,p[4:6]]),math.exp(p[6]),to_st(p[7:])
def nll(p,mask):
    ws,wt,k,st=unpack(p); x=ov(A,ws,wt,st)-ov(B,ws,wt,st); z=k*x[mask]
    return float(np.mean(np.logaddexp(0,-z)*y[mask]+np.logaddexp(0,z)*(1-y[mask])))
def metrics(ws,wt,st,mask,k=None):
    x=ov(A,ws,wt,st,True)-ov(B,ws,wt,st,True)
    if k is None:   # slope fit on the same mask
        k=minimize(lambda q:np.mean(np.logaddexp(0,-q[0]*x[mask])*y[mask]+np.logaddexp(0,q[0]*x[mask])*(1-y[mask])),[0.4]).x[0]
    return x,k
def score(x,k,mask):
    xm,ym=x[mask],y[mask]; p=1/(1+np.exp(-k*xm)); dec=xm!=0
    return dict(n=int(mask.sum()),logloss=round(float(np.mean(-np.log(np.where(ym==1,p,1-p)))),4),brier=round(float(np.mean((p-ym)**2)),4),
                accuracy=round(float(np.mean((xm[dec]>0)==(ym[dec]==1))),3),ties=int((~dec).sum()))
def fit(mask,starts=6,st0=None,init=None):
    """Multi-start fit. The held-out loss is flat across quite different settings (they trade off against each other), so
    for week-to-week stability the search starts from the last accepted configuration (init) and only moves to another
    start's optimum if that is better on the training fights by more than 0.0005 log loss."""
    best=None; rng=np.random.default_rng(7); st0=st0 or R.SET_DEFAULT
    base=np.r_[np.log(np.array([R.W_DEFAULT[k] for k in KS])[1:]/R.W_DEFAULT['STR']),np.log(np.array([R.W2_DEFAULT['SKILL'],R.W2_DEFAULT['RANK']])/R.W2_DEFAULT['RES']),math.log(.4),from_st(st0)]
    p_init=None
    if init:
        ws0,wt0,stI=init; p_init=np.r_[np.log(np.maximum(1e-4,ws0[1:])/max(1e-4,ws0[0])),np.log(np.maximum(1e-4,wt0[1:])/max(1e-4,wt0[0])),math.log(.4),from_st(stI)]
    for i in range(starts+(1 if p_init is not None else 0)):
        if p_init is not None and i==starts: p0=p_init
        else: p0=base+(rng.normal(0,.5,len(base)) if i else 0)
        r=minimize(nll,p0,args=(mask,),method='Powell',options=dict(maxiter=20000,xtol=1e-4,ftol=1e-7))
        r=minimize(nll,r.x,args=(mask,),method='Nelder-Mead',options=dict(maxiter=8000,xatol=1e-5,fatol=1e-8))
        print('start',i,'(last accepted)' if p0 is p_init else '',round(r.fun,5),file=sys.stderr,flush=True)
        if p0 is p_init: r.fun_adj=r.fun-0.0005
        else: r.fun_adj=r.fun
        if best is None or r.fun_adj<best.fun_adj: best=r
    return unpack(best.x)
tr=d<'2022'; te=d>='2022'; al=np.ones_like(tr,bool)
cur_ws=np.array([R.W_DEFAULT[k] for k in KS]); cur_wt=np.array([R.W2_DEFAULT[k] for k in ('RES','SKILL','RANK')]); cur_st=dict(R.SET_DEFAULT)
PREV=json.load(open(HERE+'/weights_fit.json')) if os.path.exists(HERE+'/weights_fit.json') else {}
out=dict(fitted=dt.datetime.now().isoformat(timespec='seconds'),components=os.path.basename(CF),n_all=int(al.sum()),n_train=int(tr.sum()),n_test=int(te.sum()),
         range=f"{min(d)}..{max(d)}",train='2018-2021',test='2022+',version=2)
rd=lambda st:{k:round(float(v),3) for k,v in st.items()}
# previous (hand-set weights and settings): slope fit on train, scored on test
x,k=metrics(cur_ws,cur_wt,cur_st,tr); out['previous']=dict(skill=dict(zip(KS,cur_ws.round(3).tolist())),blend=dict(zip(('RES','SKILL','RANK'),cur_wt.round(3).tolist())),settings=cur_st,k_train=round(k,3),test=score(x,k,te),train=score(x,k,tr))
xp,kp=x,k
INIT=None
if PREV.get('accepted') and (PREV.get('production') or {}).get('settings') and os.environ.get('FIT_INIT','1')=='1':
    pr=PREV['production']; INIT=(np.array([pr['skill'][k] for k in KS]),np.array([pr['blend'][k] for k in ('RES','SKILL','RANK')]),{**R.SET_DEFAULT,**pr['settings']})
ws,wt,_,st=fit(tr,init=INIT); x,k2=metrics(ws,wt,st,tr)
out['train_fit']=dict(skill=dict(zip(KS,ws.round(3).tolist())),blend=dict(zip(('RES','SKILL','RANK'),wt.round(3).tolist())),settings=rd(st),k_train=round(k2,3),test=score(x,k2,te),train=score(x,k2,tr))
# bootstrap the held-out log-loss difference (new - previous); negative = new is better
rng=np.random.default_rng(11); idx=np.where(te)[0]
def ll_vec(x,k): p=1/(1+np.exp(-k*x)); return -np.log(np.where(y==1,p,1-p))
diff=ll_vec(x,k2)[idx]-ll_vec(xp,kp)[idx]
if os.environ.get('FIT_DUMP'):   # experiments: per-fight held-out predictions (train-fit), keyed by fight
    pp=1/(1+np.exp(-k2*x)); json.dump(dict(keys=[f"{r['d']}|{r['a']}|{r['b']}" for r in rows],p=pp.tolist(),y=y.tolist(),te=te.tolist()),open(os.environ['FIT_DUMP'],'w'))
bs=[float(np.mean(diff[rng.integers(0,len(idx),len(idx))])) for _ in range(2000)]
out['test_logloss_diff']=dict(mean=round(float(diff.mean()),4),ci95=[round(float(np.percentile(bs,2.5)),4),round(float(np.percentile(bs,97.5)),4)])
# production = the validated train fit refined on all fights, starting from it (a fresh multi-start all-data fit was unstable:
# settings jumped between equally good corners, which reshuffled the displayed ratings)
wsA,wtA,_,stA=fit(al,starts=0,init=(ws,wt,st)); xA,kA=metrics(wsA,wtA,stA,al)
out['production']=dict(skill=dict(zip(KS,wsA.round(3).tolist())),blend=dict(zip(('RES','SKILL','RANK'),wtA.round(3).tolist())),settings=rd(stA),k=round(kA,3),all=score(xA,kA,al))
# display scale: an affine map of the overall (a + b*overall) changes no prediction (the win-probability slope absorbs it); it is
# set so the new overall has the same mean/spread as before across these fights, so the 1-10 numbers keep reading the same
def raw(ws,wt,st): return np.r_[ov(A,ws,wt,st),ov(B,ws,wt,st)]
rp=raw(cur_ws,cur_wt,cur_st); rn=raw(wsA,wtA,stA); bD=float(rp.std()/rn.std()); aD=float(rp.mean()-bD*rn.mean())
out['production']['display']=[round(aD,4),round(bD,4)]
# gate: must beat the hand-set baseline on held-out fights, and must not be worse than the last accepted refit's held-out score
last=(PREV.get('train_fit') or {}).get('test',{}).get('logloss') if PREV.get('accepted') else None
out['last_accepted_test_logloss']=last
out['accepted']=bool(out['train_fit']['test']['logloss']<out['previous']['test']['logloss'] and (last is None or out['train_fit']['test']['logloss']<=last+0.002))
if not out['accepted'] and PREV.get('accepted'):   # keep the last accepted fit in production
    out['rejected_fit']=dict(train_fit=out['train_fit'],production=out['production']); out['train_fit']=PREV['train_fit']; out['production']=PREV['production']; out['accepted']=True; out['kept_previous']=PREV.get('fitted')
json.dump(out,open(HERE+'/weights_fit.json','w'),indent=1)
print(json.dumps(out,indent=1))
if out['accepted']:   # refit the win-probability slope on the displayed overall with the new weights + settings
    R.W.update(out['production']['skill']); R.W2.update(out['production']['blend'])
    if out['production'].get('settings'): R.apply_settings(out['production']['settings'])
    if out['production'].get('display'): R.DISP[:]=out['production']['display']
    import fit_overall as FO; f=FO.fit(force=True); print('win-prob fit:',{k:f[k] for k in ('k','n','logloss','accuracy')},'holdout',f['holdout'])
