"""v0.5-fit + blend pick engine, ported into the GitHub pipeline (no AI step).
Pick of record flagr50 from Dec 2, 2026 (tdizzy pt503u):
  flagr50 P(a) = logistic(a_market * logit(no-vig P(a)) + b_stats * logit(p50_a) + c_flag * max(0,g50)*s + d_five * five * s + e_hit * hit_d)
  p50 = r50 market-free stats model (model/stats50.py), g50 = p50(fav) - no-vig P(fav); coefficients model/flagr50.json.
  If p50 is missing for a bout (UFC debutant side or stats-model failure) the pick falls back to flagb5h below (marked 'fallback').
  flagb5h is always computed and logged as the comparison shadow (p_flagb5h).
Earlier (pick of record flagb5h TRIAL from Nov 30, 2026; flagb5 and blend70 logged as shadows):
Same maths as the analyst's backtest/tools/v05fit.py (pick of record = LIVE.json pick_of_record):
  z    = sum_r w_r (row_a - row_b) + w_age (age_a - age_b) + w_n (log1p n_a - log1p n_b)   (16 stats-proxy rows, 1-10, pre-fight)
  flagb5  P(a) = logistic(a_market * logit(no-vig P(a)) + b_ratings * z + c_flag * max(0,g)*s + d_five * five * s)
  flagb5h P(a) = flagb5 + e_hit * hit_d   (TRIAL: clean-hittability differential, fitted 2019-23)
then the layoff guards G1 (permanent), G2, G3 exactly as v044.apply_guards.
Inputs come only from the pipeline's own data: UFCStats mirror (rows, age, fights, layoff) and BestFightOdds (market).
Weights are a copy of the analyst's live weight file (model/LIVE.json -> model/<file>); percentile references are 4001-quantile
summaries of the frozen TUNE 2010-21 arrays (model/v05_ref.json). flagb5 is kept as a shadow so we can switch back if the trial hurts.
"""
import os,sys,json,math,datetime as dt
import numpy as np
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
import hittability as HIT
ROWS=['str_off','str_def','wr_off','tdd','sub_off','subdef','top','getup','cardio','durab','kicks','lkd','range','scram','clinch','body']
DRMAP={'Striking offence':'str_off','Striking defence':'str_def','Wrestling offence':'wr_off','TD defence':'tdd','Submission offence':'sub_off',
       'Cardio (proxy)':'cardio','Durability (proxy)':'durab','Leg-kick offence':'kicks','Leg-kick defence':'lkd'}
G_NEAR=58; G1_OUT=730; G1_ACTIVE=365; G2_A=365; G2_B=730; G3_FAV=65.0
LIVE=json.load(open(HERE+'/LIVE.json')); VW=json.load(open(HERE+'/'+LIVE['file'])); W=dict(zip(VW['cols'],VW['w']))
MODE=LIVE.get('pick_of_record','blend70')
FLAGB_MODES=('flagb','flagb5','flagb5h','flagr50')   # flagr50 keeps flagb5h as shadow/fallback
B70=json.load(open(HERE+'/blend.json'))['shadows']['blend70']   # earlier pick of record, kept as a comparison shadow
FB=json.load(open(HERE+'/flagb.json')) if MODE in FLAGB_MODES else None   # flagb / flagb5 / flagb5h (Nov 30, 2026); e_hit is trial-only
FR=json.load(open(HERE+'/flagr50.json')) if MODE=='flagr50' else None   # flagr50 (Dec 2, 2026)
BL=FB if MODE in FLAGB_MODES else (VW.get(MODE) or json.load(open(HERE+'/blend.json'))['shadows'][MODE])
REF=json.load(open(HERE+'/v05_ref.json')); RW={k:np.array(v) for k,v in REF['rw'].items()}; REACH={k:np.array(v) for k,v in REF['reach'].items()}; RALL=np.array(REF['reach_all'])
_FE=_DR=None
def libs():
    global _FE,_DR
    if _FE is None:
        import v05_features as FE, data_ratings as DR; _FE,_DR=FE,DR
    return _FE,_DR
