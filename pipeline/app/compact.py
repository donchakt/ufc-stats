"""Pack app-data.json into compact arrays for the Page and the HTML app.
compact(page=True): card fighters keep 6 fights, other ranked fighters keep 3 (size limit); HTML keeps 6 for everyone."""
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
    def disp_fights(f,keep):
        """UFC last6 plus DWCS bouts for the profile list. Watch / badges still use last6 only."""
        rows=[]
        for x in (f.get('last6') or [])[:keep]:
            rows.append((x[0],x,''))
        for x in (f.get('dwcs') or []):
            rows.append((x[0],x,'DWCS'))
        rows.sort(key=lambda r:r[0],reverse=True)
        # Always keep every DWCS bout (tagged), even if it's older than the last 6 UFC fights.
        return rows
    rows=[]
    for s in slugs:
        f=F[s]; st=f.get('stats') or {}; r=f.get('rating')
        keep=6 if (f['card'] or not page) else 3
        fights=';'.join('|'.join(str(v) for v in [x[0],x[1],x[2],x[3],x[4],x[5],ev(x[6])]+([] if page else [oix(x[1])])+([org] if org else [])) for _,x,org in disp_fights(f,keep))
        rows.append([s,f['name'],f.get('nick') or 0,f['div'].replace(' Division','').replace("Women's ","W ") or 0,f.get('rec') or 0,
            f.get('stance') or 0,num(f.get('ht')) or 0,num(f.get('reach')) or 0,f.get('dob') or f.get('age') or 0,f.get('rank') or 0,f['ufc'],
            [num(st.get(k)) for k in SK] if st else 0,[f.get('ko'),f.get('sub'),f.get('dec'),f.get('r1')] if f.get('ko') is not None else 0,
            [r['ov'],r['g']['STR'],r['g']['WRE'],r['g']['GRA'],r['g']['DEF'],r['g']['CDU'],1 if r['thin'] else 0,1 if r['src']!='data' else 0,r['perf'],r.get('elo') or 0,r.get('res') or 0,r.get('skill') or 0,r.get('rank') or 0,r.get('sos') or 0,1 if r.get('capped') else 0,{'prospect':1,'small':2}.get(r.get('badge'),0)]+([] if page else [[[v for l,v in r['sub'][k]] for k in ('STR','WRE','GRA','DEF','CDU')] if r.get('sub') else 0]) if r else 0,
            fights]+([] if page else [f.get('img') or 0,f.get('lk') or 0]))
    cards=[]
    for e in d['events']:
        def pk(b):   # model pick (picks.py): [side 0/1, conf, locked-at epoch or 0, guards, flag side or -1]
            p_=b.get('pick')
            if not p_: return 0
            lk=int(_dt.datetime.fromisoformat(p_['lock']).timestamp()) if p_.get('lock') else 0
            return [0 if p_['s']=='a' else 1,p_['c'],lk,','.join(p_.get('g') or []),{'a':0,'b':1}.get(p_.get('f'),-1)]   # [4] flagged favourite 0/1, -1 none
        bs=[[b['sec'],b['wc'],IX.get(b['sa'],b['a']),IX.get(b['sb'],b['b']),b['ra'],b['rb'],b.get('est'),b.get('mkt'),
             (b['pick']['pa'] if b.get('pick') else None),b.get('mkt_books'),b.get('mkt_src')]+([] if page else [b.get('odds'),pk(b),b.get('alerts') or 0]) for b in e['bouts']]
        cards.append([e['title'],e['date'],e['venue'],e['times'].get('main-card'),e['times'].get('prelims-card'),e['times'].get('early-prelims'),bs,e.get('iso')]+([] if page else [e.get('gone') or 0,e.get('ts') or 0]))
    rk=[]
    for r in d['rankings']:
        nums=r.get('nums') or [str(i+1) for i in range(len(r['list']))]
        keep=[(IX[x],nums[i] if i<len(nums) else str(i+1)) for i,x in enumerate(r['list']) if x in IX]
        rk.append([r['div'],IX.get(r['champ'],-1) if r['champ'] else -1,[k for k,_ in keep],[int(n) if str(n).isdigit() else n for _,n in keep]])
    news=[[n['date'],n['h'],n['cat'],n['conf'],[IX.get(x,x) for x in n['f']],n['url'],n['src']] for n in d['news']]
    # Fighters to watch: active fighters (last fight within 2 years) on a hot run, from their own fight lists.
    # score = win streak + finish streak + 1 per currently ranked opponent beaten in the streak; halved if idle over a year.
    T=_dt.date.today(); watch=[]
    for s_ in slugs:
        f=F[s_]; L=[x for x in f.get('last6',[]) if x[2]!='NC']
        if not L or not f.get('rating'): continue
        days=(T-_dt.date.fromisoformat(L[0][0])).days
        if days>730: continue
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
        if not (ws>=3 or fin>=3 or (q>=1 and fin>=2)): continue
        sc=(ws+fin+q)*(0.5 if days>365 else 1)
        allw=ws==len(L) and len(L)>=6
        tag=f'{ko} KOs in a row' if ko>=3 else f'{fin} finishes in a row' if fin>=3 else f"{ws}{'+' if allw else ''}W streak"
        if q and ko<3 and fin<3: tag+=f' · {q} ranked'
        watch.append((round(sc,1),-days,IX[s_],tag))
    watch=[[i,t,sc] for sc,_,i,t in sorted(watch,reverse=True)[:10]]
    out=dict(asof=d['asof'],ts=d.get('ts'),**({} if page else {'oasof':d.get('odds_asof'),'rec':d.get('record'),'watch':watch}),mirror_end=d['mirror_end'],fit=d['fit'],ev=EVN,f=rows,cards=cards,rk=rk,news=news)
    return out
if __name__=='__main__':
    for p in (True,False):
        j=json.dumps(compact(p),ensure_ascii=False,separators=(',',':')); print(p,len(j))
