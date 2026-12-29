"""Model picks, frozen before each fight and graded after it - fully automatic (no AI step), run by run.py after build_app_data.py.
* Every upcoming bout with a betting market gets a pick (pick of record = model/LIVE.json mode: flagr50 from Dec 2, 2026 = market + r50
  market-free stats model p50 (model/stats50.py via stats50_step.py) + fitted flag/5-round/hittability terms; flagb5h logged as the shadow
  and used as the per-bout fallback when p50 is missing) (model/v05_model.py) on each run.
* Freeze: once the card's first fight is <=24h away the pick is locked with a timestamp (frozen_how='24h'). A bout first seen
  inside the 24h window is locked at its first scoring. If a card starts without a locked pick, the last pick computed before the
  start is locked (frozen_how='last-run'). Locked picks never change.
* Grading: from UFC.com results (recent event pages), falling back to the fighters' fight lists. Draws / no contests / bouts
  that never happened (no result 3+ days after the card) are void and never counted.
* Track record = only locked picks on cards from START (Dec 5, 2026) on, graded after the fact. Nothing earlier, no backfill.
* Flag (Nov 30, 2026): market favourite that the odds-free stats estimate backs by >=5 pts more than the no-vig line; computed with the
  pick, so it refreshes with each odds run and locks with the pick. Shadows logged in 'shadow' (model/flag_shadow.json): blend70, variant (b), refit blend, and flagb5 (the pre-trial pick of record).
* v0.4.4 'disagrees' tag (Dec 6, 2026, tdizzy pt527u; display + tracking only, picks of record unchanged): while a card has not started, every picked bout also gets
  what v0.4.4 would pick (model/v044_flag.py): the analyst's real card result if v044_analyst.json has one, else both fighters' analyst 1-10 profile tables, else
  a prebuild table (est.) if either fighter's latest table is auto-built, else (non-debut bouts) the data-ratings estimate '(est.)'. Real only when both tables are hand-scored. Stored in the pick as 'v44' (side, conf, src, dis); the app shows a tag only when it differs from the pick.
  Graded with the pick; record['v44'] / record['flag'] keep the disagree / stats-flag W-L next to the market's expected wins.
* Model toolkit (Dec 8, 2026, tdizzy pt553u; display only): every bout also gets bout['tk'] (toolkit.py): market / picks / v0.4.4 / stats %, the agree-disagree
  pattern and its PAST record (toolkit_history.json: 2024+ backtest + live to Dec 5, plus newer graded live fights from this file), top table-row edges, injuries, habits.
* tdizzy's own picks (my_picks.json, written by backtest/tools/log_my_pick.py and committed before the card): graded here with find_result like the model picks and
  tallied beside picks model / v0.4.4 / stats / market on the same fights -> record['mine'] (shown in the app's track-record panel only once one exists).
* Late-news flags: replacement / withdrawn bouts (diff against card_state.json), reported missed weight / withdrawal headlines
  from the news feeds the pipeline already fetches, and line moves of 8+ points of no-vig implied probability since open.
* Scenario pick (Dec 28, 2026, tdizzy pt629u; display + tracking only): scenario.py adds 4.4.4 (tk['c4']) and the 8-row checklist pick (tk['sc'])
  to every upcoming bout and stores the pre-fight record in picks.json['scenario'].
Writes picks.json (committed history) + card_state.json, and annotates app-data.json (bout 'pick'/'alerts', event 'gone',
top-level 'record'). Usage: picks.py [--due]  (--due: exit 10 if a pick needs locking now, else 0; used by odds-only runs)."""
import os,sys,json,re,math,datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE); sys.path.insert(0,HERE+'/model')
PF=HERE+'/picks.json'; CS=HERE+'/card_state.json'; AD=HERE+'/app-data.json'
START='2026-12-05'; LOCK_H=24; MOVE_PTS=8.0
BACKTEST='Backtest (held-out fights Jan 2024 - Nov 2026, n=971, not live): model flagr50 (live from Dec 2, 2026) picked 71.2% of winners (log loss 0.5734) vs previous flagb5h 70.8% (0.5784); the betting favourite won 70.2%.'
NOW=dt.datetime.fromtimestamp(int(os.environ['PICKS_NOW'])).astimezone() if os.environ.get('PICKS_NOW') else dt.datetime.now().astimezone();   # PICKS_NOW: tests only
NT=int(NOW.timestamp()); TODAY=NOW.date().isoformat()
def load(p,d):
    try: return json.load(open(p))
    except Exception: return d
