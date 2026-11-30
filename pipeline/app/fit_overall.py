"""Point-in-time OVERALL rating for every UFC fight 2018+ and a logistic fit of P(win) on the overall gap.
Historical UFC rankings are not in the data, so the ranking part uses a proxy built only from information before each
fight: champion = winner of the most recent title bout in that weight class (vacated if they leave the class or are idle
2+ years); #1-#15 = pre-fight Elo order among fighters whose latest fight was in that class within the last 2 years;
others unranked (implied rank = min(7.2, PERF), as in the app). Pro-record prior unknown historically -> 5.5."""
import os, ratings as R, areas as AR, csv, datetime as dt, math, json, collections, random, re, sys, time
DR=R.DR; E=R.E(); M=R.ROOT+'sources/featherweight/ufcstats-mirror/'
_FE=None
def _age(nm,d):   # age at the fight, from the UFCStats date of birth (point-in-time by construction)
    global _FE
    if _FE is None:
        sys.path.insert(0,HERE+'/model'); import v05_features as _f; _FE=_f
    try: a=_FE.vec(nm,d).get('age'); return None if a is None else round(a,2)
    except Exception: return None
def build_components():
    EVD={r['EVENT'].strip():dt.datetime.strptime(r['DATE'].strip(),'%B %d, %Y').date() for r in csv.DictReader(open(M+'ufc_event_details.csv'))}
    def wcn(w):
        w=w.replace('UFC ','').replace('Interim ','').replace(' Title','').replace(' Bout','').strip(); return w
    WC={}
    for r in csv.DictReader(open(M+'ufc_fight_results.csv')):
        d=EVD.get(r['EVENT'].strip());
        if not d: continue
        ns=[DR.resolve(n.strip()) or n.strip() for n in r['BOUT'].split(' vs. ')]
        WC[(d,frozenset(ns))]=(wcn(r['WEIGHTCLASS']),'Title' in r['WEIGHTCLASS'])
    def wc_of(d,a,b):
        x=WC.get((d,frozenset((a,b))))
        if x: return x
        for k in ((d,frozenset((a,b))),):pass
        return None
    # chronological pass (same updates as elo.Elo) with the rank proxy at each fight
    EL=R.EL; P=EL.P
    Rr={}; N={}; L={}; lastc={}; champ={}; RANKP={}
    def ranklist(W,d):
        key=(W,d)
        if key in RANKP: return RANKP[key]
        ch=champ.get(W)
        if ch and (lastc.get(ch)!=W or (d-L[ch]).days>730): champ.pop(W); ch=None
        cand=sorted(((EL.decay(Rr[n],L[n],d),n) for n in Rr if lastc.get(n)==W and (d-L[n]).days<=730 and n!=ch),reverse=True)
        RANKP[key]=(ch,{n:i+1 for i,(_,n) in enumerate(cand[:15])}); return RANKP[key]
    rows=[]; t0=time.time()
    for d,a,b,S,meth in EL.bouts():
        ra=EL.decay(Rr.get(a,P['DEBUT']),L.get(a),d); rb=EL.decay(Rr.get(b,P['DEBUT']),L.get(b),d)
        x=WC.get((d,frozenset((a,b))))
        W,title=x if x else (lastc.get(a) or lastc.get(b),False)
        if S is None:
            Rr[a]=ra;Rr[b]=rb;L[a]=L[b]=d
            if x: lastc[a]=lastc[b]=W
            continue
        na,nb=N.get(a,0),N.get(b,0)
        if d>=dt.date(2018,1,1) and S!=.5 and na>=1 and nb>=1 and W:
            ch,rk=ranklist(W,d); comp=[]
            for nm,r_,n in ((a,ra,na),(b,rb,nb)):
                q,pk=R.resume(nm,d); el=r_+R.V3['PEAK']*(pk-r_) if (pk is not None and pk>r_) else r_
                m=AR.model(d).score(nm); SUB=None
                if m: G=dict(m['g']); sk=sum(R.W[k]*G[k] for k in R.W); SUB={k:[v for _,v in x] for k,x in m['sub'].items()}
                else:
                    ar,_,_=R.data_areas(nm,d)
                    if ar is None: comp=None;break
                    Sx=R.sos(nm,d); sk,G=R.groups({k:R.adj_area(v,Sx) for k,v in ar.items()})
                    if sk is None: comp=None;break
                lab='Champion' if nm==ch else ('#%d'%rk[nm] if nm in rk else None)
                comp.append(dict(R=R.res10(el),sk=sk,g=G,n=n,lab=lab,bn=R.bonus10(q)*min(1,(n+1)/5),age=_age(nm,d),e=round(r_,2),pk=None if pk is None else round(pk,2),q=round(q,4),w=[[round(o_,1),round(y_,3)] for o_,y_ in R.resume_wins(nm,d)],sub=SUB))
            if comp: rows.append(dict(d=str(d),a=a,b=b,y=1 if S==1 else 0,A=comp[0],B=comp[1]))
        Rr[a],Rr[b]=EL.update(ra,rb,S,meth,na,nb); N[a]=na+1; N[b]=nb+1; L[a]=L[b]=d
        if x:
            lastc[a]=lastc[b]=W
            if title and S in (0,1): champ[W]=a if S==1 else b
        else: lastc.setdefault(a,W); lastc.setdefault(b,W)
    print('rows',len(rows),round(time.time()-t0),'s',file=sys.stderr)
    json.dump(rows,open(CF,'w') if '--to' not in sys.argv else open(sys.argv[sys.argv.index('--to')+1],'w'))
    T=dt.date(2026,11,11); prox={}
    for W in set(lastc.values()):
        ch,rk=ranklist(W,T)
        if ch: prox[ch]='Champion'
        for n,i in rk.items(): prox[n]='#%d'%i
    json.dump(prox,open(HERE+'/rank_proxy_now.json','w'))
    return rows

