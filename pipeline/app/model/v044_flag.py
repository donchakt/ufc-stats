"""v0.4.4 "disagrees" tag (Dec 6, 2026, tdizzy pt527u). DISPLAY + TRACKING ONLY: never changes a pick of record.
For every upcoming bout that has a pick, work out what v0.4.4 would pick and, when it differs from the pick of record
(flagr50, or flagb5h on debutant bouts), picks.py stores it and the app shows one small tag.
Sources, best first (pipeline/app/v044_analyst.json is written on the analyst's box by publish_v044_app.py and committed; the Action only reads it):
  card    the analyst's full v0.4.4 result for that bout (events/<card>.v044.json: every factor, guards)     -> "v0.4.4"
  tables  both fighters have an analyst 1-10 profile table: technical edge = v0.4.4 ratings_edge on those tables,
          odds factor from the market, KO marker, other analyst factors 0 (habits/injuries/fight-week/exploit/age)    -> "v0.4.4"
  est     otherwise, non-debut bouts only: the same maths on the DATA ratings (backtest/studies/model-blend proxy)   -> "v0.4.4 (est.)"
Everything between the two markers below is copied verbatim from the analyst's backtest/tools/v044.py (constants, canon, ratings_edge)
and v043.py (hu, conf02c, v04) so the Action needs nothing from the analyst's box. Check with: python3 v044_flag.py selftest.
"""
import os,re,json,math
HERE=os.path.dirname(os.path.abspath(__file__))
W=dict(technical=.34,exploit=.04,habits=.15,age_dev=.12,injuries=.13,fight_week=.07,odds=.15)
def hu(x): return int(math.floor(x+0.5))
# ---- BEGIN verbatim copy: v044.py lines 53-146 ----
NEAR_TIE=0.10
SCALE=4.0
NEUTRAL=5
ALIASES={'striking offence':'striking offence','striking offense':'striking offence','striking defence':'striking defence','striking defense':'striking defence',
 'str def':'striking defence','footwork':'footwork','footwork vs movers':'footwork','range':'range','jab':'jab','kicks':'kicks','body':'body work','body work':'body work',
 'clinch':'clinch','wrestling offence':'wrestling offence','wrestling':'wrestling offence','td defence':'td defence','td defense':'td defence','tdd':'td defence',
 'get-ups':'get-ups','getting back up':'get-ups','get ups':'get-ups','scrambles':'scrambles','top control':'top control','subs offence':'subs offence',
 'sub offence':'subs offence','subs defence':'subs defence','sub defence':'subs defence','sub':'subs offence','defence':None,
 'cardio':'cardio','durability':'durability','fight iq':'fight iq','iq':'fight iq','composure':'composure',
 'leg-kick offence':'kicks','leg-kick offense':'kicks','leg kicks':'kicks','leg-kick defence':'leg-kick defence','leg-kick defense':'leg-kick defence',
 'leg kick defence':'leg-kick defence','leg kick defense':'leg-kick defence','lkd':'leg-kick defence',
 'submission offence':'subs offence','submission defence':'subs defence','cardio (proxy)':'cardio','durability (proxy)':'durability'}
CHANNELS={'striking':('striking offence','striking defence'),'wrestling':('wrestling offence','td defence'),
          'subs':('subs offence','subs defence'),'top':('top control','get-ups')}
LFL={'cardio':1.0,'durability':1.0,'scrambles':.75,'range':.75,'clinch':.75,'fight iq':.75,'footwork':.5,'jab':.5,'kicks':.5,'body work':.5,'composure':.5}
DEF_ONLY_W=.5
LK_W=.5   # v0.4.5 leg-kick channel weight: a sub-path of striking, same .5 weight kicks had as a like-for-like row (set a priori, not fitted)
CORE=['striking offence','striking defence','wrestling offence','td defence','subs offence','subs defence','cardio','durability']
def _num(x):
    if isinstance(x,(int,float)): return float(x)
    m=re.match(r'^\s*\**(\d+(?:\.\d+)?)\**\b',str(x))
    if not m: return None
    v=float(m.group(1)); return v if 1<=v<=10 else None