def norm(s):
    import unicodedata
    s=unicodedata.normalize('NFKD',str(s or '')).encode('ascii','ignore').decode().lower()
    return ' '.join(t for t in re.sub(r'[^a-z ]',' ',s).split() if t not in ('jr','sr','ii','iii'))
def fk(b,side): return norm(b[side])   # keyed by name: UFC.com slugs sometimes appear / change on a card page
def pair(b): x=sorted([fk(b,'a'),fk(b,'b')]); return x[0]+'|'+x[1]
def same(a,b):
    a,b=norm(a),norm(b)
    if a==b: return True
    A,B=a.split(),b.split()
    return bool(A and B and A[-1]==B[-1] and A[0][:3]==B[0][:3])
def imp(o):
    if o in (None,0,''): return None
    o=float(o); return 100/(o+100) if o>0 else -o/(-o+100)
D=load(AD,None); ST=load(PF,{'version':1,'start':START,'picks':{}}); P=ST['picks']
def due():
    for e in D['events']:
        ts=e.get('ts')
        if not ts or NT>=ts: 
            if ts and any(v.get('ev_ts')==ts and not v.get('frozen_at') for v in P.values()): return True
            continue
        if ts-NT<=LOCK_H*3600:
            for b in e['bouts']:
                v=P.get(e['iso']+'|'+pair(b))
                if not (v and v.get('frozen_at')) and ((b.get('odds') or [None]*10)[9] is not None or b.get('mkt') is not None): return True
    return False
if '--due' in sys.argv: sys.exit(10 if due() else 0)
import v05_model as VM
F=D['fighters']
FLAG_PTS=5.0   # flag: the market favourite that the odds-free stats estimate (flagr50: r50 p50; fallback/flagb5h: gap+age) backs by >= 5 pts more than the no-vig market
SH=load(HERE+'/model/flag_shadow.json',None)   # shadow-only variant (b) + plain refit blend (never the pick of record)
def flag_of(est_a,pm_a):
    """est_a, pm_a in % for fighter a. Returns ('a'|'b'|None, gap pts). The stats model never sees odds; this only compares after."""
    if est_a is None or pm_a is None or pm_a==50: return None,None
    fav='a' if pm_a>50 else 'b'; g=(est_a-pm_a) if fav=='a' else (pm_a-est_a)
    return (fav if g>=FLAG_PTS else None),round(g,1)
ROUNDS_OVR=load(HERE+'/rounds_override.json',{})   # optional manual correction {"<iso>|<name a>|<name b>": 5 or 3}; never needed for the normal flow
def headliner_of(e,b):
    t=e.get('title','').split(':')[-1].lower(); sur=lambda n:str(n).split()[-1].lower() if n else '#'
    head=[x for x in e['bouts'] if sur(x.get('a')) in t and sur(x.get('b')) in t]
    h=head[0] if head else (e['bouts'][0] if e['bouts'] else None)
    return h is b
def rounds_of(e,b):
    """Scheduled 5 rounds (1) or not (0), plus where that came from. The 5-round term (r9) was fitted on the real scheduled format (UFCStats '5 Rnd'),
    so live uses the real schedule when a public source shows it, in this order:
      1. rounds_override.json (manual, normally empty)
      2. BestFightOdds totals: an 'Over/Under 3.5 or 4.5 rounds' line only exists on 5-round bouts (b['rl'] >= 3.5, from refresh_odds.py; every run)
      3. remembered from an earlier run (picks.json 'rounds': once a bout was seen as 5 rounds it stays 5 even if the totals are pulled)
      4. fallback heuristic: 'Title' in the weight class, or the headliner (bout whose surnames are in the event title; else the first listed bout)
      5. else 3. Non-title 5-round co-mains are only caught by 2 or 3, which is why rounds are looked up each run."""
    k=e['iso']+'|'+pair(b); RM=ST.setdefault('rounds',{})
    ov=ROUNDS_OVR.get(k)
    if ov in (3,5): return int(ov==5),'override'
    rl=b.get('rl')
    if rl and rl>=3.5:
        RM[k]=dict(five=1,src=f'bfo-total-{rl:g}',seen=TODAY); return 1,f'bfo-total-{rl:g}'
    if RM.get(k,{}).get('five')==1: return 1,RM[k]['src']+' (remembered)'
    if 'title' in str(b.get('wc','')).lower(): return 1,'title'
    if headliner_of(e,b): return 1,'main-event'
    return 0,'default-3'
