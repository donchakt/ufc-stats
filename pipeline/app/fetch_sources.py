"""Fetch the public UFC.com pages used by build_app_data.py (events listing, event pages, rankings, athlete pages)
into app/cache/. Public pages only, ~0.5 s between requests, identifying user agent.
Listing pages (events, rankings) and event pages are always re-downloaded; athlete pages are re-downloaded when older
than MAX_AGE_H hours (default 20) or with --refresh.  Writes cache/fetch_report.json for the health check.
Exit code 2 = a critical source (events listing / rankings) failed or looks broken; the cached copy is kept untouched."""
import re,os,sys,time,glob,json,subprocess,datetime as dt
import rankings_parse as RK
C=os.path.dirname(os.path.abspath(__file__))+'/cache/'
os.makedirs(C+'ath',exist_ok=True)
REF='--refresh' in sys.argv
MAX_AGE_H=float(os.environ.get('ATH_MAX_AGE_H','20'))
UA='Mozilla/5.0 (compatible; ufc-stats-fan-app/1.0; +https://github.com/donchakt/ufc-stats)'
REP=dict(failed=[],critical=[],counts={})
def get(url,path,force=False,minsize=5000,max_age_h=None):
    if os.path.exists(path) and os.path.getsize(path)>minsize and not force:
        if max_age_h is None or time.time()-os.path.getmtime(path)<max_age_h*3600: return True
    for k in range(3):
        r=subprocess.run(['curl','-s','-L','-m','40','-A',UA,'-o',path+'.tmp','-w','%{http_code}',url],capture_output=True,text=True)
        time.sleep(0.5)
        if r.stdout=='200' and os.path.exists(path+'.tmp') and os.path.getsize(path+'.tmp')>minsize:
            os.replace(path+'.tmp',path); return True
        time.sleep(2+3*k)
    if os.path.exists(path+'.tmp'): os.remove(path+'.tmp')
    REP['failed'].append(url)
    return False   # keep any older cached copy
def same_person_name(a,b):
    """True if two spellings plausibly name the same fighter (subset of name tokens, or the tokens joined in another order)."""
    import unicodedata as _u,re as _r
    t=lambda s:[x for x in _r.sub(r'[^a-z ]','',_u.normalize('NFKD',s).encode('ascii','ignore').decode().lower().replace('-',' ')).split() if x not in ('jr','sr','ii','iii','iv')]
    A,B=t(a),t(b)
    if not A or not B: return False
    if set(A)<=set(B) or set(B)<=set(A): return True
    if ''.join(A)==''.join(B) or ''.join(A)==''.join(reversed(B)) or ''.join(sorted(A))==''.join(sorted(B)): return True
    return False
def rk_ok(t):
    parsed=RK.parse_rankings(t)
    ok,reasons=RK.quality_ok(parsed)
    n=sum(len(p['list']) for p in parsed)
    if not ok:
        print('rankings page rejected:','; '.join(reasons),f'(parsed {len(parsed)} divisions, {n} listed fighters) - keeping the last good copy' if os.path.exists(C+'rankings.html') else '')
    else:
        print('rankings page ok:',len(parsed),'divisions,',n,'listed fighters, champs:',
              ', '.join(p['div']+': '+(p['champ'] or '—') for p in parsed if not p['is_p4p']))
    return ok
def crit(msg): REP['critical'].append(msg); print('CRITICAL',msg)
# listing pages: validate before replacing the cached copy.
# Rankings are always re-downloaded on a full run. A bad or failed download is retried, then the
# last good cache is kept and flagged (never silently served if it is older than STALE_DAYS).
def fetch_listing(url,name,check,retries=3):
    tmp=C+name+'.new'; last_err=None
    for i in range(retries):
        if get(url,tmp,True):
            if check(open(tmp).read()):
                os.replace(tmp,C+name); return True
            last_err=f'{url} downloaded but its layout no longer matches the scraper (selectors broke?)'
            os.remove(tmp)
        else:
            last_err=f'{url} could not be downloaded'
        print('retry',i+1,'of',retries,'for',url,flush=True)
        time.sleep(2+3*i)
    if os.path.exists(C+name):
        REP.setdefault('warnings',[]).append(last_err+' - kept the last good copy')
        print('WARNING',last_err,'- kept the last good copy',flush=True)
    else:
        crit((last_err or url+' failed')+' - no cached copy either')
    return False

