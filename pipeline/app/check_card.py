#!/usr/bin/env python3
"""Odds-mode card check: re-fetch public UFC.com event pages for upcoming cards within
WINDOW_DAYS (~8) and compare the parsed bout list (fighter pairs only) to the cached
pages used for the current data.json.

Never overwrites the cache. A UFC.com fetch/parse failure is reported and the process
still exits 0 so the odds run continues as before.

Prints one of:
  CARD_CHANGED=1
  CARD_CHANGED=0
  CARD_CHECK_FAILED=1
plus a short human log. Optional JSON report: cache/card_check.json

Usage:
  python3 check_card.py
  python3 check_card.py --compare-dir CACHEDIR FRESHDIR   # no network; same layout as cache/
  python3 check_card.py --self-test
"""
import os,sys,re,json,glob,html,unicodedata,tempfile,shutil,subprocess,time,datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__))
C=os.path.join(HERE,'cache')+os.sep
UA='Mozilla/5.0 (compatible; ufc-stats-fan-app/1.0; +https://github.com/donchakt/ufc-stats)'
WINDOW_DAYS=int(os.environ.get('CARD_CHECK_WINDOW_DAYS','8'))
MINSIZE=5000
LOOKBACK_H=12  # still watch a card that started in the last 12 hours (fight day)
os.environ.setdefault('TZ','America/Regina')
try: time.tzset()
except AttributeError: pass

def clean(s):
    return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',s or ''))).strip()

def name_key(s):
    s=unicodedata.normalize('NFKD',s or '').encode('ascii','ignore').decode().lower()
    return re.sub(r'[^a-z]','',s.replace('-',' '))

def parse_event(path):
    """Same bout/event parser as build_app_data.parse_event (fighter pairs, when, title)."""
    t=open(path,errors='replace').read()
    tm=re.search(r'<title>(.*?)</title>',t,re.S)
    title=clean(tm.group(1)).replace(' | UFC','').replace('Polymarket ','') if tm else ''
    venue=re.search(r'field--name-venue[^>]*>(.*?)</div>',t,re.S)
    secs=[]
    for m in re.finditer(r'id="(main-card|prelims-card|early-prelims)"',t):
        ts=re.search(r'data-timestamp="(\d+)"',t[m.start():m.start()+3000])
        secs.append((m.start(),m.group(1),int(ts.group(1)) if ts else None))
    hero=re.search(r'data-main-card-timestamp="(\d+)"',t) or re.search(r'c-hero__headline-suffix[^>]*data-timestamp="(\d+)"',t)
    tss=[s[2] for s in secs if s[2]] or ([int(hero.group(1))] if hero else [int(x) for x in re.findall(r'data-timestamp="(\d+)"',t[:60000])][-1:])
    pos=[m.start() for m in re.finditer('<div class="c-listing-fight"',t)]
    bouts=[]
    for i,p in enumerate(pos):
        b=t[p:pos[i+1] if i+1<len(pos) else len(t)]
        if 'c-listing-fight__class--desktop' not in b: continue
        d=b[b.find('c-listing-fight__class--desktop'):]
        wc_m=re.search(r'class-text">(.*?)</div>',d,re.S)
        wc=clean(wc_m.group(1)) if wc_m else ''
        ranks=[clean(x) for x in re.findall(r'corner-rank[^"]*">\s*<span>(.*?)</span>',d[:900],re.S)]
        names=re.findall(r'corner-name--(?:red|blue)">(.*?)</div>',b,re.S)
        sl=[(re.search(r'athlete/([a-z0-9-]+)',n).group(1) if 'athlete/' in n else None) for n in names[:2]]
        oc=[clean(x) for x in re.findall(r'corner-body--(?:red|blue)">(.*?)</div>\s*</div>\s*</div>',b,re.S)][:2]
        rt=[clean(x) for x in re.findall(r'result-text[^"]*"[^>]*>(.*?)</div>',b,re.S)][:3]
        sec=[s for q,s,_ in secs if q<p]
        bouts.append(dict(sec=sec[-1] if sec else '',wc=wc,names=[clean(n) for n in names[:2]],slugs=sl,
            ranks=(ranks+['',''])[:2] if len(ranks)>=2 else ['',''],out=oc,rd=rt[0] if rt else '',tm=rt[1] if len(rt)>1 else '',meth=rt[2] if len(rt)>2 else ''))
    when=dt.datetime.fromtimestamp(min(tss)) if tss else None
    vt=', '.join(x.strip(' ,') for x in html.unescape(re.sub(r'<[^>]+>','',venue.group(1))).split('\n') if x.strip(' ,')) if venue else ''
    slug=os.path.basename(path)
    if slug.startswith('ufc-') and slug.endswith('.html'): slug=slug[4:-5]
    else: slug=os.path.splitext(slug)[0]
    return dict(title=title,venue=vt,when=when,bouts=bouts,url='https://www.ufc.com/event/'+slug,slug=slug)