def five_of(e,b): return rounds_of(e,b)[0]
def shadow(pm_a,z,est_a,r):
    """Comparison shadows (never the pick of record): b70 = old blend70; rb = plain refit blend (no flag term); vb = flagb formula
    with the fixed study fit (model/flag_shadow.json); flagb5 = pre-trial pick of record (no e_hit). Pick of record = r['p_a'] (LIVE.json mode)."""
    out=dict(b70=r.get('p_blend70'),flagb5=r.get('p_flagb5'),flagb5h=r.get('p_flagb5h'),hit_d=r.get('hit_d'))
    if not SH or z is None or pm_a in (None,0,100): return out
    if est_a is None: return out
    lg=lambda p:math.log(p/(1-p)); sg=lambda x:1/(1+math.exp(-x)); m=lg(pm_a/100)
    fav_a=pm_a>=50; g=(est_a-pm_a)/100 if fav_a else (pm_a-est_a)/100; sgn=1 if fav_a else -1
    V,B=SH['vb'],SH['refit_blend']
    out.update(vb=round(sg(V['a']*m+V['b']*z+V['c']*max(0.0,g)*sgn),4),rb=round(sg(B['a']*m+B['b']*z),4))
    return out
def age_at(s,d):
    f=F.get(s) or {}
    try: b=dt.date.fromisoformat(f['dob']); return (d-b).days/365.25
    except Exception: pass
    try: return float(f.get('age'))
    except Exception: return None
# ---------------- 1. score + lock ----------------
nscored=nlocked=0
for e in D['events']:
    ts=e.get('ts'); d=dt.date.fromisoformat(e['iso'])
    if not ts: continue
    keys=set()
    for b in e['bouts']:
        k=e['iso']+'|'+pair(b); keys.add(k); v=P.get(k)
        if v and v.get('frozen_at'): continue
        if NT>=ts: continue   # card started: never (re)score after the start
        od=b.get('odds') or [None]*10
        pm=od[9] if len(od)>9 and od[9] is not None else b.get('mkt')
        if pm is None: continue   # no market yet -> no pick (the blend needs the market)
        fa,fb=F.get(b.get('sa')) or {},F.get(b.get('sb')) or {}
        est_g=b.get('estf_old',b.get('estf',b.get('estx',b.get('est'))))   # old gap+age estimate (flagb5h flag input; frozen FLIP43 shadow rule)
        p50=b.get('p50')   # r50 market-free stats model P(a) %, from stats50_step.py (None for a UFC debutant side or if that step failed)
        try:
            r=VM.score(fa.get('mirror'),fb.get('mirror'),d,b['wc'],pm/100,age_at(b.get('sa'),d),age_at(b.get('sb'),d),est_a=est_g,five=rounds_of(e,b)[0],p50=p50)
        except Exception as ex:
            print('score failed',b['a'],b['b'],repr(ex)); continue
        if not r: continue
        est_a=p50 if r.get('used')=='flagr50' else est_g; fl,gap=flag_of(est_a,pm)   # flag input = the estimate the pick-of-record formula uses
        v=dict(ev=e['title'],ev_iso=e['iso'],ev_ts=ts,a=b['a'],b=b['b'],sa=b.get('sa'),sb=b.get('sb'),side=r['side'],pick=b[r['side']],conf=r['conf'],
               p_a=r['p_a'],mkt_a=round(pm,1),guards=r['guards'],model=r['weights'],computed_at=NOW.isoformat(timespec='seconds'),result=None,
               est_a=est_a,flag=fl,flag_gap=gap,z=r.get('z50') if r.get('used')=='flagr50' else r.get('z'),five=rounds_of(e,b)[0],five_src=rounds_of(e,b)[1],shadow=shadow(pm,r.get('z'),est_g,r),
               used=r.get('used'),p50=p50,est_gapage=est_g,z_v05=r.get('z'),est_sd=b.get('estx_old'),hit_d=r.get('hit_d'))
        if ts-NT<=LOCK_H*3600: v.update(frozen_at=v['computed_at'],frozen_how='24h'); nlocked+=1
        P[k]=v; nscored+=1
    for k in [k for k,v in P.items() if v.get('ev_ts')==ts and not v.get('frozen_at') and k not in keys and NT<ts]: P.pop(k)   # bout left the card before lock
for k,v in P.items():   # card started without a lock -> lock the last pre-start pick
    if not v.get('frozen_at') and v.get('ev_ts') and NT>=v['ev_ts'] and v.get('computed_at') and dt.datetime.fromisoformat(v['computed_at']).timestamp()<v['ev_ts']:
        v.update(frozen_at=v['computed_at'],frozen_how='last-run'); nlocked+=1