fetch_listing('https://www.ufc.com/events','events.html',lambda t:len(set(re.findall(r'href="/event/([^"#?]+)"',t)))>=3)
rk_fresh=fetch_listing('https://www.ufc.com/rankings','rankings.html',lambda t:t.count('view-grouping-header')>=10 and rk_ok(t),retries=4)
# record freshness so the build / health check / app can flag a stale cache instead of serving it quietly
rk_path=C+'rankings.html'
rk_age=RK.cache_age_days(rk_path)
rk_meta=dict(fetched_ok=bool(rk_fresh),used_cache=not rk_fresh,age_days=None if rk_age is None else round(rk_age,2),
             stale=RK.stale_flag(rk_age,rk_fresh),checked=dt.datetime.now().isoformat(timespec='seconds'),
             source='https://www.ufc.com/rankings',stale_after_days=RK.STALE_DAYS)
if rk_fresh:
    rk_meta['fetched_at']=rk_meta['checked']
elif os.path.exists(rk_path):
    rk_meta['fetched_at']=dt.datetime.fromtimestamp(os.path.getmtime(rk_path)).isoformat(timespec='seconds')
    if rk_meta['stale']:
        msg=f'UFC.com rankings cache is {rk_meta["age_days"]} days old (limit {RK.STALE_DAYS}) - retry failed, serving cached rankings with a stale flag'
        REP.setdefault('warnings',[]).append(msg); print('WARNING',msg,flush=True)
    else:
        msg=f'UFC.com rankings kept from cache ({rk_meta["age_days"]} days old); refresh failed this run'
        REP.setdefault('warnings',[]).append(msg); print('WARNING',msg,flush=True)
else:
    rk_meta['fetched_at']=None
RK.save_meta(C+'rankings_meta.json',rk_meta)
REP['rankings']=rk_meta
if not os.path.exists(C+'events.html') or not os.path.exists(C+'rankings.html'):
    json.dump(REP,open(C+'fetch_report.json','w'),indent=1); sys.exit(2)
# Do not abort a full run just because rankings are stale: the rest of the app should still update,
# and the stale flag is shown in the build log, health issue, and the rankings tab.
t=open(C+'events.html').read()
slugs=sorted(set(re.findall(r'href="/event/([^"#?]+)"',t)))
REP['counts']['event_links']=len(slugs)
for s in slugs: get('https://www.ufc.com/event/'+s,C+'ufc-'+s+'.html',True)
ath=set()
for f in glob.glob(C+'ufc-*.html'): ath|=set(re.findall(r'ufc\.com/athlete/([a-z0-9-]+)',open(f).read()))
rk=open(C+'rankings.html').read(); rk=rk[:[m.start() for m in re.finditer('<div class="view-content"',rk)][1]] if rk.count('<div class="view-content"')>1 else rk
ath|=set(re.findall(r'href="(?:https://www\.ufc\.com)?/athlete/([a-z0-9-]+)"',rk))
REP['counts']['athletes']=len(ath)
print(len(slugs),'events',len(ath),'athletes',flush=True)
bad=[a for a in sorted(ath) if not get('https://www.ufc.com/athlete/'+a,C+'ath/'+a+'.html',REF,max_age_h=MAX_AGE_H)]
REP['athlete_failed']=bad
print('failed',bad)
# ---- active roster: every fighter with a UFC fight in the last ROSTER_DAYS days (UFCStats data) gets an athlete page too.
# UFC.com slug is guessed from the name; unknown slugs redirect to the search page, so the final URL is checked and the
# result (slug or None) is remembered in cache/roster.json (misses re-tried weekly). Roster pages refresh every 7 days.
import csv,datetime as dt,unicodedata
ROSTER_DAYS=int(os.environ.get('ROSTER_DAYS','730')); ROSTER_AGE_H=float(os.environ.get('ROSTER_MAX_AGE_H','168'))
ROSTER_MAX=int(os.environ.get('ROSTER_MAX_FETCH','450'))
M=os.path.abspath(C+'../..')+'/sources/featherweight/ufcstats-mirror/'
def ufc_slug(n):
    n=unicodedata.normalize('NFKD',n).encode('ascii','ignore').decode().lower().replace("'",'').replace('.','')
    return re.sub(r'-+','-',re.sub(r'[^a-z0-9]+','-',n)).strip('-')