def pct(sv,x): return (np.searchsorted(sv,x,'left')+np.searchsorted(sv,x,'right'))/2/len(sv)
def div_of(w):
    w=str(w or '').replace('UFC ','').replace(' Title','').replace(' Bout','').replace('Interim ','').strip(); return w or 'Unknown'
def proxy(name,d,div):
    FE,DR=libs()
    def score(p,n=None):
        if n is not None: p=0.5+(p-0.5)*min(1.0,n/DR.THIN_N)
        return DR.to_score(p)
    known=name in FE.FX
    rt=DR.rate(DR.resolve(name) or name,d,resolve_name=False)['scores'] if known else {}
    o={c:rt.get(k,5) for k,c in DRMAP.items()}
    v=FE.vec(name,d); n=v['n']; fs=[f for f in FE.FX.get(name,[]) if f['date']<d]
    sl=sum(1 for f in fs if f['wl']=='L' and 'Sub' in f['method'])
    raw=dict(top=v['ctrl'],getup=-v['getup'],scram=v['REV15'],clinch=v['SLpM']*v['clin'],body=v['SLpM']*v['body'],subdef=-sl/(n+3)) if n else None
    for k,sv in RW.items(): o[k]=score(pct(sv,float(raw[k])),n) if raw is not None else score(0.5,0)
    sv=REACH.get(div,RALL); o['range']=score(pct(sv,v['reach'])) if v.get('reach') else 5
    return dict(rows=o,age=v.get('age'),n=n,layoff=v.get('layoff'))
def lg(p): p=min(max(p,1e-4),1-1e-4); return math.log(p/(1-p))
def sig(z): return 1/(1+math.exp(-z))
def flag_term(est_a,p_mkt_a):
    """max(0,g)*s: g = odds-free stats estimate P(fav) - no-vig P(fav) (fractions), s=+1 if a is the market favourite else -1."""
    if est_a is None or p_mkt_a is None or p_mkt_a==0.5: return 0.0
    fa=p_mkt_a>0.5; g=(est_a/100-p_mkt_a) if fa else (p_mkt_a-est_a/100)
    return max(0.0,g)*(1 if fa else -1)
def five_term(five,p_mkt_a):
    """five*s (r9, Nov 30, 2026): s=+1 if a is the market favourite else -1; fitted d_five < 0 = favourites underperform the line in 5-rounders."""
    if not five or p_mkt_a is None or p_mkt_a==0.5: return 0.0
    return 1.0 if p_mkt_a>0.5 else -1.0
def hit_term(mirror_a,mirror_b,d,wc):
    """hit_shrunk_A - hit_shrunk_B (r34 / flagb5h trial): 0 if either side is invalid."""
    try: return float(HIT.diff(mirror_a or '', mirror_b or '', d, wc))
    except Exception: return 0.0