# ---------------- 1b. v0.4.4 "disagrees" tag (display + tracking only; never touches side/conf/lock) ----------------
import v044_flag as VF
FLG=VF.Flag(HERE+'/v044_analyst.json'); n44=0
import v044_auto as VA
OVR=VA.load_overrides(); AUTO_T={}; AUTO_SKIP=[]; n44a=n44i=0
try: AUTO_OK=VA.selftest()   # guard: if the mapping file or the vendored maths drift, show no auto numbers rather than wrong ones
except Exception as ex: AUTO_OK=False; AUTO_SKIP.append('auto v0.4.4 self-check failed, no auto numbers this run: '+repr(ex)[:200])
def ko_last(f):
    l=(f or {}).get('last6') or []
    return int(bool(l) and l[0][2]=='L' and str(l[0][3]).upper().startswith('KO'))
for e in D['events']:
    ts=e.get('ts')
    if not ts or NT>=ts: continue   # frozen once the card starts
    d=dt.date.fromisoformat(e['iso'])
    for b in e['bouts']:
        k=e['iso']+'|'+pair(b); v=P.get(k)
        if not v or not v.get('side') or v.get('mkt_a') is None: continue
        try:
            fa,fb=F.get(b.get('sa')) or {},F.get(b.get('sb')) or {}
            args=(e['iso'],b['a'],b['b'],b.get('sa'),b.get('sb'),v['mkt_a']/100,v.get('five'),ko_last(fa),ko_last(fb),fa.get('ufc'),fb.get('ufc'))
            args=args[:-2]+tuple(99 if x is None else x for x in args[-2:])
            r=FLG.compute(*args)   # analyst output first: real card result > hand-scored tables > prebuild (est.) tables
            v.pop('v44i',None)
            if r is None and not AUTO_OK: v['v44i']='auto build failed its self-check this run'; n44i+=1
            elif r is None:   # no analyst output -> auto (stats-built) v0.4.4 tables (model/v044_auto.py, Dec 8 2026; replaces the old data-ratings '(est.)' fallback)
                try: ra_=VA.compute(e['iso'],fa.get('mirror'),fb.get('mirror'),v['mkt_a']/100,v.get('five'),OVR)
                except Exception as ex: ra_=dict(insufficient='auto build failed this run',tables=None); AUTO_SKIP.append(f"{b['a']} vs {b['b']}: {ex!r}")
                if ra_ and ra_.get('tables'):
                    for rec in ra_['tables']: AUTO_T.setdefault(e['iso'],{})[VA.nm(rec['name'])]=dict(rec,app_name=b['a'] if rec is ra_['tables'][0] else b['b'])
                if ra_ and ra_.get('insufficient'): v['v44i']=ra_['insufficient']; r=None; n44i+=1
                elif ra_:
                    rv=all(t['reviewed'] for t in ra_['tables'])   # both fighters analyst-reviewed -> a normal analyst table
                    r=dict(side=ra_['side'],conf=ra_['conf'],src='tables' if rv else 'auto',asof=ra_['asof'],rev=[[t['counts']['auto-stats'],t['counts']['analyst'],t['counts']['missing'],int(t['reviewed'])] for t in ra_['tables']]); n44a+=1
        except Exception as ex:
            print('v044 tag failed',b['a'],b['b'],repr(ex)); r=None
        if r: v['v44']=dict(side=r['side'],conf=r['conf'],src=r['src'],dis=bool(r['side']!=v['side']),asof=r.get('asof'),**({'rev':r['rev']} if r.get('rev') else {})); n44+=1
        else: v.pop('v44',None)
# pre-odds v0.4.4 + auto tables for upcoming bouts that have no pick yet (no betting market):
# scored with odds=0 (display-only in toolkit; never stored in picks.json or graded until real odds arrive).
n44po=0
for e in D['events']:
    ts=e.get('ts')
    if not ts or NT>=ts: continue
    for b in e['bouts']:
        k=e['iso']+'|'+pair(b); v=P.get(k)
        if v and v.get('side') and v.get('mkt_a') is not None: continue   # already handled in the odds loop above
        fa,fb=F.get(b.get('sa')) or {},F.get(b.get('sb')) or {}
        r=None
        try:
            args=(e['iso'],b['a'],b['b'],b.get('sa'),b.get('sb'),None,five_of(e,b),ko_last(fa),ko_last(fb),fa.get('ufc'),fb.get('ufc'))
            args=args[:-2]+tuple(99 if x is None else x for x in args[-2:])
            r=FLG.compute(*args)
            if r is None and not AUTO_OK: b['_v44i']='auto build failed its self-check this run'; n44i+=1
            elif r is None:
                try: ra_=VA.compute(e['iso'],fa.get('mirror'),fb.get('mirror'),None,five_of(e,b),OVR)
                except Exception as ex: ra_=dict(insufficient='auto build failed this run',tables=None); AUTO_SKIP.append(f"{b['a']} vs {b['b']}: {ex!r}")
                if ra_ and ra_.get('tables'):
                    for rec in ra_['tables']: AUTO_T.setdefault(e['iso'],{})[VA.nm(rec['name'])]=dict(rec,app_name=b['a'] if rec is ra_['tables'][0] else b['b'])
                if ra_ and ra_.get('insufficient'): b['_v44i']=ra_['insufficient']; r=None; n44i+=1
                elif ra_:
                    rv=all(t['reviewed'] for t in ra_['tables'])
                    r=dict(side=ra_['side'],conf=ra_['conf'],src='tables' if rv else 'auto',asof=ra_['asof'],pre_odds=True); n44a+=1
        except Exception as ex:
            AUTO_SKIP.append(f"{b['a']} vs {b['b']} pre-odds: {ex!r}"); r=None
        if r: b['_v44']=r; n44po+=1