HERE=os.path.dirname(os.path.abspath(__file__)); CF=HERE+'/winprob_hist_components.json'; FP=HERE+'/winprob_fit.json'
def ov_hist(c):
    """Displayed overall (1 dp) from point-in-time components, with the same functions the app uses (pro prior unknown -> 5.5)."""
    ur=c['lab'] is None
    sk=sum(R.W[k]*c['g'][k] for k in R.W) if c.get('g') else c['sk']   # skill composite with the current (fitted) weights
    if 'e' in c:   # recompute results part + bonus with the current (fitted) settings
        e,pk=c['e'],c['pk']; el=e+R.V3['PEAK']*(pk-e) if (pk is not None and pk>e) else e
        c=dict(c,R=R.res10(el),bn=R.bonus10(c['q'])*min(1,(c['n']+1)/5))
    pf=R.overall2(c['R'],sk,None,c['n'])
    rk=min(R.UNRANKED_CAP,pf) if ur else R.rank10(c['lab'])
    ov=R.overall2(c['R'],sk,None if ur else rk,c['n'],unranked=ur)
    return round(min(9.8,R.stretch(R.DISP[0]+R.DISP[1]*(ov+c['bn']))),1)
sig=lambda z:1/(1+math.exp(-z))
def agegap(a,b): return (a-b) if (a is not None and b is not None) else 0.0
def winp(ova,ovb,age_a,age_b,F):
    """Pairwise stats estimate: overall-rating gap + age gap (b_age per year, fitted; 0 if it did not pass the held-out check)."""
    return sig(F['k']*(ova-ovb)+F.get('b_age',0.0)*agegap(age_a,age_b))
def row_p(r,F): return winp(ov_hist(r['A']),ov_hist(r['B']),r['A'].get('age'),r['B'].get('age'),F)
def _fit2(xy):   # (gap, agegap, y) -> k, b by max likelihood
    import numpy as np
    from scipy.optimize import minimize
    X=np.array([[g,a] for g,a,_ in xy]); Y=np.array([y for _,_,y in xy])
    f=lambda b:float(np.mean(np.logaddexp(0,-(X@b))*Y+np.logaddexp(0,X@b)*(1-Y)))
    return minimize(f,[0.5,0.0],method='L-BFGS-B').x
def _met2(xy,k,b):
    n=len(xy); P=[(sig(k*g+b*a),y) for g,a,y in xy]; dec=[(p,y) for p,y in P if p!=.5]
    return dict(logloss=round(sum(-math.log(max(1e-12,p if y else 1-p)) for p,y in P)/n,4),brier=round(sum((p-y)**2 for p,y in P)/n,4),
                accuracy=round(sum((p>.5)==bool(y) for p,y in dec)/len(dec),3),n=n)
def _fitk(xy): return min((sum(-math.log(max(1e-12,sig(k*x) if y else 1-sig(k*x))) for x,y in xy),k) for k in [i/100 for i in range(1,400)])[1]
def _met(xy,k):
    n=len(xy); dec=[(x,y) for x,y in xy if x!=0]; bins=[]
    for lo in (.5,.6,.7,.8,.9):
        sl=[(sig(k*abs(x)),(x>0)==bool(y)) for x,y in dec if lo<=sig(k*abs(x))<lo+.1]
        if sl: bins.append([lo,round(sum(p for p,_ in sl)/len(sl),3),round(sum(w for _,w in sl)/len(sl),3),len(sl)])
    return dict(k=k,n=n,logloss=round(sum(-math.log(max(1e-12,sig(k*x) if y else 1-sig(k*x))) for x,y in xy)/n,4),
                brier=round(sum((sig(k*x)-y)**2 for x,y in xy)/n,4),accuracy=round(sum((x>0)==bool(y) for x,y in dec)/len(dec),3),ties=n-len(dec),calibration=bins)
