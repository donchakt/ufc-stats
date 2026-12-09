"""Automated injury / withdrawal news scan (Dec 8, 2026, UFA-62, tdizzy pt557u). DISPLAY ONLY: never feeds a model, never merged into
the analyst's confirmed notes. Shown in the Model toolkit as "Unverified news flags" (source, date, link; 'rumour' label when hedged).
Sources: the public RSS feeds fetch_news.py already downloads this run (UFC.com, MMA Fighting, MMA Mania, Sherdog, Bloody Elbow; robots.txt
allows them, no extra requests) + ESPN MMA RSS (one request; robots.txt allows /espn/rss/; a non-200/bot-check answer is skipped).
MMA Junkie's feed answers HTTP 402 (payment required) so it is NOT used. Only headline + RSS summary text is read; article pages are never fetched.
Precision first (when in doubt, drop):
  * a flag needs the fighter's FULL name, or his surname when it is unique in the app's ~800-fighter roster AND the same sentence names his
    opponent or his card, in the SAME sentence as an injury keyword, within WIN words of it;
  * 'replaces / steps in for / in place of' flag only the fighter named AFTER the phrase (the injured one), never the replacement;
  * negations / old-injury context (not injured, denies, cleared, healthy, recovered, returns from injury, rumours false...) drop the sentence;
  * article date must be after the fighter's last fight and not in the future (max MAX_DAYS old); link + date required on every flag;
  * deduped per fighter by link and near-identical headline.
Rumour words (reportedly, rumour, sources, unconfirmed, allegedly, expected to, could, may...) add the 'rumour' label.
Guards: items accumulate in news_scan_archive.json (committed); a feed that failed this run adds nothing but old items stay; if NO feed parsed
or the self-test fails, the previous news_flags.json is kept untouched. Everything skipped is logged to cache/injury_scan_report.json.
Usage: injury_scan.py            (pipeline step)      injury_scan.py --self-test   (precision/recall on tests/injury_scan_cases.json)"""
import os,re,sys,json,html,time,subprocess,unicodedata,email.utils,datetime as dt
from difflib import SequenceMatcher
HERE=os.path.dirname(os.path.abspath(__file__)); C=HERE+'/cache/'
ARCH=HERE+'/news_scan_archive.json'; OUT=HERE+'/news_flags.json'; REP=C+'injury_scan_report.json'; CASES=HERE+'/tests/injury_scan_cases.json'
UA='Mozilla/5.0 (compatible; ufc-stats-fan-app/1.0; +https://github.com/donchakt/ufc-stats)'
FEEDS=[('UFC.com','ufccom'),('MMA Fighting','mmafighting'),('MMA Mania','mmamania'),('Sherdog','sherdog'),('Bloody Elbow','bloodyelbow')]   # files written by fetch_news.py
EXTRA=[('ESPN MMA','espn','https://www.espn.com/espn/rss/mma/news')]
MAX_DAYS=120; KEEP_DAYS=200; WIN=14
KW=re.compile(r"\b(injur(?:y|ies|ed)|surgery|surgeries|withdr(?:aws|ew|awn|awal)|pull(?:s|ed)? out|out of (?:the|his|her|their) (?:fight|bout|card|event)|forced out|"
              r"torn (?:acl|mcl|pcl|meniscus|ligaments?|muscle|pec\w*|bicep\w*|tricep\w*|tendon|labrum|rotator|achilles|hamstring|calf|groin)|tears? (?:his|her|an?|the)|ruptured?|"
              r"broken (?:hand|foot|arm|nose|jaw|leg|ribs?|orbital|toe|finger|thumb|wrist|ankle|fibula|tibia|bone|collarbone|elbow)|fractur(?:e|ed)|medical(?:ly)? (?:suspension|suspended|issue|reasons)|hospitali[sz]ed|"
              r"concussion|staph|illness|sick|scratched|ruled out|off the card|bout (?:is )?(?:off|scrapped|cancell?ed)|"
              r"replaced|replaces|replacing|steps? in for|in place of|out (?:with|due to)|not medically cleared)\b",re.I)
REPL=re.compile(r"\b(replaces|replacing|steps? in for|in place of|stepping in for)\b",re.I)
NEG=re.compile(r"\b(not injured|no injur\w*|isn'?t injured|wasn'?t injured|denies|denied|deny|dismiss\w*|shoots? down|false|fake|healthy|"
               r"cleared|recover(?:ed|y from)|returns? from|returning from|comeback from|back from|after (?:his|her|a|the) (?:injury|surgery)|"
               r"injury[- ]free|fully fit|rehab(?:bed)?|years? ago|in (?:19|20)\d\d|dies|died|death|passed away)\b",re.I)
