"""Auto v0.4.4 (Dec 8, 2026, UFA-62, tdizzy pt557u): 'v0.4.4 auto (stats-built)' for upcoming bouts that have NO analyst tables.
Same method as the model-lead backfill (backtest/studies/model-lead/l1_features.py + l3_backfill.py on the analyst's box; 2,683 past
fights; picks the same side as the REAL v0.4.4 on 77.8% of live bouts): both fighters' features from UFC fights STRICTLY BEFORE the card
date (UFCStats mirror via the vendored backtest/tools/data_ratings.rate + prefight_profile.profile) -> 19-row 1-10 table through the
frozen ridge mapping (model/v044_auto_map.json, exported from mapping.pkl by export_mapping.py; fold-pair model fitted WITHOUT either
fighter's analyst table, exactly as validated) -> the vendored v0.4.4 ratings_edge + odds band + AGE/KO/SLIPPING/layoff markers ->
near-tie / conf02c / v04 / U5 floor. Habits, injuries, exploit, short notice, missed weight = 0 (no reproducible pre-fight source).
Precision rule: a fighter with fewer than MIN_UFC UFC fights before the card (UFC debut) gets NO number: 'insufficient data'.
DISPLAY + TRACKING ONLY: never changes a pick of record. Analyst output (card result / hand-scored tables / prebuild tables) always wins
(model/v044_flag.py calls this only when it has none)."""
import os,sys,re,math,json,zlib,unicodedata,functools,datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__)); PIPE=os.path.abspath(os.path.join(HERE,'..','..'))
os.environ['UFC_NAME_SPLIT']='1'
MIN_UFC=int(os.environ.get('V44_AUTO_MIN_UFC','1'))
_MP=None; _DR=None; _PP=None
def _load():
    global _MP,_DR,_PP
    if _MP is None:
        _MP=json.load(open(os.path.join(HERE,'v044_auto_map.json')))
        for k,d in _MP['models'].items():
            for r,e in d.items(): e['_c']=e['coef']
        sys.path.insert(0,os.path.join(PIPE,'backtest','tools'))
        import data_ratings as DR, prefight_profile as PP
        _DR,_PP=DR,PP
    return _MP
DRROWS=['Striking offence','Striking defence','Wrestling offence','TD defence','Submission offence','Cardio (proxy)','Durability (proxy)','Leg-kick offence','Leg-kick defence']
def inch(s):
    if not s or s=='--': return None
    m=re.match(r"(\d+)' ?(\d+)",s)
    if m: return int(m.group(1))*12+int(m.group(2))
    m=re.match(r'(\d+(?:\.\d+)?)',s); return float(m.group(1)) if m else None
# ---- BEGIN copy: model-lead/l1_features.py feats() (body unchanged) ----
@functools.lru_cache(maxsize=None)
def feats(name,cutoff):
    _load(); DR,PP=_DR,_PP
    cutoff=dt.date.fromisoformat(cutoff) if isinstance(cutoff,str) else cutoff
    m=DR.resolve(name) or name
    r=DR.rate(m,cutoff,resolve_name=False); p=PP.profile(m,cutoff)
    f={('dr_'+k.split(' (')[0].lower().replace(' ','_').replace('-','_')):r['pct'].get(k,.5) for k in DRROWS}
    f['n']=p['n']; f['logn']=math.log1p(p['n']); f['mins']=r['stats'].get('mins',0) or 0
    W,L=[int(x) for x in (p['ufc_record'].split('-')+['0','0'])[:2]]
    f['wr_s']=(W+1)/(W+L+2); f['wins']=W; f['losses']=L
    f['age']=p.get('age') if p.get('age') is not None else 31.0; f['age_known']=int(p.get('age') is not None)
    f['reach']=inch(p.get('reach')) or 0; f['height']=inch(p.get('height')) or 0
    f['layoff']=min(p.get('layoff_days') or 0,1500); f['ko_losses']=p.get('ko_losses',0)
    f['fin_rate']=(p.get('finish_wins',0)+1)/(W+2)
    c=p.get('career') or {}; l3=p.get('last3') or {}
    f['ctrl']=c.get('ctrl_pct',0) or 0; f['octrl']=c.get('opp_ctrl_pct',0) or 0
    f['sd']=(c.get('SLpM',0) or 0)-(c.get('SApM',0) or 0); f['sd_l3']=(l3.get('SLpM',0) or 0)-(l3.get('SApM',0) or 0)
    rec=p.get('recent') or []
    res=[x.split(' ')[1] for x in rec]
    f['last3_w']=sum(x=='W' for x in res[:3]); f['last3_n']=min(3,len(res))
    f['last_l']=int(bool(res) and res[0]=='L')
    f['last_ko_loss']=int(bool(rec) and ' L vs ' in rec[0] and 'KO' in rec[0].split(' | ')[0])
    lk=p.get('last_ko_loss'); f['ko_365']=int(bool(lk) and (cutoff-dt.date.fromisoformat(lk)).days<=365)
    f['stance_s']=int(p.get('stance')=='Southpaw')
    # leakage guard: the newest fight used must be strictly before the cutoff
    if rec: assert dt.date.fromisoformat(rec[0][:10])<cutoff, ('future fight used',name,rec[0][:10],cutoff)
    f['_last']=rec[0][:10] if rec else None
    return f