def fit(force=False):
    if os.path.exists(FP) and not force:
        j=json.load(open(FP))
        if j.get('version')==5: return j
    rows=json.load(open(CF)) if os.path.exists(CF) else build_components()
    xy=[(ov_hist(r['A'])-ov_hist(r['B']),r['y']) for r in rows]
    k=_fitk(xy); out=_met(xy,k)
    tr=[(x,y) for (x,y),r in zip(xy,rows) if r['d']<'2022']; te=[(x,y) for (x,y),r in zip(xy,rows) if r['d']>='2022']
    kt=_fitk(tr); ho=_met(te,kt)
    # age term (Nov 30, 2026: tested with well-rounded, style-matchup and elite-win terms; only age passed): fit on train,
    # kept only if it beats the overall-gap-only estimate on held-out 2022+ fights
    xya=[(ov_hist(r['A'])-ov_hist(r['B']),agegap(r['A'].get('age'),r['B'].get('age')),r['y']) for r in rows]
    tra=[v for v,r in zip(xya,rows) if r['d']<'2022']; tea=[v for v,r in zip(xya,rows) if r['d']>='2022']
    k2t,b2t=_fit2(tra); ho2=_met2(tea,k2t,b2t); ho2.update(k=round(float(k2t),3),b_age=round(float(b2t),4),train=_met2(tra,k2t,b2t))
    age_ok=ho2['logloss']<ho['logloss'] and ho2['brier']<=ho['brier']+0.0005
    k2,b2=_fit2(xya)
    if age_ok: out.update(k=round(float(k2),3),b_age=round(float(b2),4),**{kk:vv for kk,vv in _met2(xya,k2,b2).items() if kk!='n'})
    out.update(age_holdout=ho2,age_accepted=bool(age_ok))
    out.update(version=5,skill_weights=dict(R.W),coinflip_logloss=round(math.log(2),4),range='2018-01-01..'+max(r['d'] for r in rows),
               holdout=dict(train='2018-2021',test='2022+',k=kt,n=ho['n'],logloss=ho['logloss'],brier=ho['brier'],accuracy=ho['accuracy']),
               weights=dict(R.W2),shrink_d=R.SHRINK_D,settings=R.settings_now(),
               note='P(A) = 1/(1+exp(-(k*(overall_A - overall_B) + b_age*(age_A - age_B)))) on the displayed overall rating (1 dp), each computed before the fight; ranking part uses a point-in-time proxy (title-bout champion + Elo order in class)')
    try:
        wf=json.load(open(HERE+'/weights_fit.json'))
        if wf.get('accepted'): out['wfit']=dict(n_all=wf['n_all'],n_test=wf['n_test'],test=wf['train_fit']['test'],prev_test=wf['previous']['test'],fitted=wf['fitted'])
    except Exception: pass
    json.dump(out,open(FP,'w'),indent=1); return out
if __name__=='__main__':
    import sys as _s
    if '--rebuild' in _s.argv: build_components()
    print(json.dumps(fit(force=True),indent=1))

# ---- Sherdog pre-UFC record term (r11, Nov 30, 2026; tdizzy). Stays market-free. ----
# term = sum_k c_k * (g_a,k * w(n_a) - g_b,k * w(n_b)), w(n) = 1/(1+n UFC fights before the bout), g = feature - train mean, 0 if no verified Sherdog record.
# Features from non-UFC pro fights before the bout: wp=(W+2)/(W+L+4), fin=(finish wins+1)/(W+2), n=log1p(W+L), top=log1p(wins in top promotions incl. Contender Series), streak=log1p(current win streak).
# Coefficients fitted (offset = live gap+age model) in /workspace/ufc-exp/r11/fit_sd.py; held-out: 2022-23 log loss -0.0043, 2024+ -0.0050 (pre-2022 fit); newcomers (1-3 UFC fights) -0.0145.
_SD=None
def lg(p): p=min(max(p,1e-6),1-1e-6); return math.log(p/(1-p))
def _sdload():
    global _SD
    if _SD is None:
        try:
            C=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'model','sherdog_fit.json')))
            P=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'model','sherdog_prior.json')))['fighters']
            _SD=(C,P) if C else (None,{})
        except Exception: _SD=(None,{})
    return _SD
def _sdfeat(fs,d):
    fs=[f for f in (fs or []) if f[0]<d]
    if not fs: return None
    W=sum(f[1]=='w' for f in fs); L=sum(f[1]=='l' for f in fs); fin=sum(f[1]=='w' and f[2] for f in fs); top=sum(f[1]=='w' and f[3] for f in fs); st=0
    for f in sorted(fs,reverse=True):
        if f[1]=='w': st+=1
        else: break
    return dict(wp=(W+2)/(W+L+4),fin=(fin+1)/(W+2),n=math.log1p(W+L),top=math.log1p(top),streak=math.log1p(st))
def sd_term(sa,sb,na,nb,d):
    C,P=_sdload()
    if not C: return 0.0
    out=0.0
    for slug,n,sg in ((sa,na,1),(sb,nb,-1)):
        r=P.get(slug) if slug else None; ft=_sdfeat(r['pro'],d) if r else None
        if ft is None: continue
        w=1/(1+(n or 0))
        out+=sg*w*sum(c*(ft[k]-C['mu'][k]) for k,c in zip(C['cols'],C['coef']))
    return out