OPPREF=re.compile(r"\b(opponent|foe|rival|prospect|challenger|teammate|training partner|coach|replacement|counterpart|undefeated|champion)\b",re.I)
AGAINST=re.compile(r"\b(against|vs\.?|versus|facing|faces|face|beat|beats|defeated|defeats|draws|meets|opposite)\s+(?:[a-z'\-]+\s+){0,1}$",re.I)
RUM=re.compile(r"\b(reportedly|report(?:s|ed)? (?:say|that|suggest)|rumou?r\w*|sources?|unconfirmed|allegedly|expected to|could|may|might|"
               r"speculat\w*|expects?|^report\b|\breports?:|according to|per (?:a )?report|believed to|hint\w*|teases?|concerns?|may (?:be|have|miss|not)|questions?|scare)\b",re.I)
def fold(s): return unicodedata.normalize('NFKD',(s or '').replace('\u2019',"'").replace('\u2018',"'").replace('\u201c','"').replace('\u201d','"')).encode('ascii','ignore').decode().lower()
def clean(s): return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',html.unescape(re.sub(r'<!\[CDATA\[(.*?)\]\]>',r'\1',s or '',flags=re.S))))).strip()
def toks(s): return re.findall(r"[a-z0-9']+",fold(s))
def sentences(t): return [x.strip() for x in re.split(r'(?<=[.!?])\s+(?=[A-Z"\'])|\s+[|\u2014-]\s+|\n',t or '') if x.strip()]
def parse_feed(src,path):
    t=open(path,errors='ignore').read(); out=[]
    for it in re.findall(r'<(?:item|entry)\b.*?</(?:item|entry)>',t,re.S):
        g=lambda tag:(lambda m:m.group(1) if m else '')(re.search(r'<'+tag+r'\b[^>]*>(.*?)</'+tag+'>',it,re.S))
        link=clean(g('link')) or (lambda m:m.group(1) if m else '')(re.search(r'<link[^>]+href="([^"]+)"',it))
        ds=clean(g('pubDate') or g('published') or g('updated') or g('dc:date'))
        try: d=email.utils.parsedate_to_datetime(ds).date()
        except Exception:
            try: d=dt.date.fromisoformat(ds[:10])
            except Exception: d=None
        out.append(dict(src=src,title=clean(g('title')),desc=clean(g('description') or g('summary'))[:600],url=link,date=d.isoformat() if d else None))
    return out
# ---------------- matching ----------------
def name_pat(n):
    t=toks(n); return re.compile(r"\b"+r"[\s\-']+".join(map(re.escape,t))+r"(?:'s)?\b") if t else None
def word_pos(text,m): return len(toks(text[:m.start()]))
def match_sentence(sent,ftr,unique_sur):
    """ftr = dict(name, opp, card_terms). Returns (keyword, rumour) if this sentence flags this fighter, else None."""
    s=fold(sent); k=list(KW.finditer(s))
    if not k or NEG.search(s): return None
    full=name_pat(ftr['name']).search(s); hit=full
    if not hit:
        sur=toks(ftr['name'])[-1]
        if not unique_sur.get(sur) or len(sur)<4: return None
        m=re.search(r"\b"+re.escape(sur)+r"(?:'s)?\b",s)
        if not m: return None
        opp=name_pat(ftr['opp']) if ftr.get('opp') else None; oppsur=toks(ftr['opp'])[-1] if ftr.get('opp') else None
        ctx=(opp and opp.search(s)) or (oppsur and re.search(r"\b"+re.escape(oppsur)+r"\b",s)) or any(c in s for c in ftr.get('card_terms',[]))
        if not ctx: return None
        hit=m
    hp=word_pos(s,hit); best=None
    if AGAINST.search(s[:hit.start()]): return None   # 'against / vs / draws X' -> X is the opponent, not the injured fighter
    me=set(toks(ftr['name'])); own=[(hit.start(),hit.end())]
    if full: own.append((full.start(),full.end()))
    others=[word_pos(s,m) for n in ftr.get('others',()) for m in n.finditer(s) if not any(a<=m.start()<b for a,b in own) and fold(m.group(0)).split()[-1].replace("'s",'') not in me]
    for km in k:
        kp=word_pos(s,km)
        if REPL.match(km.group(0)):
            if not (0<hp-kp<=6): continue   # 'X replaces Y': only Y (named right after the phrase) is the injured one
        elif abs(kp-hp)>WIN: continue
        else:
            if any(abs(kp-op)<abs(kp-hp) for op in others): continue   # another named fighter is closer to the keyword: it is about him
            lo,hi=sorted((hp,kp)); between=' '.join(toks(s)[lo+1:hi])
            if OPPREF.search(between): continue   # 'X demands proof after undefeated prospect pulls out' -> about someone else
        best=km.group(0); break
    if not best: return None
    # the replacement himself: 'Y ... replaced by X' -> X is not injured
    if re.search(r"replaced by\s+(?:[a-z'\-]+\s+){0,3}"+re.escape(toks(ftr['name'])[-1]),s): return None
    return best,bool(RUM.search(s))