def canon(R):
    """{row: [a,b]} (values may be '8 / 8' strings for compound rows) -> {canonical: [a|None, b|None]}"""
    out={}
    for row,(va,vb) in R.items():
        names=[s.strip().lower() for s in re.split(r'\s*/\s*',row)]
        if len(names)>1:
            pa=[s for s in re.split(r'\s*/\s*',str(va))]; pb=[s for s in re.split(r'\s*/\s*',str(vb))]
            # "Sub offence / defence" -> second name inherits the first word
            if names[0].startswith('sub') and names[1]=='defence': names[1]='subs defence'
            parts=list(zip(names,pa+[None]*(len(names)-len(pa)),pb+[None]*(len(names)-len(pb))))
        else: parts=[(names[0],va,vb)]
        for n,a,b in parts:
            c=ALIASES.get(n)
            if c is None: continue
            a,b=_num(a) if a is not None else None,_num(b) if b is not None else None
            if a is None and b is None: continue
            if c in out:  # keep the first fully rated version
                if None not in out[c]: continue
            out[c]=[a,b]
    return out
def ratings_edge(R,rounds=3,legkick=False):
    """Returns dict(tech=edge toward a, M=margin toward a, rows=n comparable, parts=[...], usable=bool).
    legkick=True (v0.4.5): if a 'Leg-kick defence' row is rated for either fighter, kicks become an attack channel
    (X's kicks vs Y's leg-kick defence, weight LK_W, usage = kicks / X's best NON-kick offence, capped at 1) and the kicks
    like-for-like row is dropped so the same row is never counted twice. Without any leg-kick defence row the table is scored
    exactly as v0.4.4 (kicks like-for-like .5). legkick=False is v0.4.4 (leg-kick defence rows ignored)."""
    R=R or {}
    if not legkick:   # v0.4.4 never saw leg-kick rows: ignore them entirely (an analyst 'Kicks' row still counts like-for-like)
        R={k:v for k,v in R.items() if not re.match(r'\s*(leg[- ]kick|lkd\b)',str(k),re.I)}
    C=canon(R); parts=[]; M=0.0; comparable=0
    g=lambda k,i: (C.get(k) or [None,None])[i]
    lk_on=legkick and (g('leg-kick defence',0) is not None or g('leg-kick defence',1) is not None)
    att={0:[],1:[]}
    for ch,(ok,dk) in CHANNELS.items():
        for i in (0,1):
            o=g(ok,i); d=g(dk,1-i)
            if o is None: continue
            if d is None and g(ok,1-i) is None: continue   # opponent's defence and offence both unrated -> unknown
            att[i].append((ch,o,d if d is not None else NEUTRAL,d is None))
    lk={0:None,1:None}
    if lk_on:
        for i in (0,1):
            o=g('kicks',i); d=g('leg-kick defence',1-i)
            if o is None or (d is None and g('kicks',1-i) is None): continue
            lk[i]=(o,d if d is not None else NEUTRAL,d is None)
    att_list={i:list(att[i]) for i in (0,1)}
    for i in (0,1):
        best=max([o for _,o,_,_ in att[i]],default=None); tot=0.0
        for ch,o,d,neu in att[i]:
            adv=o-d; u=o/best if best else 0; v=u*adv if adv>0 else .5*u*adv; tot+=v
            parts.append(f"{'ab'[i]}-attack {ch}: {o:g} vs {'avg ' if neu else ''}{d:g} -> adv {adv:+g} x u {u:.2f}{' x .5' if adv<=0 else ''} = {v:+.2f}")
        if lk[i]:
            o,d,neu=lk[i]; adv=o-d; u=min(1.0,o/best) if best else 1.0; v=LK_W*u*(adv if adv>0 else .5*adv); tot+=v
            parts.append(f"{'ab'[i]}-attack leg kicks: {o:g} vs LKD {'avg ' if neu else ''}{d:g} -> adv {adv:+g} x u {u:.2f} x {LK_W:g}{' x .5' if adv<=0 else ''} = {v:+.2f}")
        att[i]=tot
    ch_margin=att[0]-att[1]; M+=ch_margin
    comparable+=len({ch for i in (0,1) for ch,*_ in att_list[i]})
    if lk_on and (lk[0] or lk[1]): comparable+=1
    for k,w in LFL.items():
        if k=='kicks' and lk_on and (lk[0] or lk[1]): continue   # kicks scored in the leg-kick channel instead
        v=C.get(k)
        if v and None not in v:
            w2=1.25 if (k=='cardio' and rounds==5) else w; M+=w2*(v[0]-v[1]); comparable+=1
            parts.append(f"{k} {v[0]:g}-{v[1]:g} x {w2:g} = {w2*(v[0]-v[1]):+.2f}")
    for ch,(ok,dk) in CHANNELS.items():
        v=C.get(dk)
        if v and None not in v and g(ok,0) is None and g(ok,1) is None:
            M+=DEF_ONLY_W*(v[0]-v[1]); comparable+=1; parts.append(f"{dk} (no offence row) {v[0]:g}-{v[1]:g} x .5 = {DEF_ONLY_W*(v[0]-v[1]):+.2f}")
    usable=comparable>=3
    tech=max(-2.0,min(2.0,round(round(M/SCALE/0.05)*0.05,2)))
    return dict(tech=tech if usable else None,M=round(M,3),channel_margin=round(ch_margin,3),comparable=comparable,parts=parts,usable=usable)