# ---- END copy ----
def nm(x): x=unicodedata.normalize('NFKD',str(x)).encode('ascii','ignore').decode().lower(); return re.sub(r'[^a-z]','',x)
def fold(name): return zlib.crc32(nm(name).encode())%10
def table_for(name,date,partner):
    MP=_load(); f=feats(name,date); i,j=sorted((fold(name),fold(partner))); M=MP['models'][f'{i}-{j}']; out={}
    x=[float(f[k]) for k in MP['FEATS']]
    for r in MP['ROWS']:
        e=M[r]; z=sum(((xv-mu)/sd)*c for xv,mu,sd,c in zip(x,e['mu'],e['sd'],e['coef']))+e['b']
        out[r]=int(min(10,max(1,_rint(z))))
    return out,f
def _rint(z):   # numpy.rint semantics (round half to even), as used in l3
    return int(round(z))
def odds_edge(pf):
    pct=100*pf
    for k,v in _load()['odds_map'].items():
        lo,hi=map(float,k.split('-'))
        if lo<=pct<hi: return v
    return 1.25
def age_rule(fa,fb,P):
    t_old,t_gap,t_big=P; o,y=(fa,fb) if fa['age']>=fb['age'] else (fb,fa)
    if not (fa['age_known'] and fb['age_known']): return 0.0
    g=o['age']-y['age']; v=0.0
    if o['age']>=t_old and g>=t_gap: v=.25
    if o['age']>=t_old and g>=t_big: v=.5
    return v if o is fb else -v
def slip_rule(f,P):
    k,minn,need_last_l=P
    return f['n']>=minn and f['last3_n']>=3 and f['last3_w']<=k and (f['last_l']==1 or not need_last_l)
def thin_reason(name,date):
    """None if enough UFC data, else a short reason ('UFC debut' / '1 UFC fight' / 'no UFCStats record')."""
    try: f=feats(name,date)
    except Exception as ex: return 'no UFCStats record'
    if f['n']==0: return 'UFC debut'
    if f['n']<MIN_UFC: return f"{f['n']} UFC fight"+('' if f['n']==1 else 's')
    return None
# ---------------- per-field tables + analyst overrides (Dec 8, 2026, tdizzy via UFA-62) ----------------
# Each of the 19 rows carries {v, src, why} (+ est = the stats estimate). src: auto-stats | missing | analyst-footage | analyst-reports | analyst-stats.
#  auto-stats  the ridge mapping's estimate for a row stats can score (held-out corr >= .5 and not a footage-only area)
#  missing     footage-only areas (FOOTAGE_ROWS) and rows with held-out corr < .5, or every row of a thin (debut) fighter: v=None.
#              Before review the number still uses the stats estimate 'est' for these rows (that is the validated 77.8% method);
#              the analyst should fill them.
# Overrides (pipeline/app/v044_overrides.json, written by pipeline/app/v044_override.py) merge per FIELD on top of the auto table.
# A fighter marked reviewed is treated as a normal analyst table: missing rows are NOT filled with estimates (they count as unrated,
# shown as a dash), and the app shows no auto/missing chips for him. Source tags stay in v044_auto_tables.json for audit.
SRCS=('auto-stats','missing','analyst-footage','analyst-reports','analyst-stats')
FOOTAGE_ROWS=('fight iq','composure','footwork','jab','clinch')   # footage-judgement rows (model-lead README)
OVR_PATH=os.path.join(HERE,'..','v044_overrides.json')
def missing_rows():
    cv=_load()['cv']; return [r for r in _load()['ROWS'] if r in FOOTAGE_ROWS or cv.get(r,{}).get('corr',0)<.5]
