"""Pack app-data.json into compact arrays for the Page and the HTML app.
compact(page=True): card fighters keep 6 fights, other ranked fighters keep 3 (size limit); HTML keeps every UFC fight (profile shows the last 6 + a 'show more' toggle)."""
import json,os
HERE=os.path.dirname(os.path.abspath(__file__))
SK=['slpm','acc','sapm','def','tdavg','tdacc','tddef','subavg']
def num(x):
    if x is None: return None
    return int(x) if float(x).is_integer() else x
def compact(page=True):
    d=json.load(open(HERE+'/app-data.json'))
    F=d['fighters']; slugs=list(F.keys()); IX={s:i for i,s in enumerate(slugs)}
    EVN=[]; eix={}
    def ev(n):
        if n not in eix: eix[n]=len(EVN); EVN.append(n)
        return eix[n]
    import re as _re, unicodedata as _ud, datetime as _dt
    def nrm(x): return ' '.join(_re.sub(r'[^a-z ]',' ',_ud.normalize('NFKD',str(x or '')).encode('ascii','ignore').decode().lower()).split())
    NM={}   # opponent name -> fighter index (app name and UFCStats name), for tappable opponents in the fight lists
    for s_ in slugs:
        for nm_ in (F[s_]['name'],F[s_].get('mirror')):
            if nm_: NM.setdefault(nrm(nm_),IX[s_])
    def oix(n): return NM.get(nrm(n),'')
    # Register UFC event names first so adding DWCS labels does not reshuffle existing indices.
    for s_ in slugs:
        for x in (F[s_].get('last6') or []):
            ev(x[6])
    for s_ in slugs:   # older fights (full history) get their event names after the last6 ones, so existing indices stay put
        for x in (F[s_].get('hist') or []):
            ev(x[6])
    def disp_fights(f,keep):
        """UFC last6 plus DWCS bouts for the profile list. Watch / badges still use last6 only."""
        rows=[]
        src=(f.get('hist') or f.get('last6') or []) if not page else (f.get('last6') or [])   # HTML app: every UFC fight (profile shows 6 + 'show more')
        for x in src[:keep]:
            rows.append((x[0],x,''))
        for x in (f.get('dwcs') or []):
            rows.append((x[0],x,'DWCS'))
        rows.sort(key=lambda r:r[0],reverse=True)
        # Always keep every DWCS bout (tagged), even if it's older than the last 6 UFC fights.
        return rows
    rows=[]
    for s in slugs:
        f=F[s]; st=f.get('stats') or {}; r=f.get('rating')
        keep=10**6 if not page else 6 if f['card'] else 3   # HTML app keeps every UFC fight; the Page keeps 6 / 3
        fights=';'.join('|'.join(str(v) for v in [x[0],x[1],x[2],x[3],x[4],x[5],ev(x[6])]+([] if page else [oix(x[1])])+([org] if org else [])) for _,x,org in disp_fights(f,keep))
        rows.append([s,f['name'],f.get('nick') or 0,f['div'].replace(' Division','').replace("Women's ","W ") or 0,f.get('rec') or 0,
            f.get('stance') or 0,num(f.get('ht')) or 0,num(f.get('reach')) or 0,f.get('dob') or f.get('age') or 0,f.get('rank') or 0,f['ufc'],
            [num(st.get(k)) for k in SK] if st else 0,[f.get('ko'),f.get('sub'),f.get('dec'),f.get('r1')] if f.get('ko') is not None else 0,
            [r['ov'],r['g']['STR'],r['g']['WRE'],r['g']['GRA'],r['g']['DEF'],r['g']['CDU'],1 if r['thin'] else 0,1 if r['src']!='data' else 0,r['perf'],r.get('elo') or 0,r.get('res') or 0,r.get('skill') or 0,r.get('rank') or 0,r.get('sos') or 0,1 if r.get('capped') else 0,{'prospect':1,'small':2}.get(r.get('badge'),0)]+([] if page else [[[v for l,v in r['sub'][k]] for k in ('STR','WRE','GRA','DEF','CDU')] if r.get('sub') else 0]) if r else 0,
            fights]+([] if page else [f.get('img') or 0,f.get('lk') or 0]))
    cards=[]
    for e in d['events']:
        def pk(b):   # model pick (picks.py): [side 0/1, conf, locked-at epoch or 0, guards, flag side or -1, v0.4.4-disagrees [side, conf, src 0 est/1 tables/2 card] or 0]
            p_=b.get('pick')
            if not p_: return 0
            lk=int(_dt.datetime.fromisoformat(p_['lock']).timestamp()) if p_.get('lock') else 0
            return [0 if p_['s']=='a' else 1,p_['c'],lk,','.join(p_.get('g') or []),{'a':0,'b':1}.get(p_.get('f'),-1),([0 if p_['v44']['s']=='a' else 1,p_['v44']['c'],{'est':0,'tables':1,'card':2,'auto':3}.get(p_['v44']['r'],0)] if p_.get('v44') else 0)]   # [4] flagged favourite 0/1, -1 none; [5] v0.4.4 disagrees. Bout row index 15 = Model toolkit (toolkit.py) or 0
        def hitpack(b):
            """[a, b, pool_of, p_solid, p_hittable, p95] for the fight-detail hittability card. 0 if missing."""
            h=b.get('hit')
            if not h: return 0
            def side(s):
                x=h.get(s) or {}
                if not x.get('valid'):
                    return [None,0,x.get('head') or 0,0]
                return [x.get('hit'),x.get('label') or 0,x.get('head') or 0,1]
            return [side('a'),side('b'),h.get('pool_of') or 0,h.get('p_solid'),h.get('p_hittable'),h.get('p95')]
        bs=[[b['sec'],b['wc'],IX.get(b['sa'],b['a']),IX.get(b['sb'],b['b']),b['ra'],b['rb'],b.get('est'),b.get('mkt'),
             (b['pick']['pa'] if b.get('pick') else None),b.get('mkt_books'),b.get('mkt_src')]+([] if page else [b.get('odds'),pk(b),b.get('alerts') or 0,hitpack(b),b.get('tk') or 0]) for b in e['bouts']]
        cards.append([e['title'],e['date'],e['venue'],e['times'].get('main-card'),e['times'].get('prelims-card'),e['times'].get('early-prelims'),bs,e.get('iso')]+([] if page else [e.get('gone') or 0,e.get('ts') or 0]))
    rk=[]
    for r in d['rankings']:
        nums=r.get('nums') or [str(i+1) for i in range(len(r['list']))]
        keep=[(IX[x],nums[i] if i<len(nums) else str(i+1)) for i,x in enumerate(r['list']) if x in IX]
        rk.append([r['div'],IX.get(r['champ'],-1) if r['champ'] else -1,[k for k,_ in keep],[int(n) if str(n).isdigit() else n for _,n in keep]])
    news=[[n['date'],n['h'],n['cat'],n['conf'],[IX.get(x,x) for x in n['f']],n['url'],n['src']] for n in d['news']]
    # Fighters to watch (20): rising title-shot contenders, never current or interim champions.
    # Chosen automatically each week from official rankings + recent form, win streaks, quality wins
    # and an upward form trend in each fighter's own last-6 list. Display only; not a model input.
    T=_dt.date.today(); watch=[]
    champ=set()
    for r in d.get('rankings') or []:
        if r.get('champ'): champ.add(r['champ'])
    def is_champ(s_,f):
        rk=str(f.get('rank') or '')
        if s_ in champ: return True
        return bool(_re.search(r'\b((interim\s+)?champion)\b', rk, _re.I))
    def rank_n(f):
        rk=str(f.get('rank') or '')
        if is_champ('',f): return None
        m=_re.search(r'#(\d+)', rk)
        return int(m.group(1)) if m else None
    # upcoming-card bonus
    on_card=set()
    for e in d.get('events') or []:
        for b in e.get('bouts') or []:
            for k in ('sa','sb'):
                if b.get(k): on_card.add(b[k])
    by_div={}
    for s_ in slugs:
        f=F[s_]
        if is_champ(s_,f): continue
        L=[x for x in f.get('last6',[]) if x[2]!='NC']
        if not L or not f.get('rating'): continue
        days=(T-_dt.date.fromisoformat(L[0][0])).days
        if days>547: continue   # idle 18+ months: not a current riser
        ws=0; fin=0; ko=0; q=0; fin_on=ko_on=True
        for x in L:
            if x[2]!='W': break
            ws+=1; m=str(x[3]); isko='KO' in m; isf=isko or 'SUB' in m
            if fin_on and isf: fin+=1
            else: fin_on=False
            if ko_on and isko: ko+=1
            else: ko_on=False
            o_=oix(x[1])
            if o_!='' and F[slugs[o_]].get('rank'): q+=1
        last3=L[:3]; prev3=L[3:6]
        w3=sum(1 for x in last3 if x[2]=='W')
        p3=sum(1 for x in prev3 if x[2]=='W')
        trend=w3-(p3 if prev3 else 1)   # recent form vs earlier form
        rn=rank_n(f)
        last_w=L[0][2]=='W'
        # must look like a title-path or fast-rising fighter
        rising_unranked=(rn is None and ws>=3 and days<=365)
        in_mix=(rn is not None and (ws>=2 or w3>=2 or (last_w and rn<=8)))
        if not (rising_unranked or in_mix): continue
        sc=0.0
        sc+=1.2*min(ws,6)
        sc+=0.8*fin
        sc+=1.5*q
        sc+=2.0 if w3==3 else (0.8 if w3==2 else 0)
        sc+=1.2*trend
        sc+=0.5 if last_w else -2.0
        if rn==1: sc+=7
        elif rn in (2,3): sc+=6
        elif rn in (4,5): sc+=5
        elif rn is not None and rn<=8: sc+=3.5
        elif rn is not None: sc+=2
        elif rising_unranked: sc+=2.5
        if s_ in on_card: sc+=1
        if days>365: sc*=0.5
        elif days>270: sc*=0.75
        allw=ws==len(L) and len(L)>=6
        tag=(f'{ko} KOs in a row' if ko>=3 else f'{fin} finishes in a row' if fin>=3
             else f"{ws}{'+' if allw else ''}W streak" if ws>=3
             else (f'#{rn}' if rn else 'Rising'))
        if rn and ws>=3: tag=f'#{rn} · {tag}' if not tag.startswith('#') else tag
        elif rn and ws<3: tag=f'#{rn}'+(f' · {w3}/3' if w3 else '')
        if q and 'ranked' not in tag and ko<3 and fin<3 and ws>=3: tag+=f' · {q} ranked'
        div=(f.get('div') or 'Unknown').replace(' Division','')
        by_div.setdefault(div,[]).append((round(sc,2),-days,IX[s_],tag,div))
    # soft cap of 3 per division so the strip is not one weight class, then top 20
    picked=[]
    for _div,drows in by_div.items():
        drows.sort(reverse=True)
        picked.extend(drows[:3])
    picked.sort(reverse=True)
    if len(picked)<20:
        rest=[]
        have={i for _,_,i,_,_ in picked}
        for drows in by_div.values():
            for row in drows:
                if row[2] not in have: rest.append(row)
        rest.sort(reverse=True)
        picked.extend(rest[:20-len(picked)])
        picked.sort(reverse=True)
    watch=[[i,tg,sc] for sc,_,i,tg,_ in picked[:20]]
    info=d.get('rank_meta') or {}
    rkinfo={k:info[k] for k in ('fetched_at','checked','fetched_ok','used_cache','age_days','stale','stale_after_days','warnings') if k in info} or None
    hm=d.get('hit') or {}
    hit=None if page else dict(min_head=hm.get('min_head'),asof=hm.get('asof')) if hm else None
    out=dict(asof=d['asof'],ts=d.get('ts'),**({} if page else {'oasof':d.get('odds_asof'),'rec':d.get('record'),'watch':watch}),mirror_end=d['mirror_end'],fit=d['fit'],ev=EVN,f=rows,cards=cards,rk=rk,rkinfo=rkinfo,news=news,**({} if not hit else {'hit':hit}))
    return out
if __name__=='__main__':
    for p in (True,False):
        j=json.dumps(compact(p),ensure_ascii=False,separators=(',',':')); print(p,len(j))
