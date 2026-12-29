"""Model toolkit (Dec 8, 2026, tdizzy pt553u): per-fight DISPLAY data that puts every model next to the market so the numbers are tools, not answers.
Called by picks.py for each upcoming bout; the result is stored as bout['tk'] and shown in the app's collapsible 'Model toolkit' panel.
Never changes a pick, a confidence or a model. All inputs are files the Action already has:
  picks.json entries (market no-vig, picks model p_a, v0.4.4 side/conf, r50 p50), v044_analyst.json (tables + notes), toolkit_history.json (past pattern records).
tk keys: m market % for fighter a | p picks model % a | u model used | v [v0.4.4 % a, src 0 est/1 tables/2 card] or None | s stats r50 % a or None
  th [thin a, thin b] ('debut' / 'n UFC' / '') | pat 'FDF' (picks/v0.4.4/stats, F=favourite D=underdog, -=none) | h [n, fav wins, odds-expected fav wins, 1 if live fights were added]
  ed [edges a, edges b] each [[row, own, opp]] top 3 | est 1 if either table is prebuild | tb 0 no table pair | inj/hab [a, b] | na asof of notes [a, b] | me his pick [side, conf|None]
"""
import re
LAB={'striking offence':'Striking offence','striking defence':'Striking defence','wrestling offence':'Wrestling offence','td defence':'Takedown defence','subs offence':'Submission offence','subs defence':'Submission defence',
     'cardio':'Cardio','durability':'Durability','leg-kick defence':'Leg-kick defence','kicks':'Kicks','range':'Range','fight iq':'Fight IQ','top control':'Top control','clinch':'Clinch','scrambles':'Scrambles',
     'footwork':'Footwork','jab':'Jab','body work':'Body work','get-ups':'Get-ups','composure':'Composure'}
def key_of(FLG,name,slug):
    if slug in FLG.T: return slug
    k=FLG.by.get(__import__('v044_flag').nm(name))
    if k: return k
    for kk,v in FLG.T.items():
        if __import__('v044_flag').same(v['name'],name): return kk
    return None
NF=[]   # set by picks.py: unverified news flags from injury_scan.py (display only)
AUTO={}   # set by picks.py: {card iso: {norm name: auto table record}}
def nm_(x):
    import unicodedata; x=unicodedata.normalize('NFKD',str(x)).encode('ascii','ignore').decode().lower(); return re.sub(r'[^a-z]','',x)
def thin(f):
    n=(f or {}).get('ufc')
    try: n=int(n)
    except Exception: return 'debut' if f is not None and not f else ''   # unknown fighter record -> treat as thin only when the fighter row is empty
    return 'debut' if n==0 else (f'{n} UFC' if n<3 else '')
def edges(ra,rb):
    """top 3 table rows where the fighter beats the opponent: [[row label, own, opp]]"""
    out=[]
    for k in ra:
        if k in rb and ra[k]-rb[k]>0: out.append((ra[k]-rb[k],ra[k],rb[k],k))
    out.sort(key=lambda x:(-x[0],x[3]))
    return [[LAB.get(k,k.title()),o,p] for d,o,p,k in out[:3]]
def code(side,fav):
    return '-' if side is None else ('F' if side==fav else 'D')