def load_overrides(path=None):
    try: D=json.load(open(path or OVR_PATH))
    except FileNotFoundError: return {}
    out={}
    for k,f in (D.get('fighters') or {}).items():   # validate every field; a bad field is dropped (logged), never guessed
        rows={}
        for r,x in (f.get('rows') or {}).items():
            if r not in _load()['ROWS'] or x.get('src') not in SRCS[2:] or not str(x.get('why','')).strip(): print('override skipped (bad row/src/why):',f.get('name'),r); continue
            v=x.get('v')
            if v is not None and not (isinstance(v,int) and 1<=v<=10): print('override skipped (value must be 1-10 or null):',f.get('name'),r,v); continue
            rows[r]=dict(v=v,src=x['src'],why=str(x['why'])[:140],at=x.get('at'))
        out[nm(f.get('name') or k)]=dict(name=f.get('name') or k,reviewed=bool(f.get('reviewed')),reviewed_at=f.get('reviewed_at'),rows=rows)
    return out
def table_record(name,date,partner,OV=None):
    """Per-field table for one fighter on one card: dict(name, asof, n_ufc, thin, reviewed, rows={row:{v,est,src,why}}, counts)."""
    MP=_load(); OV=load_overrides() if OV is None else OV; o=OV.get(nm(name)) or {}
    thin=thin_reason(name,date); miss=set(missing_rows()); rows={}
    if thin:
        for r in MP['ROWS']: rows[r]=dict(v=None,est=None,src='missing',why=f'{thin}: no UFC stats to score from')
        n=feats(name,date)['n'] if thin!='no UFCStats record' else 0
    else:
        t,f=table_for(name,date,partner); n=f['n']; cv=MP['cv']
        for r in MP['ROWS']:
            if r in miss: rows[r]=dict(v=None,est=t[r],src='missing',why=('footage-only area' if r in FOOTAGE_ROWS else f"stats predict it poorly (held-out corr {cv[r]['corr']:.2f})")+f'; stats estimate {t[r]} used until filled')
            else: rows[r]=dict(v=t[r],est=t[r],src='auto-stats',why=f"from UFC stats before {date} (held-out corr {cv[r]['corr']:.2f})")
    for r,x in (o.get('rows') or {}).items(): rows[r]=dict(v=x['v'],est=rows[r].get('est'),src=x['src'],why=x['why'],at=x.get('at'))
    cnt={s:sum(1 for x in rows.values() if x['src']==s) for s in ('auto-stats','missing')}; cnt['analyst']=len(rows)-cnt['auto-stats']-cnt['missing']
    return dict(name=name,asof=date,n_ufc=n,thin=thin,reviewed=bool(o.get('reviewed')),reviewed_at=o.get('reviewed_at'),rows=rows,counts=cnt)
def usable_values(rec):
    """Values the number uses: analyst/auto v; for 'missing' rows the stats estimate before review, None (unrated) after review."""
    return {r:(x['v'] if x['v'] is not None else (None if rec['reviewed'] or x['src']!='missing' else x['est'])) for r,x in rec['rows'].items()}
def v044_bout(fav,dog,date,p_fav,five,Tf=None,Td=None):
    """Exactly l3_backfill.v044_bout (everything oriented to the market favourite). Tf/Td = per-row values to use instead of the pure
    auto table (overrides merged); None values are unrated rows (ratings_edge skips them). Returns dict(p_dog, fav_side, conf, tech, net, table)."""
    import v044_flag as VF
    MP=_load(); ROWS=MP['ROWS']
    ff=feats(fav,date); fd=feats(dog,date)
    if Tf is None: Tf,_=table_for(fav,date,dog)
    if Td is None: Td,_=table_for(dog,date,fav)
    T={r:[Tf.get(r),Td.get(r)] for r in ROWS if not (Tf.get(r) is None and Td.get(r) is None)}
    RE=VF.ratings_edge(T,rounds=5 if five else 3); tech=RE['tech'] if RE['usable'] else 0.0; M=RE['M']
    age=age_rule(ff,fd,MP['AGEP'])
    ko=.25*(fd['last_ko_loss'] or fd['ko_365'])-.25*(ff['last_ko_loss'] or ff['ko_365'])
    slip=.25*slip_rule(fd,MP['SLIPP'])-.25*slip_rule(ff,MP['SLIPP'])
    lay=.25*(fd['layoff']>=365)-.25*(ff['layoff']>=365)
    tot=dict(technical=tech,exploit=0,habits=0,age_dev=age+ko+slip,injuries=0,fight_week=lay,odds=0.0 if p_fav is None else odds_edge(p_fav))
    net=round(sum(VF.W[k]*tot[k] for k in VF.W),4); c0=VF.conf02c(net); net_fav=net>=0
    if abs(net)<VF.NEAR_TIE-1e-9:
        nonodds=net-VF.W['odds']*tot['odds']
        fav_side=(M>0) if M!=0 else ((nonodds>0) if abs(nonodds)>1e-9 else True)
        c=VF.v04(c0) if (fav_side==net_fav and abs(net)>1e-9 and c0!=50) else 50
    else: fav_side=net_fav; c=VF.v04(c0)
    if p_fav is not None:
        m=100*(p_fav if fav_side else 1-p_fav)
        if fav_side and ff['n']<=3 and c<=m-5: c=min(92,max(c,VF.hu(m)))
    p_dog=1-c/100 if fav_side else c/100
    return dict(p_dog=p_dog,fav_side=fav_side,conf=int(c),tech=tech,net=net,table=T,last_used=max([x for x in (ff['_last'],fd['_last']) if x],default=None))