def score(mirror_a,mirror_b,d,wc,p_mkt_a,age_a=None,age_b=None,est_a=None,five=0,p50=None):
    """mirror_* = UFCStats names (None = debut); d = fight date; p_mkt_a = no-vig market P(a) or None.
    Returns dict(p_a, side, conf, guards, z) or None when there is nothing to score."""
    div=div_of(wc); P={}
    for s,mn,ag in (('a',mirror_a,age_a),('b',mirror_b,age_b)):
        P[s]=proxy(mn or '__debut__',d,div)
        if P[s]['age'] is None: P[s]['age']=ag
    if P['a']['age'] is None or P['b']['age'] is None: P['a']['age']=P['b']['age']=None
    z=sum(W.get('d_'+r,0.0)*(P['a']['rows'][r]-P['b']['rows'][r]) for r in ROWS)
    if W.get('d_age') and P['a']['age'] and P['b']['age']: z+=W['d_age']*(P['a']['age']-P['b']['age'])
    if W.get('d_logn'): z+=W['d_logn']*(math.log1p(P['a']['n'])-math.log1p(P['b']['n']))
    m_=lg(p_mkt_a if p_mkt_a is not None else 0.5); p70=sig(B70['a_market']*m_+B70['b_ratings']*z)
    hit_d=hit_term(mirror_a,mirror_b,d,wc) if MODE in FLAGB_MODES else 0.0
    extra=0.0
    if MODE in FLAGB_MODES:
        extra=BL['c_flag']*flag_term(est_a,p_mkt_a)+BL.get('d_five',0.0)*five_term(five,p_mkt_a)
        if MODE in ('flagb5h','flagr50'): extra+=BL.get('e_hit',0.0)*hit_d
    pl=sig(BL['a_market']*m_+BL['b_ratings']*z+extra)
    p_fb5h=pl; used='flagb5h' if MODE=='flagr50' else MODE; z50=None
    if MODE=='flagr50' and p50 is not None and p_mkt_a is not None:
        z50=lg(p50/100)
        pl=sig(FR['a_market']*m_+FR['b_stats']*z50+FR['c_flag']*flag_term(p50,p_mkt_a)+FR['d_five']*five_term(five,p_mkt_a)+FR['e_hit']*hit_d); used='flagr50'
    # flagb5 shadow (same four coefficients, no e_hit) so the trial can be compared fight by fight
    p5=sig(BL['a_market']*m_+BL['b_ratings']*z+(BL['c_flag']*flag_term(est_a,p_mkt_a)+BL.get('d_five',0.0)*five_term(five,p_mkt_a) if MODE in FLAGB_MODES else 0.0)) if MODE in FLAGB_MODES else p70
    fav=None if p_mkt_a is None or p_mkt_a==0.5 else ('a' if p_mkt_a>0.5 else 'b')
    side='a' if pl>0.5 else 'b' if pl<0.5 else (fav or 'a'); conf=int(round(100*max(pl,1-pl)))
    mp=lambda s:None if p_mkt_a is None else round(100*(p_mkt_a if s=='a' else 1-p_mkt_a),1)
    o=lambda s:'b' if s=='a' else 'a'; lay={s:P[s]['layoff'] for s in 'ab'}; fired=[]
    def flip(s,why):
        nonlocal side,conf; m=mp(s); side=s; conf=max(52,min(58,m)) if m is not None else 52; fired.append(why)
    base_side,base_conf=side,conf
    if base_conf<G_NEAR or (mp(side) is not None and 40<=mp(side)<=60):   # G1 permanent override
        lp,lo=lay[side],lay[o(side)]
        if lp is not None and lo is not None and lp>=G1_OUT and lo<=G1_ACTIVE: flip(o(side),'G1')
    if not fired and base_conf<G_NEAR and fav and side!=fav and (mp(fav) or 0)>=G3_FAV: flip(fav,'G3')   # G3 (no written reasons in the pipeline)
    l2=lay[side]
    if l2 is not None and l2>=G2_A:
        cap=60 if l2>=G2_B else 70
        if conf>cap: conf=cap; fired.append('G2')
    p_side=pl if side=='a' else 1-pl
    wts=(FR['version']+' + stats50' if used=='flagr50' else LIVE['file']+(' + '+FB['version'] if FB else '')+(' (fallback: no p50)' if MODE=='flagr50' else ''))
    return dict(side=side,conf=int(round(conf)),p_a=round(pl,4),z=round(z,4),guards=fired,mode=MODE,used=used,z50=None if z50 is None else round(z50,4),p_flagb5h=round(p_fb5h,4),weights=wts,p_model=round(p_side,4),p_blend70=round(p70,4),p_flagb5=round(p5,4),hit_d=round(hit_d,4) if MODE in FLAGB_MODES else None)