def build(b,v,F,FLG,TH,live,mine=None):
    """b = app bout, v = picks.json entry (may be None), F = fighters, FLG = v044_flag.Flag, TH = toolkit_history.json, live = {combo key: [n, fav_w, exp]} newer graded fights."""
    fa,fb=F.get(b.get('sa')) or {},F.get(b.get('sb')) or {}
    od=b.get('odds') or [None]*10; pm=od[9] if len(od)>9 and od[9] is not None else b.get('mkt')
    p50=b.get('p50'); tk=dict(m=None if pm is None else round(pm),s=None if p50 is None else round(p50),p=None,u=None,v=None,th=[thin(fa) if fa else 'debut',thin(fb) if fb else 'debut'])
    if p50 is None and b.get('p50_debut') is not None:   # debut bout: show the r50 number kept apart for display (stats50_step.py), tagged 'debut' in the app
        tk['s']=round(b['p50_debut']); tk['sd']=1
    v4=(v.get('v44') if v and v.get('side') else None) or b.get('_v44')
    v4i=(v.get('v44i') if v and v.get('side') else None) or b.get('_v44i')
    if v and v.get('side'):
        tk['p']=round(100*v['p_a']); tk['u']=v.get('used')
    if v4:
        tk['v']=[v4['conf'] if v4['side']=='a' else 100-v4['conf'],{'est':0,'tables':1,'card':2,'auto':3}.get(v4['src'],0)]
        if v4.get('pre_odds'): tk['po']=1
    elif v4i:
        tk['vi']=['thin',v4i]   # 'insufficient data' (debut etc.) - no number, never a guess
    # agreement pattern + its past record
    if pm is not None and pm!=50 and v and v.get('side') and tk['v']:
        fav='a' if pm>50 else 'b'; v4s=v['v44']['side']
        rs=None if p50 is None or p50==50 else ('a' if p50>50 else 'b')
        c=code(v['side'],fav)+code(v4s,fav)+code(rs,fav); tk['pat']=c
        key='|'.join({'F':'Fav','D':'Dog','-':'none'}[x] for x in c); base=(TH.get('combos') or {}).get(key)
        add=live.get(key)
        if base or add:
            n,fw,ex=[(base or [0,0,0])[i]+(add or [0,0,0])[i] for i in range(3)]
            tk['h']=[n,fw,round(ex,1),1 if add else 0]
    # table-row edges, notes
    ka,kb=key_of(FLG,b['a'],b.get('sa')),key_of(FLG,b['b'],b.get('sb'))
    ta,tb=FLG.T.get(ka) if ka else None,FLG.T.get(kb) if kb else None
    N=FLG.D.get('notes') or {}
    if ta and tb:
        tk['ed']=[edges(ta['rows'],tb['rows']),edges(tb['rows'],ta['rows'])]; tk['est']=1 if (ta.get('est') or tb.get('est')) else 0
        tk['tr']=[[LAB.get(r,r.title()),ta['rows'].get(r),tb['rows'].get(r),'',''] for r in LAB if r in ta['rows'] or r in tb['rows']]
    else:
        tk['tb']=0
        AT=(AUTO.get(b.get('_iso') or '') or {})
        ra,rb=AT.get(nm_(fa.get('mirror') or b['a'])),AT.get(nm_(fb.get('mirror') or b['b']))
        if ra and rb:   # auto (stats-built) tables + per-field analyst overrides: edges on scored fields only (missing = not shown, never a guess)
            da={r:x['v'] for r,x in ra['rows'].items() if x['v'] is not None}; db={r:x['v'] for r,x in rb['rows'].items() if x['v'] is not None}
            tk['ed']=[edges(da,db),edges(db,da)]; tk.pop('tb'); tk['ae']=[0 if ra.get('reviewed') else 1,0 if rb.get('reviewed') else 1]
            tk['vr']=[[t['counts']['auto-stats'],t['counts']['analyst'],t['counts']['missing'],int(bool(t.get('reviewed')))] for t in (ra,rb)]   # field counts per fighter
            tk['mr']=[[r for r,x in t['rows'].items() if x['v'] is None and not t.get('reviewed')] for t in (ra,rb)]   # fields still to fill
            sc=lambda t,x:'' if t.get('reviewed') else ('a' if x['src']=='auto-stats' else 'm' if x['src']=='missing' else 'r')
            tk['tr']=[[LAB.get(r,r.title()),ra['rows'][r]['v'],rb['rows'][r]['v'],sc(ra,ra['rows'][r]),sc(rb,rb['rows'][r])] for r in ra['rows']]   # full table: None = dash; chips only before review
            if tk['v'] is None and 'vi' not in tk: tk['vi']=['odds','needs betting odds first (the market is one v0.4.4 input)']
        elif tk['v'] is None and 'vi' not in tk and 'debut' in tk['th']: tk['vi']=['thin','UFC debut: no UFC stats to build a table from']
    na,nb=N.get(ka) or {},N.get(kb) or {}
    tk['inj']=[na.get('inj') or [],nb.get('inj') or []]; tk['hab']=[na.get('hab') or [],nb.get('hab') or []]
    tk['na']=[na.get('asof'),nb.get('asof')]
    if not any(tk['inj'][0]+tk['inj'][1]): tk.pop('inj')
    if not any(tk['hab'][0]+tk['hab'][1]): tk.pop('hab'); tk.pop('na')
    nf=[]
    for x in NF:   # 'Unverified news flags': kept apart from the analyst's confirmed injury notes (tk['inj']); [side 0/1, headline, sentence, source, date, url, rumour 0/1]
        if x.get('card')!=b.get('_iso'): continue
        sd=0 if x['key'] in (b.get('sa'),) or (not b.get('sa') and x['name']==b['a']) else 1 if x['key'] in (b.get('sb'),) or (not b.get('sb') and x['name']==b['b']) else None
        if sd is not None and x.get('url','').startswith('http') and x.get('date'): nf.append([sd,x['h'],x.get('s',''),x['src'],x['date'],x['url'],1 if x.get('rumour') else 0])
    if nf: tk['nf']=sorted(nf,key=lambda y:y[4],reverse=True)[:6]
    if mine: tk['me']=[mine['side'],mine.get('conf')]
    return tk