ROSTER=[]   # compiled full-name patterns of every app fighter (main() fills it); used to attribute a keyword to the nearest named fighter
def others_in(s):
    """every roster fighter named in s (full name, or surname alone) -> compiled patterns; used to attribute a keyword to the nearest name"""
    tk=set(re.findall(r"[a-z0-9]+",s)); return [p for last,p in ROSTER if last in tk]+[re.compile(r"\b"+re.escape(last)+r"\b") for last,p in ROSTER if last in tk]
def scan(items,fighters,unique_sur,today):
    flags=[]; skipped=[]
    for it in items:
        if not it.get('url','').startswith('http') or not it.get('date'): skipped.append(['no link/date',it.get('title','')[:80]]); continue
        d=dt.date.fromisoformat(it['date'])
        if d>today+dt.timedelta(days=1): skipped.append(['future date',it['title'][:80]]); continue
        sents=[it['title']]+sentences(it.get('desc',''))
        for f in fighters:
            if f.get('last') and d<=dt.date.fromisoformat(f['last']): continue
            if (today-d).days>MAX_DAYS: continue
            for si,sn in enumerate(sents):
                r=match_sentence(sn,dict(f,others=others_in(fold(sn))+f.get('extra_others',[])),unique_sur)
                if r:
                    flags.append(dict(key=f['key'],name=f['name'],card=f.get('card'),h=it['title'][:200],s=(sn[:220] if si else ''),src=it['src'],date=it['date'],url=it['url'],kw=r[0],rumour=r[1])); break
    # dedupe per fighter: same link, or near-identical headline (keep the earliest; merge source names)
    out=[]
    for x in sorted(flags,key=lambda x:x['date']):
        dup=next((y for y in out if y['key']==x['key'] and (y['url']==x['url'] or SequenceMatcher(None,fold(y['h']),fold(x['h'])).ratio()>.8)),None)
        if dup:
            if x['src'] not in dup['src']: dup['src']+=' + '+x['src']
            dup['rumour']=dup['rumour'] and x['rumour']; continue
        out.append(x)
    return out,skipped
# ---------------- self-test ----------------
def self_test(verbose=False):
    T=json.load(open(CASES)); tp=fp=fn=tn=0; bad=[]
    for c in T['cases']:
        ROSTER[:]=[(toks(n)[-1],name_pat(n)) for n in c['fighters']+c.get('others',[])]
        fs=[dict(key=n,name=n,opp=c.get('opp',{}).get(n),card_terms=[fold(x) for x in c.get('card_terms',[])],last=None) for n in c['fighters']]
        us={toks(n)[-1]:True for n in c['fighters']}; us.update({k:False for k in c.get('ambiguous_surnames',[])})
        got,_=scan([dict(src='test',title=c['title'],desc=c.get('desc',''),url='https://example.org/x',date=T['date'])],fs,us,dt.date.fromisoformat(T['date']))
        g={x['key'] for x in got}; e=set(c['expect'])
        for n in c['fighters']:
            if n in g and n in e: tp+=1
            elif n in g: fp+=1; bad.append(['FALSE FLAG',n,c['title']])
            elif n in e: fn+=1; bad.append(['missed',n,c['title']])
            else: tn+=1
        for x in got:
            want=c.get('rumour')
            if want is not None and x['rumour']!=want: bad.append(['rumour label',x['name'],c['title']])
    prec=tp/(tp+fp) if tp+fp else 1.0; rec=tp/(tp+fn) if tp+fn else 1.0
    res=dict(cases=len(T['cases']),tp=tp,fp=fp,fn=fn,tn=tn,precision=round(prec,3),recall=round(rec,3),problems=bad)
    if verbose: print(json.dumps(res,indent=1))
    return res
