"""Fetch Dana White's Contender Series results from public Wikipedia season pages
into app/cache/dwcs/ and write cache/dwcs.json.

Display only: this file is not a model input. build_app_data.py attaches these bouts
to fighter profiles for the previous-fight list; last6, ufc counts, stats, ratings,
picks, and hittability stay UFC-only.

Pages (2017 onward): seasons 1–10 and Brazil. Cached; re-downloaded when older than
MAX_AGE_H hours (default 20) or with --refresh. ~0.5 s between requests, identifying
user agent. If a page fails or a parse looks too thin, any previous dwcs.json is kept.
"""
import re,os,sys,time,json,html,unicodedata,subprocess,datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__)); C=HERE+'/cache/'; D=C+'dwcs/'
os.makedirs(D,exist_ok=True)
REF='--refresh' in sys.argv
MAX_AGE_H=float(os.environ.get('DWCS_MAX_AGE_H','20'))
UA='Mozilla/5.0 (compatible; ufc-stats-fan-app/1.0; +https://github.com/donchakt/ufc-stats)'
BASE='https://en.wikipedia.org/wiki/'
PAGES=[
    ('season-1','Dana_White%27s_Contender_Series_season_1',1),
    ('season-2','Dana_White%27s_Contender_Series_season_2',2),
    ('season-3','Dana_White%27s_Contender_Series_season_3',3),
    ('season-4','Dana_White%27s_Contender_Series_season_4',4),
    ('season-5','Dana_White%27s_Contender_Series_season_5',5),
    ('season-6','Dana_White%27s_Contender_Series_season_6',6),
    ('season-7','Dana_White%27s_Contender_Series_season_7',7),
    ('season-8','Dana_White%27s_Contender_Series_season_8',8),
    ('season-9','Dana_White%27s_Contender_Series_season_9',9),
    ('season-10','Dana_White%27s_Contender_Series_season_10',10),
    ('brazil','Dana_White%27s_Contender_Series_Brazil','Brazil'),
]
OUT=C+'dwcs.json'
def get(url,path,force=False,minsize=8000,max_age_h=None):
    if os.path.exists(path) and os.path.getsize(path)>minsize and not force:
        if max_age_h is None or time.time()-os.path.getmtime(path)<max_age_h*3600: return True
    for k in range(3):
        r=subprocess.run(['curl','-s','-L','-m','40','-A',UA,'-o',path+'.tmp','-w','%{http_code}',url],capture_output=True,text=True)
        time.sleep(0.5)
        if r.stdout=='200' and os.path.exists(path+'.tmp') and os.path.getsize(path+'.tmp')>minsize:
            os.replace(path+'.tmp',path); return True
        time.sleep(2+3*k)
    if os.path.exists(path+'.tmp'): os.remove(path+'.tmp')
    return False
def clean(s):
    s=re.sub(r'<sup[^>]*>.*?</sup>','',s or '',flags=re.S)
    s=re.sub(r'<[^>]+>',' ',s)
    return re.sub(r'\s+',' ',html.unescape(s)).strip()
def short_m(m):
    m=re.sub(r'\s+',' ',m or '').strip()
    m=re.sub(r'\s*\(\d{2}[–-]\d{2}(?:,\s*\d{2}[–-]\d{2})*\)\s*$','',m)  # drop scorecards
    low=m.lower()
    if 'no contest' in low or low.startswith('nc'): return 'NC'
    if re.search(r'\bdraw\b',low) and 'decision' not in low: return 'DRAW'
    m=re.sub(r'Decision\s*\(\s*unanimous\s*\)','U-DEC',m,flags=re.I)
    m=re.sub(r'Decision\s*\(\s*split\s*\)','S-DEC',m,flags=re.I)
    m=re.sub(r'Decision\s*\(\s*majority\s*\)','M-DEC',m,flags=re.I)
    m=re.sub(r'\bSubmission\b','SUB',m,flags=re.I)
    m=re.sub(r"TKO\s*[-–]\s*Doctor'?s Stoppage",'TKO (Dr)',m,flags=re.I)
    return m.strip()
def short_ev(title,num,brazil):
    if brazil:
        return 'DWCS Brazil '+str(num) if num else 'DWCS Brazil'
    return 'DWCS '+str(num) if num else (title or 'DWCS')
def parse_date(cell,text):
    m=re.search(r'(\d{4}-\d{2}-\d{2})',cell or '')
    if m:
        try: return dt.date.fromisoformat(m.group(1)).isoformat()
        except ValueError: pass
    t=clean(cell or '') or text
    for fmt in ('%B %d, %Y','%b %d, %Y','%d %B %Y'):
        m=re.search(r'([A-Z][a-z]+ \d{1,2}, \d{4}|\d{1,2} [A-Z][a-z]+ \d{4})',t)
        if not m: break
        try: return dt.datetime.strptime(m.group(1),fmt).date().isoformat()
        except ValueError: continue
    return None