# auto tables file (audit + the analyst's fill-in list): only written when this run built them; a failed run keeps the last good file
if AUTO_T or not AUTO_SKIP:
    _at=dict(generated=NOW.isoformat(timespec='seconds'),note='auto (stats-built) v0.4.4 tables, per-field source tags; overrides: v044_overrides.json (v044_override.py)',
             missing_rows=VA.missing_rows(),cards=AUTO_T)
    _tmp=HERE+'/v044_auto_tables.json.tmp'; json.dump(_at,open(_tmp,'w'),indent=0,ensure_ascii=False); json.load(open(_tmp)); os.replace(_tmp,HERE+'/v044_auto_tables.json')
if AUTO_SKIP: print('auto v0.4.4 skipped (no number shown):',AUTO_SKIP)
os.makedirs(HERE+'/cache',exist_ok=True); json.dump(dict(skipped=AUTO_SKIP,numbered=n44a,insufficient=n44i,selftest=AUTO_OK),open(HERE+'/cache/auto_v044_report.json','w'),indent=1)
print(f'auto v0.4.4: {n44a} bouts numbered ({n44po} pre-odds total), {n44i} insufficient data')
# ---------------- 2. grade ----------------
def find_result(v):
    for r in D.get('results',[]):
        if r['iso']!=v['ev_iso']: continue
        for b in r['bouts']:
            for x,y,flip in ((b['a'],b['b'],False),(b['b'],b['a'],True)):
                if same(x,v['a']) and same(y,v['b']):
                    o=[s.lower() for s in (b['out'][::-1] if flip else b['out'])]
                    if o[0]=='win': return 'a',r['url']
                    if o[1]=='win': return 'b',r['url']
                    if any(t in ('draw','nc','no contest') for t in o): return 'void',r['url']
    for side in ('a','b'):   # fallback: the fighters' own fight lists (UFC.com athlete pages / UFCStats)
        f=F.get(v.get('s'+side)) or {}
        for x in f.get('last6',[]):
            if x[0]==v['ev_iso'] or abs((dt.date.fromisoformat(x[0])-dt.date.fromisoformat(v['ev_iso'])).days)<=1:
                if same(x[1],v['b' if side=='a' else 'a']):
                    if x[2]=='W': return side,'fight list'
                    if x[2]=='L': return ('b' if side=='a' else 'a'),'fight list'
                    return 'void','fight list'
    return None,None
ngraded=0
for k,v in P.items():
    if not v.get('frozen_at') or v.get('result') or NT<v['ev_ts']: continue
    w,src=find_result(v)
    if w=='void': v.update(result='void',graded_at=NOW.isoformat(timespec='seconds'),result_src=src)
    elif w: v.update(winner=w,result='W' if w==v['side'] else 'L',graded_at=NOW.isoformat(timespec='seconds'),result_src=src); ngraded+=1
    elif NT>v['ev_ts']+3*86400: v.update(result='void',graded_at=NOW.isoformat(timespec='seconds'),result_src='no result 3+ days after the card')