# ---------------- pipeline step ----------------
def main():
    today=dt.date.today(); rep=dict(run=dt.datetime.now().isoformat(timespec='seconds'),feeds={},skipped=[],kept_last_good=False)
    st=self_test(); rep['self_test']={k:st[k] for k in ('cases','precision','recall','fp','fn')}
    if st['fp'] or any(p[0]=='rumour label' for p in st['problems']):
        rep['kept_last_good']=True; rep['why']='self-test failed: '+repr(st['problems'][:5]); json.dump(rep,open(REP,'w'),indent=1); print('injury scan: SELF-TEST FAILED, kept last news_flags.json',st['problems'][:5]); return 0
    nr=json.load(open(C+'news_report.json')) if os.path.exists(C+'news_report.json') else {}
    fresh=[]
    for src,fn in FEEDS:   # only feeds fetch_news.py fetched OK this run (a failed fetch leaves an error page in the cache file)
        p=C+'news/'+fn+'.xml'
        if not str(nr.get(src,'')).startswith('ok') or not os.path.exists(p) or time.time()-os.path.getmtime(p)>6*3600: rep['feeds'][src]='skipped (not fetched OK this run: '+str(nr.get(src,'no report'))+')'; continue
        try: its=parse_feed(src,p); fresh+=its; rep['feeds'][src]=f'ok {len(its)} items'
        except Exception as ex: rep['feeds'][src]='parse failed '+repr(ex)[:100]
    for src,fn,url in EXTRA:
        p=C+'news/'+fn+'.xml'
        r=subprocess.run(['curl','-s','-L','-m','30','-A',UA,'-o',p,'-w','%{http_code}',url],capture_output=True,text=True); time.sleep(1)
        if r.stdout!='200': rep['feeds'][src]=f'skipped HTTP {r.stdout}'; continue
        try: its=parse_feed(src,p); fresh+=its; rep['feeds'][src]=f'ok {len(its)} items'
        except Exception as ex: rep['feeds'][src]='parse failed '+repr(ex)[:100]
    A=json.load(open(ARCH)) if os.path.exists(ARCH) else dict(items=[])
    seen={x['url'] for x in A['items']}; added=0
    for it in fresh:   # archive only items that contain an injury keyword somewhere (small, committed)
        if it['url'] and it['date'] and it['url'] not in seen and KW.search(fold(it['title']+' '+it['desc'])):
            A['items'].append(it); seen.add(it['url']); added+=1
    A['items']=[x for x in A['items'] if (today-dt.date.fromisoformat(x['date'])).days<=KEEP_DAYS]
    rep['archive']=dict(added=added,total=len(A['items']))
    if not any(str(v).startswith('ok') for v in rep['feeds'].values()): rep['note']='no feed parsed this run: flags rebuilt from the archive only'
    D=json.load(open(HERE+'/app-data.json')); F=D['fighters']
    sur={}
    for f in F.values():
        t=toks(f.get('name','')); 
        if t: sur[t[-1]]=sur.get(t[-1],0)+1
    unique={k:v==1 for k,v in sur.items()}
    ROSTER[:]=[(toks(f['name'])[-1],name_pat(f['name'])) for f in F.values() if toks(f.get('name',''))]
    fighters=[]
    for e in D['events']:
        if not e.get('ts') or e['ts']<time.time()-6*3600: continue
        terms=[fold(e['title'].split(':')[0])]
        for b in e['bouts']:
            for me,op,sl in ((b['a'],b['b'],b.get('sa')),(b['b'],b['a'],b.get('sb'))):
                l6=(F.get(sl) or {}).get('last6') or []
                fighters.append(dict(key=sl or fold(me),name=me,opp=op,card=e['iso'],card_terms=terms,last=(l6[0][0] if l6 else None)))
    flags,sk=scan(A['items'],fighters,unique,today); rep['skipped']=sk[:50]
    good=[x for x in flags if x['url'].startswith('http') and re.match(r'\d{4}-\d\d-\d\d$',x['date'])]
    out=dict(generated=rep['run'],note='UNVERIFIED automated headline matches - display only, never a model input',flags=good)
    tmp=OUT+'.tmp'; json.dump(out,open(tmp,'w'),indent=0,ensure_ascii=False); json.load(open(tmp)); os.replace(tmp,OUT)
    tmp=ARCH+'.tmp'; json.dump(A,open(tmp,'w'),indent=0,ensure_ascii=False); json.load(open(tmp)); os.replace(tmp,ARCH)
    rep['flags']=len(good); json.dump(rep,open(REP,'w'),indent=1)
    print('injury scan:',json.dumps({k:rep[k] for k in ('feeds','archive','flags','self_test')}))
    return 0
if __name__=='__main__':
    if sys.argv[1:2]==['--self-test']: r=self_test(True); sys.exit(0 if r['fp']==0 else 1)
    sys.exit(main())