def _full(rec):   # every row has an analyst value or an analyst-null after review -> usable even for a debutant
    return rec['reviewed'] and all(x['src'].startswith('analyst') for x in rec['rows'].values()) and sum(1 for x in rec['rows'].values() if x['v'] is not None)>=8
def compute(iso,a,b,p_mkt_a,five,OV=None):
    """a, b = UFCStats (mirror) names; p_mkt_a = no-vig P(a) 0-1.
    Returns dict(side, conf, src='auto', asof, tables=[rec_a, rec_b]) or dict(insufficient=reason, tables=...) or None (no market)."""
    if p_mkt_a in (0,1): return None
    if not a or not b: return dict(insufficient='no UFCStats record',tables=None)
    OV=load_overrides() if OV is None else OV
    ra,rb=table_record(a,iso,b,OV),table_record(b,iso,a,OV)
    bad=[(n,rec['thin']) for n,rec in ((a,ra),(b,rb)) if rec['thin'] and not _full(rec)]
    if bad: return dict(insufficient='; '.join(f"{n.split()[-1]}: {r}" for n,r in bad),tables=[ra,rb])
    po=(p_mkt_a is None); fav_a=True if po else (p_mkt_a>=.5); pf=None if po else max(p_mkt_a,1-p_mkt_a)
    va,vb=usable_values(ra),usable_values(rb)
    pure=not any(x['src'].startswith('analyst') for rec in (ra,rb) for x in rec['rows'].values()) and not ra['reviewed'] and not rb['reviewed']
    (fav,dog,Tf,Td)=(a,b,va,vb) if fav_a else (b,a,vb,va)
    r=v044_bout(fav,dog,iso,pf,bool(five),None if pure else Tf,None if pure else Td)
    side=('a' if fav_a else 'b') if r['fav_side'] else ('b' if fav_a else 'a')
    assert r['last_used'] is None or r['last_used']<iso, 'future fight used'
    return dict(side=side,conf=r['conf'],src='auto',asof=iso,tech=r['tech'],net=r['net'],last_used=r['last_used'],tables=[ra,rb],**({'pre_odds':True} if po else {}))

# ---------------- self-check (run by picks.py before any auto number is shown) ----------------
KNOWN=[('2026-10-24','Petr Yan','Merab Dvalishvili',.42,.65),('2026-11-21','Kevin Vallejos','Aljamain Sterling',.456,.70),
       ('2026-11-07','Jose Delano','Murtazali Magomedov',.478,.55),('2026-10-31','Cody Durden',"Ode' Osbourne",.484,.20)]   # (date, fav, dog, market dog, validated auto dog) from validation_rows.csv
def selftest():
    """Mapping file loads, 19 rows x 55 fold pairs, and 4 validated past bouts reproduce their validated auto numbers exactly. False -> no auto numbers this run."""
    MP=_load(); assert len(MP['ROWS'])==19 and len(MP['models'])==55, 'mapping file incomplete'
    for d,fav,dog,pm,want in KNOWN:
        got=v044_bout(fav,dog,d,1-pm,False)['p_dog']
        assert abs(got-want)<1e-9, f'{fav} vs {dog}: {got} != validated {want}'
    return True
if __name__=='__main__':
    if sys.argv[1:]==['selftest']: print('auto v0.4.4 selftest ok' if selftest() else 'FAIL')