# ---------------- 3. record ----------------
cnt=[v for v in P.values() if v.get('result') in ('W','L') and v['ev_iso']>=START and v.get('frozen_at') and dt.datetime.fromisoformat(v['frozen_at']).timestamp()<v['ev_ts']]
def wl(xs): w=sum(1 for v in xs if v['result']=='W'); return [w,len(xs)-w]
def mside(v): return 'a' if v['mkt_a']>50 else 'b' if v['mkt_a']<50 else None
bands=[['50-59%',[v for v in cnt if v['conf']<60]],['60-69%',[v for v in cnt if 60<=v['conf']<70]],['70%+',[v for v in cnt if v['conf']>=70]]]
favw=sum(1 for v in cnt if mside(v) and mside(v)==v['winner']); favn=sum(1 for v in cnt if mside(v))
record=dict(start=START,w=wl(cnt)[0],l=wl(cnt)[1],bands=[[b,*wl(x)] for b,x in bands],
            with_fav=wl([v for v in cnt if mside(v)==v['side']]),vs_fav=wl([v for v in cnt if mside(v) and mside(v)!=v['side']]),fav=[favw,favn-favw],
            last=max([v['graded_at'] for v in cnt],default=None),backtest=BACKTEST,
            pending=sum(1 for v in P.values() if v.get('frozen_at') and not v.get('result')))
def mpct(v,s): return v['mkt_a'] if s=='a' else 100-v['mkt_a']
def tally(xs,pickside,fn=None):
    xs=list(xs); w=sum(1 for v in xs if v['winner']==pickside(v)); fv=[v for v in xs if mside(v)]
    return dict(n=len(xs),w=w,l=len(xs)-w,exp=round(sum(mpct(v,pickside(v)) for v in xs)/100,1),fav=[sum(1 for v in fv if mside(v)==v['winner']),sum(1 for v in fv if mside(v)!=v['winner'])])
dis=[v for v in cnt if (v.get('v44') or {}).get('dis')]
record['v44']=dict(**tally(dis,lambda v:v['v44']['side']),live=wl(dis),est=sum(1 for v in dis if v['v44']['src']=='est'),
                   pending=sum(1 for v in P.values() if v.get('frozen_at') and not v.get('result') and (v.get('v44') or {}).get('dis')))
fl_=[v for v in cnt if v.get('flag') in ('a','b')]
record['flag']=dict(**tally(fl_,lambda v:v['flag']),pending=sum(1 for v in P.values() if v.get('frozen_at') and not v.get('result') and v.get('flag') in ('a','b')))
# Picks model + v0.4.4 flags (Dec 17, 2026, tdizzy pt570u): same counted fights as the picks model, but on every fight where
# v0.4.4 disagrees with the pick (the '0.4.4 disagrees' flag) the v0.4.4 side is used instead. A v0.4.4 lean of exactly 50%
# still names one side, so it counts as a flag and is followed like any other disagreement (e.g. Angela Hill 50% at UFC 335).
# Fights where v0.4.4 agrees, or has no number, keep the picks model's pick.
def plus_side(v): v44=v.get('v44') or {}; return v44['side'] if v44.get('dis') else v['side']
pw=sum(1 for v in cnt if v['winner']==plus_side(v))
record['plus44']=dict(w=pw,l=len(cnt)-pw,flips=len(dis),flip_w=sum(1 for v in dis if v['winner']==v['v44']['side']),
                      tie50=sum(1 for v in dis if v['v44'].get('conf')==50),
                      pending=sum(1 for v in P.values() if v.get('frozen_at') and not v.get('result') and v['ev_iso']>=START))
# ---------------- 3b. tdizzy's own picks (my_picks.json), graded beside the models ----------------
MPL=load(HERE+'/my_picks.json',{'picks':[]})['picks']; MG=ST.setdefault('mine',{})
def side_name(v,s): return v['a'] if s=='a' else v['b']
def pair_key(m): x=sorted([norm(m['a']),norm(m['b'])]); return m['ev_iso']+'|'+x[0]+'|'+x[1]
for m in MPL:
    k=pair_key(m)+'|'+m['pick']; g=MG.get(k)
    if g and g.get('result'): continue
    try: lat=dt.datetime.fromisoformat(m['logged_at']).timestamp()
    except Exception: continue
    if lat>=m['ev_ts']: MG[k]=dict(result='late'); continue   # logged after the card started: tracking only, never counted
    if NT<m['ev_ts']: continue
    w,src=find_result(dict(ev_iso=m['ev_iso'],a=m['a'],b=m['b'],sa=m.get('sa'),sb=m.get('sb')))
    if w=='void': MG[k]=dict(result='void',graded_at=NOW.isoformat(timespec='seconds'),src=src)
    elif w: MG[k]=dict(result='W' if same(m['a'] if w=='a' else m['b'],m['pick']) else 'L',winner=m['a'] if w=='a' else m['b'],graded_at=NOW.isoformat(timespec='seconds'),src=src)
    elif NT>m['ev_ts']+3*86400: MG[k]=dict(result='void',graded_at=NOW.isoformat(timespec='seconds'),src='no result 3+ days after the card')