def fighter_id(name,slug):
    return (slug or '') or name_key(name)

def bout_key(b):
    names=(b.get('names') or [])+['','']
    slugs=(b.get('slugs') or [])+[None,None]
    ids=[fighter_id(names[0],slugs[0]),fighter_id(names[1],slugs[1])]
    if not any(ids): return None
    return tuple(sorted(ids))

def bout_set(event):
    keys=set()
    for b in event.get('bouts') or []:
        k=bout_key(b)
        if k: keys.add(k)
    return keys

def fmt_pair(k):
    return ' vs '.join(k)

def in_window(when,now=None):
    now=now or dt.datetime.now()
    if not when: return False
    if when<=now-dt.timedelta(hours=LOOKBACK_H): return False
    return when.date()<=(now.date()+dt.timedelta(days=WINDOW_DAYS))

def upcoming_from_cache(cache_dir,now=None):
    out=[]
    for f in sorted(glob.glob(os.path.join(cache_dir,'ufc-*.html'))):
        try: e=parse_event(f)
        except Exception as ex:
            print('WARN could not parse cache',f,ex,flush=True); continue
        e['path']=f
        if in_window(e.get('when'),now): out.append(e)
    out.sort(key=lambda e:e['when'] or dt.datetime.max)
    return out

def fetch(url,path):
    """Same public curl settings as fetch_sources.get (UA, 40s timeout, 3 tries, 0.5s pause)."""
    for k in range(3):
        r=subprocess.run(['curl','-s','-L','-m','40','-A',UA,'-o',path+'.tmp','-w','%{http_code}',url],capture_output=True,text=True)
        time.sleep(0.5)
        if r.stdout=='200' and os.path.exists(path+'.tmp') and os.path.getsize(path+'.tmp')>MINSIZE:
            os.replace(path+'.tmp',path); return True
        time.sleep(2+3*k)
    if os.path.exists(path+'.tmp'): os.remove(path+'.tmp')
    return False