# ---- END verbatim copy ----

# ---- BEGIN verbatim copy: v043.py conf02c, v04 ----
def conf02c(net):
    a=abs(net)
    if a<=.3: c=50+a/.3*5
    elif a<=.7: c=55+(a-.3)/.4*10
    elif a<=1.2: c=65+(a-.7)/.5*10
    else: c=min(85,75+(a-1.2)/.8*10)
    return hu(round(c,6))
def v04(c): return hu(min(85,50+2.5*(c-50)))
# ---- END verbatim copy ----

# ====================== app logic (not copied) ======================
ROWSET=['striking offence','striking defence','wrestling offence','td defence','subs offence','subs defence','cardio','durability','leg-kick defence','kicks','range','fight iq',
        'top control','clinch','scrambles']   # tables source: the 12 rows the analyst always puts on a card + top control / clinch / scrambles (best fit to the stored cards, see README)
DATA_NAMES=dict(str_off='striking offence',str_def='striking defence',wr_off='wrestling offence',tdd='td defence',sub_off='subs offence',subdef='subs defence',top='top control',
                getup='get-ups',cardio='cardio',durab='durability',kicks='kicks',range='range',scram='scrambles',clinch='clinch',body='body work')   # v05_model.proxy() rows -> v0.4.4 names (leg-kick defence excluded, as in v0.4.4)
ODDS_BANDS=[(0,55,.25),(55,60,.5),(60,68,.75),(68,80,1.0),(80,101,1.25)]   # favourite's no-vig % -> record/odds edge (median the analyst logged on Vegas 124 / Qatar / Riyadh)
def odds_edge(pct):
    for lo,hi,v in ODDS_BANDS:
        if lo<=pct<hi: return v
    return 1.25
def decide(T,five,p_mkt_a,ko_a=0,ko_b=0,n_fav=99):
    """T={canonical row:[a,b]} (1-10). p_mkt_a = no-vig P(a) 0-1. Returns dict(side,conf,tech,net,flags) for v0.4.4 with the market odds factor,
    the symmetric KO marker (+/-.25 age_dev) and every other analyst factor 0. Pipeline = pipeline44 (near-tie -> ratings leader, v04(conf02c(net)), U5 floor); no lock boost, no guards."""
    RE=ratings_edge(T,5 if five else 3); tech=RE['tech'] if RE['usable'] else 0.0; M=RE['M'] if RE['usable'] else 0.0
    fav=('a' if p_mkt_a>=.5 else 'b') if p_mkt_a is not None else 'a'; sg=1 if fav=='a' else -1; pf=max(p_mkt_a,1-p_mkt_a) if p_mkt_a is not None else 0.5
    fav_ko,dog_ko=(ko_a,ko_b) if fav=='a' else (ko_b,ko_a)
    tot=dict(technical=sg*tech,exploit=0,habits=0,age_dev=0.25*(dog_ko>0)-0.25*(fav_ko>0),injuries=0,fight_week=0,odds=0.0 if p_mkt_a is None else odds_edge(100*pf))   # toward the favourite (odds=0 pre-odds)
    net=round(sum(W[k]*tot[k] for k in W),4); c0=conf02c(net); fav_side=net>=0; flags=[]
    if abs(net)<NEAR_TIE-1e-9:
        nonodds=net-W['odds']*tot['odds']; ml=sg*M
        if ml!=0: fav_side=ml>0
        elif abs(nonodds)>1e-9: fav_side=nonodds>0
        else: fav_side=True
        c=v04(c0) if (fav_side==(net>=0) and abs(net)>1e-9 and c0!=50) else 50; flags.append('near-tie')
    else: c=v04(c0)
    side=fav if fav_side else ('b' if fav=='a' else 'a'); m=100*(pf if fav_side else 1-pf)
    if p_mkt_a is not None and fav_side and n_fav<=3 and c<=m-5: c=min(92,max(c,hu(m))); flags.append('U5')
    return dict(side=side,conf=int(c),tech=tech,net=round(net,4),flags=flags)