if MPL:
    cmp_={n:[0,0] for n in ('picks','v44','stats','market')}; mn=[0,0]; dog=[0,0]; pend=0; late=0; last=None
    for m in MPL:
        g=MG.get(pair_key(m)+'|'+m['pick'],{}); r=g.get('result')
        if r=='late': late+=1; continue
        if r not in ('W','L'):
            if not r: pend+=1
            continue
        mn[0 if r=='W' else 1]+=1; last=max(last or '',g['graded_at'])
        pv=P.get(pair_key(m))
        if not pv: continue
        wn=g['winner']; ms=mside(pv)
        def hit(sd): return None if sd is None else same(side_name(pv,sd),wn)
        for n_,sd in (('picks',pv.get('side')),('v44',(pv.get('v44') or {}).get('side')),('stats',None if pv.get('p50') in (None,50) else ('a' if pv['p50']>50 else 'b')),('market',ms)):
            h_=hit(sd)
            if h_ is not None: cmp_[n_][0 if h_ else 1]+=1
        if ms and not same(side_name(pv,ms),m['pick']): dog[0 if r=='W' else 1]+=1
    record['mine']=dict(w=mn[0],l=mn[1],pending=pend,late=late,dog=dog,same=cmp_,last=last) if (mn[0]+mn[1]+pend) else None
    if record['mine'] is None: record.pop('mine')
ST.update(record=record,updated=NOW.isoformat(timespec='seconds')); json.dump(ST,open(PF,'w'),indent=1,ensure_ascii=False)
# ---------------- 3c. Model toolkit inputs: past pattern records ----------------
import toolkit as TKM
TKM.AUTO=AUTO_T
TKM.NF=(load(HERE+'/news_flags.json',{}) or {}).get('flags',[])   # unverified injury/news flags (injury_scan.py): display only, no model reads them
TH=load(HERE+'/toolkit_history.json',{}); LIVEC={}
for v in cnt:   # newer graded live fights (cards after the study's end date) are added to the 2024+ record; earlier live fights are already in it
    if v['ev_iso']<=TH.get('through','9999') or not v.get('v44') or v['mkt_a']==50: continue
    fav='a' if v['mkt_a']>50 else 'b'; rs=None if v.get('p50') in (None,50) else ('a' if v['p50']>50 else 'b')
    key='|'.join({'F':'Fav','D':'Dog','-':'none'}[x] for x in TKM.code(v['side'],fav)+TKM.code(v['v44']['side'],fav)+TKM.code(rs,fav))
    c=LIVEC.setdefault(key,[0,0,0.0]); c[0]+=1; c[1]+=int(v['winner']==fav); c[2]+=mpct(v,fav)/100
