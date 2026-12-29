"""Pipeline step (run.py, after build_app_data.py, before picks.py): r50 market-free stats model for every upcoming bout.
Writes into app-data.json per bout:
  p50       = r50 stats model P(fighter a) in % (model/stats50.py; None if either side is a UFC debutant)  -> flagr50 pick input
  p50_debut = same r50 model P(fighter a) in % for bouts with a UFC debutant (Dec 28, 2026): DISPLAY ONLY (toolkit 's' + 'sd'), never read by picks.
              Scored in a separate stats50 call with the same training cutoff, so the p50 values of all other bouts stay exactly as before.
  est/estx  = shown stats estimate = display blend of p50 + old gap+age+Sherdog estimate + hittability (model/flagr50.json 'display')
  est_old/estx_old/estf_old = previous estimates (old shown estimate; gap+age = flagb5h shadow + frozen FLIP43 shadow rule input)
and top-level 'stats50' (version, training size, last result used). Never sees odds. On any failure the old estimates stay and
picks.py falls back to flagb5h for bouts without p50 (the failure is reported by run.py and the health check)."""
import os,sys,json,math,datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE+'/model')
AD=HERE+'/app-data.json'
D=json.load(open(AD)); F=D['fighters']
import stats50 as S5, hittability as HIT
FR=json.load(open(HERE+'/model/flagr50.json')); DW=FR['display']
lg=lambda p:math.log(min(max(p,1e-4),1-1e-4)/(1-min(max(p,1e-4),1-1e-4))); sg=lambda x:1/(1+math.exp(-x))
def five_of(e,b):
    if (b.get('rl') or 0)>=3.5 or 'title' in str(b.get('wc','')).lower(): return 1
    t=e.get('title','').split(':')[-1].lower(); sur=lambda n:str(n).split()[-1].lower() if n else '#'
    head=[x for x in e['bouts'] if sur(x.get('a')) in t and sur(x.get('b')) in t]
    h=head[0] if head else (e['bouts'][0] if e['bouts'] else None)
    return int(h is b)
today=dt.date.today().isoformat(); todo=[]; ref=[]; DEB=[]
for e in D['events']:
    if e['iso']<today: continue
    for b in e['bouts']:
        fa,fb=F.get(b.get('sa')) or {},F.get(b.get('sb')) or {}
        for k in ('est','estx','estf'):
            if k in b and k+'_old' not in b: b[k+'_old']=b[k]
        b['p50']=None; b.pop('p50_debut',None)
        if not (fa.get('mirror') and fb.get('mirror')):   # UFC debutant side: outside the validated range -> no p50 (flagb5h fallback)
            if all(f.get('mirror') or (f and not f.get('ufc')) for f in (fa,fb)): DEB.append((e,b,fa,fb))   # a side with UFC fights but no UFCStats match = name mismatch, not a debut
            continue
        todo.append(dict(a=fa['mirror'],b=fb['mirror'],date=e['iso'],wc=b.get('wc'),five=five_of(e,b),dob_a=fa.get('dob'),dob_b=fb.get('dob'),
                         reach_a=fa.get('reach'),reach_b=fb.get('reach'),height_a=fa.get('ht'),height_b=fb.get('ht'),stance_a=fa.get('stance'),stance_b=fb.get('stance')))
        ref.append((e,b,fa,fb))
P,info=S5.score(todo,app_data=D,return_info=True)
n=0
for (e,b,fa,fb),p in zip(ref,P):
    if p is None: continue
    b['p50']=round(100*p,1); n+=1
    q_old=b.get('estx_old')
    try: hd=float(HIT.diff(fa['mirror'],fb['mirror'],dt.date.fromisoformat(e['iso']),b.get('wc')))
    except Exception: hd=0.0
    if q_old is not None:
        x=sg(DW['w_p50']*lg(p)+DW['w_sd']*lg(q_old/100)+DW['w_hit']*hd)
        b['est']=round(100*x); b['estx']=round(100*x,1)
D['stats50']=dict(version=info.get('version'),n_train=info.get('n_train'),last_result=info.get('last_bout'),scored=n,at=dt.datetime.now().astimezone().isoformat(timespec='seconds'),
                  display=dict(w_p50=DW['w_p50'],w_sd=DW['w_sd'],w_hit=DW['w_hit']))
nd=0
if DEB:   # debut bouts: same r50 model, display only (stored as p50_debut, never p50 / est / a pick input)
    try:
        import pandas as pd, numpy as np
        nm=lambda f,bb,k:(f.get('mirror') or f.get('name') or bb[k])
        dtodo=[]
        for e,b,fa,fb in DEB:
            dtodo.append(dict(a=nm(fa,b,'a'),b=nm(fb,b,'b'),date=e['iso'],wc=b.get('wc'),five=five_of(e,b),dob_a=fa.get('dob'),dob_b=fb.get('dob'),
                              reach_a=fa.get('reach'),reach_b=fb.get('reach'),height_a=fa.get('ht'),height_b=fb.get('ht'),stance_a=fa.get('stance'),stance_b=fb.get('stance')))
        # debutants enter under their own name: no UFC history -> debut-level Elo; DOB/stance from the UFCStats tale of the tape when listed
        first=min(dt.date.fromisoformat(str(x['date'])[:10]) for x in todo+dtodo)   # same training cutoff as the p50 call above
        M=S5.Model(dtodo,app_data=D); up=M.B.up.values; idx=np.where(~np.isnan(up))[0]
        PD,_=M.fit_predict((M.B.date<pd.Timestamp(first)).values,idx); out=[None]*len(dtodo)
        for j,pp in zip(idx,PD): out[int(up[j])]=float(pp)
        for (e,b,fa,fb),p in zip(DEB,out):
            if p is None: continue
            b['p50_debut']=round(100*p,1); nd+=1
    except Exception as ex:
        print('stats50 debut display scoring failed (debut bouts show no stats number):',repr(ex))
D['stats50']['scored_debut']=nd
json.dump(D,open(AD,'w'),default=str,ensure_ascii=False)
print(f"stats50: scored {n}/{len(todo)} bouts with both fighters in UFCStats, plus {nd} debut bouts stored as p50_debut for display only (trained on {info.get('n_train')} bouts to {info.get('last_bout')})")