def nm(s):
    import unicodedata
    s=unicodedata.normalize('NFKD',str(s or '')).encode('ascii','ignore').decode().lower()
    return ' '.join(t for t in re.sub(r'[^a-z ]',' ',s).split() if t not in ('jr','sr','ii','iii'))
def same(a,b):
    a,b=nm(a),nm(b)
    if a==b: return True
    A,B=a.split(),b.split()
    return bool(A and B and A[-1]==B[-1] and A[0][:3]==B[0][:3])
class Flag:
    def __init__(self,path=None):
        try: self.D=json.load(open(path or os.path.join(HERE,'..','v044_analyst.json')))
        except Exception: self.D={'tables':{},'cards':{}}
        self.T=self.D.get('tables',{}); self.C=self.D.get('cards',{})
        self.by={nm(v['name']):k for k,v in self.T.items()}
    def table(self,name,slug=None):
        k=slug if slug in self.T else self.by.get(nm(name))
        if k is None:
            for kk,v in self.T.items():
                if same(v['name'],name): k=kk; break
        return self.T.get(k) if k else None
    def card_bout(self,iso,a,b):
        import datetime as dt
        for ciso,c in self.C.items():
            try:
                if abs((dt.date.fromisoformat(ciso)-dt.date.fromisoformat(iso)).days)>1: continue
            except Exception: continue
            for x in c['bouts']:
                if same(x['a'],a) and same(x['b'],b): return x,False,c
                if same(x['a'],b) and same(x['b'],a): return x,True,c
        return None
    def compute(self,iso,a,b,sa,sb,p_mkt_a,five,ko_a,ko_b,n_a,n_b,rows_a=None,rows_b=None):
        """Returns dict(side,conf,src,asof) or None. src: 'card' | 'tables' | 'est'. rows_* = data-ratings rows from v05_model.proxy() (est only)."""
        po=(p_mkt_a is None)
        hit=self.card_bout(iso,a,b)
        if hit:
            x,sw,c=hit; side=x['side']; side={'a':'b','b':'a'}[side] if sw else side
            return dict(side=side,conf=int(x['conf']),src='card',asof=(c.get('scored_at') or '')[:10],**({'pre_odds':True} if po else {}))
        ta,tb=self.table(a,sa),self.table(b,sb)
        fav_n=((n_a if p_mkt_a>=.5 else n_b) if not po else 99)
        if ta and tb:
            T={k:[ta['rows'][k],tb['rows'][k]] for k in ROWSET if k in ta['rows'] and k in tb['rows']}
            if ratings_edge(T,5 if five else 3)['usable']:
                r=decide(T,five,p_mkt_a,ko_a,ko_b,fav_n if fav_n is not None else 99)
                src='est' if ta.get('est') or tb.get('est') else 'tables'   # prebuild tables stay estimated
                return dict(side=r['side'],conf=r['conf'],src=src,asof=max([x for x in (ta.get('asof'),tb.get('asof')) if x],default=None),**({'pre_odds':True} if po else {}))
        if rows_a and rows_b:
            T={DATA_NAMES[k]:[rows_a[k],rows_b[k]] for k in DATA_NAMES if k in rows_a and k in rows_b}
            r=decide(T,five,p_mkt_a,ko_a,ko_b,fav_n if fav_n is not None else 99)
            return dict(side=r['side'],conf=r['conf'],src='est',asof=None,**({'pre_odds':True} if po else {}))
        return None
def selftest():
    import sys; here=os.path.abspath(os.path.join(HERE,'..'))
    # 1. verbatim-copy check against the analyst's tools when they are on this machine
    for f,lo,hi,mark in (('/workspace/ufc-analyst/backtest/tools/v044.py',53,146,'verbatim copy: v044.py'),):
        if os.path.exists(f):
            src=open(f).read().split('\n')[lo-1:hi]; mine=open(__file__).read()
            assert '\n'.join(src) in mine, 'vendored v044.py block differs from the analyst copy'
            print('vendored ratings_edge identical to analyst v044.py lines',lo,hi)
    T={'striking offence':[8,5],'striking defence':[6,5],'wrestling offence':[5,5],'td defence':[7,5],'subs offence':[5,5],'subs defence':[5,5],'cardio':[7,5],'durability':[6,5],'range':[6,5],'fight iq':[6,5],'kicks':[5,5]}
    r=decide(T,False,.55); print('example',r); assert r['side']=='a' and r['conf']>=50
    r=decide({k:[5,5] for k in T},False,.60); assert r['side']=='a'   # all-level table -> market favourite
    print('selftest ok')
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['selftest']: selftest()