try:
    EVD={r['EVENT'].strip():dt.datetime.strptime(r['DATE'].strip(),'%B %d, %Y').date() for r in csv.DictReader(open(M+'ufc_event_details.csv'))}
    last={}
    for r in csv.DictReader(open(M+'ufc_fight_results.csv')):
        d=EVD.get(r['EVENT'].strip())
        if not d: continue
        for n in r['BOUT'].split(' vs. '): n=n.strip(); last[n]=max(last.get(n,d),d)
    cut=dt.date.today()-dt.timedelta(days=ROSTER_DAYS)
    active=sorted(n for n,d in last.items() if d>=cut)
except Exception as e:
    active=[]; REP['failed'].append('roster: could not read UFCStats data ('+str(e)+')')
RP=C+'roster.json'
try: RO=json.load(open(RP))
except Exception: RO={}
known_slugs=set(ath); fetched=0; miss=[]
for n in active:
    e=RO.get(n) or {}
    s=e.get('slug')
    if not s and not e.get('checked') and ufc_slug(n) in known_slugs: s=ufc_slug(n); RO[n]=dict(slug=s,checked=time.time())
    if s and os.path.exists(C+'ath/'+s+'.html'):   # drop a remembered slug whose page names someone else
        pn=re.search(r'hero-profile__name">(.*?)</h1>',open(C+'ath/'+s+'.html',errors='replace').read(),re.S)
        if pn and not same_person_name(re.sub(r'<[^>]+>','',pn.group(1)).strip(),n): RO[n]=e=dict(slug=None,checked=time.time()); s=None; miss.append(n); continue
    if s and s in known_slugs: continue   # already fetched above (card / ranked fighter)
    age_ok=e.get('checked') and (time.time()-e['checked'])<7*86400
    if s is None and e.get('checked') and age_ok: miss.append(n); continue   # known miss, retry weekly
    if s and os.path.exists(C+'ath/'+s+'.html') and time.time()-os.path.getmtime(C+'ath/'+s+'.html')<ROSTER_AGE_H*3600 and not REF: continue
    if fetched>=ROSTER_MAX: continue
    g=s or ufc_slug(n); fetched+=1
    r=subprocess.run(['curl','-s','-L','-m','40','-A',UA,'-o',C+'ath/.roster.tmp','-w','%{http_code} %{url_effective}','https://www.ufc.com/athlete/'+g],capture_output=True,text=True)
    time.sleep(0.5)
    code,_,url=r.stdout.partition(' ')
    m=re.search(r'/athlete/([a-z0-9-]+)$',url.strip())
    pg=open(C+'ath/.roster.tmp',errors='replace').read() if os.path.exists(C+'ath/.roster.tmp') else ''
    pn=re.search(r'hero-profile__name">(.*?)</h1>',pg,re.S)
    ok=code=='200' and m and pn and same_person_name(re.sub(r'<[^>]+>','',pn.group(1)).strip(),n)   # redirects can land on someone else
    if ok:
        s=m.group(1); os.replace(C+'ath/.roster.tmp',C+'ath/'+s+'.html'); RO[n]=dict(slug=s,checked=time.time())
    elif code in ('200','404'):
        RO[n]=dict(slug=None,checked=time.time()); miss.append(n)   # no UFC.com profile under that name
    else:
        REP['failed'].append('https://www.ufc.com/athlete/'+g)   # network/server error: keep any old copy, retry next run
for n in list(RO):
    if n not in active: RO.pop(n)
json.dump(RO,open(RP,'w'),indent=0)
REP['counts']['roster_active']=len(active); REP['counts']['roster_fetched']=fetched; REP['counts']['roster_no_profile']=len(miss)
print('roster',len(active),'active,',fetched,'fetched,',len(miss),'without a UFC.com profile (UFCStats data only)',flush=True)
json.dump(REP,open(C+'fetch_report.json','w'),indent=1)
sys.exit(2 if REP['critical'] else 0)