def event_from_infobox(tab):
    title=clean(re.search(r'<th[^>]*>(.*?)</th>',tab,re.S).group(1) if re.search(r'<th[^>]*>',tab) else '')
    if 'Contender Series' not in title and 'Contender series' not in title: return None
    rows={}
    for tr in re.finditer(r'<tr[^>]*>(.*?)</tr>',tab,re.S):
        th=re.search(r'<th[^>]*>(.*?)</th>',tr.group(1),re.S)
        td=re.search(r'<td[^>]*>(.*?)</td>',tr.group(1),re.S)
        if th and td: rows[clean(th.group(1)).lower()]=td.group(1)
    date=parse_date(rows.get('date',''),' '.join(clean(v) for v in rows.values()))
    brazil='brazil' in title.lower()
    num=None
    m=re.search(r'(?:Contender Series(?: Brazil)?|Tuesday Night Contender Series)\s+(\d+)\s*$',title,re.I)
    if m: num=int(m.group(1))
    return dict(title=title,date=date,num=num,brazil=brazil,ev=short_ev(title,num,brazil))
def parse_bouts(tab):
    out=[]
    for tr in re.finditer(r'<tr[^>]*>(.*?)</tr>',tab,re.S):
        cells=[c for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>',tr.group(1),re.S)]
        if len(cells)<7: continue
        # skip header rows
        joined=' '.join(clean(c).lower() for c in cells)
        if 'weight class' in joined or joined.startswith('main card') or 'method' in joined and 'round' in joined: continue
        wc,a,how,b,meth,rd,tm= [clean(cells[i]) for i in range(7)]
        if not a or not b or not how: continue
        if re.search(r'cancel|scratch|n/a', (meth+' '+how).lower()): continue
        how_l=how.lower().strip('.')
        meth_s=short_m(meth)
        low=meth.lower()
        if how_l in ('def','defeated','beat'):
            res_a,res_b='W','L'
        elif 'no contest' in low or meth_s=='NC' or how_l in ('nc','no contest'):
            res_a,res_b='NC','NC'
        elif how_l in ('vs','vs.','draw') or 'draw' in low:
            res_a,res_b='D','D'
        else:
            continue
        try: rd_n=int(re.match(r'\d+',rd).group(0)) if re.match(r'\d+',rd or '') else 0
        except Exception: rd_n=0
        tm=(tm or '').strip()
        if not re.match(r'\d+:\d+',tm): tm=''
        if not meth_s and not rd_n: continue
        out.append(dict(wc=wc,a=a,b=b,res_a=res_a,res_b=res_b,meth=meth_s,rd=rd_n,tm=tm))
    return out
def parse_page(path,season):
    t=open(path,errors='replace').read()
    events=[]; cur=None
    # walk tables in document order
    for m in re.finditer(r'<table[^>]*class="([^"]*)"[^>]*>(.*?)</table>',t,re.S):
        cls,body=m.group(1),m.group(0)
        if re.search(r'\binfobox\b',cls) and 'vevent' not in cls:
            ev=event_from_infobox(body)
            if ev: ev['season']=season; cur=ev
        elif 'toccolours' in cls and cur:
            bouts=parse_bouts(body)
            if bouts:
                ev=dict(cur); ev['bouts']=bouts; events.append(ev); cur=None
    return events
def load_prev():
    try: return json.load(open(OUT))
    except Exception: return None
failed=[]; fetched=0
for slug,page,season in PAGES:
    path=D+slug+'.html'
    url=BASE+page
    ok=get(url,path,REF,max_age_h=MAX_AGE_H)
    if not ok and not os.path.exists(path):
        failed.append(url); print('FAILED',url,flush=True)
    else:
        if ok: fetched+=1
        print(('ok' if ok else 'cached-only'),slug,os.path.getsize(path) if os.path.exists(path) else 0,flush=True)
events=[]
for slug,page,season in PAGES:
    path=D+slug+'.html'
    if os.path.exists(path):
        evs=parse_page(path,season)
        print('parsed',slug,len(evs),'events',sum(len(e['bouts']) for e in evs),'bouts',flush=True)
        events.extend(evs)
# flatten
bouts=[]
for e in events:
    for b in e['bouts']:
        bouts.append(dict(date=e['date'],event=e['ev'],title=e['title'],event_no=e['num'],season=e['season'],
            a=b['a'],b=b['b'],res_a=b['res_a'],res_b=b['res_b'],meth=b['meth'],rd=b['rd'],tm=b['tm'],wc=b['wc']))
# sanity: historical DWCS is ~100 events, ~500 bouts
prev=load_prev()
n_ev,n_bo=len(events),len(bouts)
thin=n_ev<80 or n_bo<350 or sum(1 for b in bouts if not b['date'])>n_bo*0.1
if thin:
    print('PARSE LOOKS THIN:',n_ev,'events',n_bo,'bouts - keeping previous dwcs.json' if prev else '- no previous file')
    if prev:
        json.dump(dict(asof=prev.get('asof'),source=prev.get('source'),note='kept previous (new parse looked thin)',
                       events=prev.get('events'),bouts=prev.get('bouts'),failed=failed),open(OUT+'.warn.json','w'),indent=1,ensure_ascii=False)
        sys.exit(0 if prev else 1)
    sys.exit(1)
out=dict(asof=dt.datetime.now().strftime('%Y-%m-%d %H:%M CST'),
    source='https://en.wikipedia.org/wiki/Dana_White%27s_Contender_Series (season pages 1–10 and Brazil)',
    fetched=fetched,failed=failed,events=[{k:e[k] for k in ('title','date','num','season','ev','brazil')} for e in events],
    bouts=bouts)
json.dump(out,open(OUT,'w'),indent=1,ensure_ascii=False)
print('wrote',OUT,n_ev,'events',n_bo,'bouts',len({x['a'] for x in bouts}|{x['b'] for x in bouts}),'names',flush=True)
sys.exit(1 if failed else 0)