# ---------------- 4. late-news flags ----------------
CSd=load(CS,{'events':{},'moves':{}}); first_run=not CSd['events']
NEWS_W=re.compile(r"miss(es|ed)? weight|weight miss|misses the mark|came in (heavy|over)|over the (limit|weight)|fails? to make weight|catchweight after",re.I)
NEWS_O=re.compile(r"\b(withdraws?|withdrawn|withdrawal|pulls? out|pulled out|forced out|out of (his|the|ufc)|off (the|his) card|scrapped|cancel+ed|injur(y|ed|ies)|replac(es|ed|ement)|steps in|short[- ]notice)\b",re.I)
def ddate(s): return dt.date.fromisoformat(s).strftime('%b %-d')
for e in D['events']:
    S=CSd['events'].setdefault(e['url'],dict(first=TODAY,bouts={},gone={}))
    cur={pair(b):b for b in e['bouts']}; seen_before=S['first']<TODAY or bool(S['bouts'])
    for k,b in cur.items():
        if k not in S['bouts']: S['bouts'][k]=dict(a=b['a'],b=b['b'],sa=b.get('sa'),sb=b.get('sb'),first=TODAY if seen_before else None)
        S['gone'].pop(k,None)
    if NT<e.get('ts',0)+6*3600:
        for k in [k for k in S['bouts'] if k not in cur]:
            S['gone'][k]=dict(S['bouts'].pop(k),on=TODAY)
    on_card={fk(b,s) for b in e['bouts'] for s in 'ab'}
    e['gone']=[[g['a'],g['b'],g['on']] for g in S['gone'].values() if not ({norm(g['a']),norm(g['b'])}&on_card)]
    for b in e['bouts']:
        al=[]; k=pair(b); st=S['bouts'].get(k,{})
        if st.get('first'):   # added after we first saw the card: replacement if one fighter was in a bout that left this card
            for g in S['gone'].values():
                for s in ('a','b'):
                    mine=fk(b,s); other='b' if s=='a' else 'a'
                    gs={norm(g['a']):g['b'],norm(g['b']):g['a']}
                    if mine in gs and norm(gs[mine])!=norm(b[other]): al.append(['rep',f"{b[other]} replaces {gs[mine]}",st['first'],None])
        for n in D.get('news',[]):
            try: nd=dt.date.fromisoformat(n['date'])
            except Exception: continue
            ed=dt.date.fromisoformat(e['iso'])
            if not (ed-dt.timedelta(days=14)<=nd<=ed): continue
            if not ({b.get('sa'),b.get('sb')}&set(x for x in n['f'] if isinstance(x,str))) : continue
            if NEWS_W.search(n['h']) and nd>=ed-dt.timedelta(days=3): al.append(['wt','Reported missed weight: '+n['h'],n['date'],n['url']])
            elif NEWS_O.search(n['h']): al.append(['news','Reported: '+n['h'],n['date'],n['url']])
        od=b.get('odds')
        if od and len(od)>9 and od[9] is not None and imp(od[7]) and imp(od[8]):
            oa=100*imp(od[7])/(imp(od[7])+imp(od[8])); mv=od[9]-oa; mk=e['iso']+'|'+k
            if abs(mv)>=MOVE_PTS:
                CSd['moves'].setdefault(mk,TODAY); who=b['a'] if mv>0 else b['b']
                o_,c_=(oa,od[9]) if mv>0 else (100-oa,100-od[9])
                al.append(['line',f"Line move: {who} {o_:.0f}% → {c_:.0f}% since open",CSd['moves'][mk],None])
            else: CSd['moves'].pop(mk,None)
        seen=set(); al=[a for a in al if not (a[1] in seen or seen.add(a[1]))]
        nn=[a for a in al if a[0]=='news'][:1]; b['alerts']=([a for a in al if a[0]!='news']+nn)[:3]   # at most one headline per bout
        v=P.get(e['iso']+'|'+k)
        if v and v.get('side'):
            b['pick']=dict(s=v['side'],c=v['conf'],pa=round(100*v['p_a'],1),lock=v.get('frozen_at'),how=v.get('frozen_how'),at=v['computed_at'],g=v['guards'],f=v.get('flag'),m=v.get('used'),v44=(dict(s=v['v44']['side'],c=v['v44']['conf'],r=v['v44']['src']) if (v.get('v44') or {}).get('dis') else None))
        b['_iso']=e['iso']
        try: b['tk']=TKM.build(b,v,F,FLG,TH,LIVEC,mine=next(({'side':('a' if same(m['pick'],b['a']) else 'b'),'conf':m.get('conf')} for m in MPL if pair_key(m)==e['iso']+'|'+pair(b)),None))
        except Exception as ex: print('toolkit failed',b['a'],b['b'],repr(ex))
        b.pop('_iso',None); b.pop('_v44',None); b.pop('_v44i',None)
live={e['url'] for e in D['events']}
for u in [u for u in CSd['events'] if u not in live]: CSd['events'].pop(u)
CSd['moves']={k:v for k,v in CSd['moves'].items() if k[:10]>=(NOW.date()-dt.timedelta(days=3)).isoformat()}
json.dump(CSd,open(CS,'w'),indent=1,ensure_ascii=False)
# ---------------- 5. Scenario pick + 4.4.4 (Dec 28, 2026, tdizzy pt629u): display + tracking only; never changes a pick ----------------
try:
    import scenario as SCN
    SCN.run(D,P,ST,FLG,NOW,NT,pair,AUTO_OK,OVR)
    json.dump(ST,open(PF,'w'),indent=1,ensure_ascii=False)   # picks.json['scenario'] = pre-fight scenario record (frozen once the card starts)
except Exception as ex: print('scenario pick failed (app shows no scenario pick this run):',repr(ex))
D['record']=record; json.dump(D,open(AD,'w'),default=str,ensure_ascii=False)
na=sum(len(b.get('alerts',[])) for e in D['events'] for b in e['bouts'])
print(f"picks: scored {nscored}, locked {nlocked}, graded {ngraded}; v0.4.4 tagged {n44} ({sum(1 for v in P.values() if (v.get('v44') or {}).get('dis') and NT<v.get('ev_ts',0))} disagree); record {record['w']}-{record['l']} (from {START}), pending {record['pending']}; {na} late-news flags")
print('PICKS_CHANGED=1' if (nlocked or ngraded) else 'PICKS_CHANGED=0')