def usable_fresh(old,new):
    """Reject a 'change' that is really a bad/empty download (layout or soft-fail page)."""
    if not new or not new.get('bouts'): return False
    old_n=len(bout_set(old)); new_n=len(bout_set(new))
    if old_n>0 and new_n==0: return False
    # A total collapse (e.g. 14 bouts -> 1 leftover ad/block) is treated as a bad page, not a wipe.
    if old_n>=6 and new_n<max(2,old_n//3): return False
    return True

def diff_sets(old,new):
    added=sorted(new-old); removed=sorted(old-new)
    return added,removed

def write_report(rep):
    try:
        os.makedirs(C,exist_ok=True)
        json.dump(rep,open(C+'card_check.json','w'),indent=1,default=str)
    except Exception as ex:
        print('WARN could not write card_check.json:',ex,flush=True)

def run_check(cache_dir,fresh_dir=None,do_fetch=True):
    now=dt.datetime.now()
    events=upcoming_from_cache(cache_dir,now)
    rep=dict(checked=now.isoformat(timespec='seconds'),window_days=WINDOW_DAYS,
             events=[],changed=False,failed=False,error=None)
    print(f'card check: {len(events)} upcoming event(s) within {WINDOW_DAYS} days (from {cache_dir})',flush=True)
    if not events:
        # Nothing in the window is fine (off-week); not a failure and not a change.
        rep['note']='no upcoming events in the window'
        write_report(rep); print('CARD_CHANGED=0'); return 0
    tmp=None
    if do_fetch and not fresh_dir:
        tmp=tempfile.mkdtemp(prefix='ufc-cardcheck-')
        fresh_dir=tmp
    try:
        any_ok=False
        fetch_fail=0
        parse_fail=0
        changes=[]
        for ev in events:
            slug=ev['slug']; url=ev['url']
            rec=dict(slug=slug,title=ev.get('title'),when=ev['when'].isoformat(timespec='seconds') if ev.get('when') else None,url=url)
            old_set=bout_set(ev)
            rec['cached_bouts']=len(old_set)
            if do_fetch:
                dest=os.path.join(fresh_dir,'ufc-'+slug+'.html')
                ok=fetch(url,dest)
                if not ok:
                    fetch_fail+=1
                    rec['status']='fetch_failed'
                    print(f'  {slug}: UFC.com fetch failed - ignoring this event (odds run continues)',flush=True)
                    rep['events'].append(rec); continue
                src=dest
            else:
                src=os.path.join(fresh_dir,'ufc-'+slug+'.html')
                if not os.path.exists(src):
                    fetch_fail+=1
                    rec['status']='missing_fresh'
                    print(f'  {slug}: no fresh page at {src} - ignoring this event',flush=True)
                    rep['events'].append(rec); continue
            try:
                fresh=parse_event(src)
            except Exception as ex:
                parse_fail+=1
                rec['status']='parse_failed'
                rec['error']=str(ex)
                print(f'  {slug}: could not parse fresh page ({ex}) - ignoring this event',flush=True)
                rep['events'].append(rec); continue
            new_set=bout_set(fresh)
            rec['fresh_bouts']=len(new_set)
            if not usable_fresh(ev,fresh):
                parse_fail+=1
                rec['status']='unusable_fresh'
                print(f'  {slug}: fresh page unusable ({len(new_set)} parsed bouts vs {len(old_set)} cached) - not treating as a card change',flush=True)
                rep['events'].append(rec); continue
            any_ok=True
            added,removed=diff_sets(old_set,new_set)
            if added or removed:
                rec['status']='changed'
                rec['added']=[fmt_pair(x) for x in added]
                rec['removed']=[fmt_pair(x) for x in removed]
                changes.append(rec)
                print(f'  {slug}: CARD CHANGE added={rec["added"]} removed={rec["removed"]}',flush=True)
            else:
                rec['status']='unchanged'
                print(f'  {slug}: unchanged ({len(old_set)} bouts)',flush=True)
            rep['events'].append(rec)
        if changes:
            rep['changed']=True
            write_report(rep)
            print('odds -> full: card change detected')
            print('CARD_CHANGED=1')
            return 0
        if not any_ok:
            rep['failed']=True
            rep['error']='every event fetch/parse failed or was unusable'
            write_report(rep)
            print('card check: no usable fresh pages - keeping odds mode')
            print('CARD_CHECK_FAILED=1')
            return 0
        if fetch_fail or parse_fail:
            print(f'card check: {fetch_fail} fetch issue(s), {parse_fail} parse issue(s); no bout-list change on the usable pages',flush=True)
        write_report(rep)
        print('CARD_CHANGED=0')
        return 0
    finally:
        if tmp: shutil.rmtree(tmp,ignore_errors=True)

# -------------------- self-test (no network) --------------------
def _mutate_fighter(html_text,old_slug,new_slug,old_name,new_name):
    t=html_text.replace(old_slug,new_slug)
    t=t.replace(old_name,new_name)
    return t

def _self_test():
    cache=os.path.join(HERE,'cache')
    src=os.path.join(cache,'ufc-ufc-fight-night-december-05-2026.html')
    if not os.path.exists(src):
        # any upcoming cached event page is fine
        pages=sorted(glob.glob(os.path.join(cache,'ufc-*.html')))
        src=next((p for p in pages if bout_set(parse_event(p))),None)
        if not src:
            print('SELF-TEST FAIL: no cached event page with bouts'); return 1
    raw=open(src,errors='replace').read()
    ev=parse_event(src)
    assert ev['bouts'], 'fixture has no bouts'
    keys=bout_set(ev)
    tmp=tempfile.mkdtemp(prefix='ufc-cardcheck-test-')
    cdir=os.path.join(tmp,'cache'); fdir=os.path.join(tmp,'fresh')
    os.makedirs(cdir); os.makedirs(fdir)
    name=os.path.basename(src)
    # Force the fixture into the 8-day window by leaving when as-is if already in window,
    # else we still test compare-dir by also copying a dated page and calling internals.
    open(os.path.join(cdir,name),'w').write(raw)
    failed=0
    def check(cond,msg):
        nonlocal failed
        if cond: print('  ok',msg)
        else: print('  FAIL',msg); failed+=1

    # 1) identical copy -> unchanged
    open(os.path.join(fdir,name),'w').write(raw)
    old,new=parse_event(os.path.join(cdir,name)),parse_event(os.path.join(fdir,name))
    check(bout_set(old)==bout_set(new) and len(bout_set(old))>=1,'identical pages have the same bout set')

    # 2) page noise (ranks, timestamps, title, injected comment) -> still unchanged
    noisy=raw
    noisy=re.sub(r'data-timestamp="(\d+)"',lambda m: 'data-timestamp="'+str(int(m.group(1))+3600)+'"',noisy,count=3)
    noisy=noisy.replace('<title>','<title>NOISE ',1)
    noisy=noisy.replace('c-listing-fight__class--desktop','<!--x-->c-listing-fight__class--desktop',1)
    noisy=re.sub(r'(corner-rank[^"]*">\s*<span>)(.*?)(</span>)',r'\1#99\3',noisy,count=1,flags=re.S)
    open(os.path.join(fdir,name),'w').write(noisy)
    check(bout_set(old)==bout_set(parse_event(os.path.join(fdir,name))),'noise (title/timestamp/rank/comment) does not change bout set')

    # 3) real fighter swap -> changed
    # Prefer a known slug on the page; otherwise swap the first bout's blue corner.
    slugs=[s for b in ev['bouts'] for s in (b.get('slugs') or []) if s]
    names=[n for b in ev['bouts'] for n in (b.get('names') or []) if n]
    if slugs and names:
        # pick a non-first-fighter slug if possible (the replacement in the Magomedov case)
        old_slug=slugs[1] if len(slugs)>1 else slugs[0]
        old_name=names[1] if len(names)>1 else names[0]
        swapped=_mutate_fighter(raw,old_slug,'roman-kopylov-test',old_name,'Roman Kopylov Test')
        open(os.path.join(fdir,name),'w').write(swapped)
        added,removed=diff_sets(bout_set(old),bout_set(parse_event(os.path.join(fdir,name))))
        check(bool(added or removed),f'fighter swap is detected (added={added}, removed={removed})')
    else:
        check(False,'fixture missing slugs/names')

    # 4) unusable fresh (all fights stripped) -> usable_fresh is False
    stripped=re.sub(r'<div class="c-listing-fight".*','',raw,flags=re.S)
    # keep a little HTML so parse still returns a title/when
    if 'c-listing-fight' in stripped: stripped=raw.replace('c-listing-fight__class--desktop','x-class')
    open(os.path.join(fdir,name),'w').write(stripped)
    fresh_bad=parse_event(os.path.join(fdir,name))
    check(not usable_fresh(old,fresh_bad),'empty/collapsed fresh page is not treated as a card change')

    # 5) compare-dir end-to-end through run_check (identical -> CARD_CHANGED=0)
    # upcoming_from_cache filters by date; if the fixture is outside the window, pin when by
    # adjusting timestamps so the event falls tomorrow.
    def force_window(text):
        tomorrow=int((dt.datetime.now()+dt.timedelta(days=1)).timestamp())
        return re.sub(r'data-timestamp="(\d+)"','data-timestamp="'+str(tomorrow)+'"',text)
        # also data-main-card-timestamp
    # rewrite both cache and fresh with the same windowed timestamps so when matches, bouts unchanged
    wraw=force_window(raw)
    wraw=re.sub(r'data-main-card-timestamp="(\d+)"','data-main-card-timestamp="'+str(int((dt.datetime.now()+dt.timedelta(days=1)).timestamp()))+'"',wraw)
    open(os.path.join(cdir,name),'w').write(wraw)
    open(os.path.join(fdir,name),'w').write(wraw)
    # capture printed marker
    import io,contextlib
    buf=io.StringIO()
    with contextlib.redirect_stdout(buf):
        run_check(cdir,fresh_dir=fdir,do_fetch=False)
    out=buf.getvalue()
    check('CARD_CHANGED=0' in out and 'CARD_CHANGED=1' not in out, 'run_check identical in-window pages -> CARD_CHANGED=0')

    # swap end-to-end
    wswap=_mutate_fighter(wraw,old_slug,'roman-kopylov-test',old_name,'Roman Kopylov Test')
    open(os.path.join(fdir,name),'w').write(wswap)
    buf=io.StringIO()
    with contextlib.redirect_stdout(buf):
        run_check(cdir,fresh_dir=fdir,do_fetch=False)
    out=buf.getvalue()
    check('CARD_CHANGED=1' in out, 'run_check fighter swap -> CARD_CHANGED=1')

    # failed/missing fresh for the only event -> CARD_CHECK_FAILED=1, not a change
    empty=os.path.join(tmp,'empty'); os.makedirs(empty,exist_ok=True)
    buf=io.StringIO()
    with contextlib.redirect_stdout(buf):
        run_check(cdir,fresh_dir=empty,do_fetch=False)
    out=buf.getvalue()
    check('CARD_CHECK_FAILED=1' in out and 'CARD_CHANGED=1' not in out, 'missing fresh pages -> CARD_CHECK_FAILED=1 (not a change)')

    shutil.rmtree(tmp,ignore_errors=True)
    if failed:
        print(f'SELF-TEST FAILED ({failed})'); return 1
    print('SELF-TEST OK'); return 0

def main(argv):
    if '--self-test' in argv:
        return _self_test()
    try:
        if '--compare-dir' in argv:
            i=argv.index('--compare-dir')
            cache_dir,fresh_dir=argv[i+1],argv[i+2]
            return run_check(cache_dir,fresh_dir=fresh_dir,do_fetch=False)
        return run_check(C,do_fetch=True)
    except Exception as ex:
        print('card check crashed - keeping odds mode:',ex,flush=True)
        write_report(dict(failed=True,error=str(ex),checked=dt.datetime.now().isoformat(timespec='seconds')))
        print('CARD_CHECK_FAILED=1')
        return 0

if __name__=='__main__':
    sys.exit(main(sys.argv[1:]))
