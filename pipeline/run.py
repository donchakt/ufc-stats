#!/usr/bin/env python3
"""UFC Stats app data pipeline (run by .github/workflows/update-data.yml, or by hand).
  python3 pipeline/run.py full   # UFCStats data + UFC.com events/rankings/athletes + news + odds -> rebuild -> publish
  python3 pipeline/run.py odds   # BestFightOdds only; also re-checks UFC.com event pages for cards in the next 8 days
                                 # and upgrades this run to full if the parsed bout list changed
Publishing = writing index.html + data.json at the repo root (the workflow commits them if they changed).
Safety: every new build is checked against the last published data.json. If a critical source fails or the result looks
broken (no events, an event with no bouts, fighter count down >20%, rankings missing ...), nothing is published, the
previous pipeline files are restored, and the script exits 1 so the workflow run fails visibly."""
import os,sys,json,shutil,subprocess,time,datetime as dt
P=os.path.dirname(os.path.abspath(__file__)); A=P+'/app'; SITE=os.path.abspath(P+'/..')
os.environ.setdefault('TZ','America/Regina');
try: time.tzset()
except AttributeError: pass
MODE=(sys.argv[1:] or ['full'])[0]
STARTED=MODE
STATE=A+'/cache/run_report.json'; REPORT=dict(mode=MODE,mode_started=STARTED,started=dt.datetime.now().isoformat(timespec='seconds'),steps={},problems=[])
def step(name,script,*args,fatal=True,ok_codes=(0,)):
    t=time.time(); r=subprocess.run([sys.executable,A+'/'+script,*args],cwd=A,capture_output=True,text=True)
    out=(r.stdout+r.stderr).strip(); print(f'--- {name} ({time.time()-t:.0f}s, exit {r.returncode})\n'+out[-3000:],flush=True)
    REPORT['steps'][name]=dict(exit=r.returncode,secs=round(time.time()-t),tail=out[-600:])
    if r.returncode not in ok_codes:
        msg=f'{name} failed (exit {r.returncode})'
        REPORT['problems'].append(msg)
        if fatal: abort(msg)
    return r
BACKUP=['app-data.json','news.json','cache/odds.json','picks.json','card_state.json','news_flags.json','news_scan_archive.json','v044_auto_tables.json']
def backup():
    os.makedirs(A+'/cache/.prev',exist_ok=True)
    for f in BACKUP:
        if os.path.exists(A+'/'+f): shutil.copy(A+'/'+f,A+'/cache/.prev/'+os.path.basename(f))
def restore():
    for f in BACKUP:
        b=A+'/cache/.prev/'+os.path.basename(f)
        if os.path.exists(b): shutil.copy(b,A+'/'+f)
def save():
    REPORT['finished']=dt.datetime.now().isoformat(timespec='seconds'); json.dump(REPORT,open(STATE,'w'),indent=1)
def abort(msg):
    restore(); REPORT['aborted']=msg; save(); print('ABORTED - nothing published:',msg); sys.exit(1)
def validate():
    new=json.load(open(A+'/data.json')); old=json.load(open(SITE+'/data.json')) if os.path.exists(SITE+'/data.json') else None
    bad=[]
    if not new.get('cards'): bad.append('no upcoming events parsed')
    for c in new.get('cards',[])[:3]:
        if not c[6]: bad.append(f'event "{c[0]}" has no bouts')
    if new.get('cards') and new['cards'][0][7] and new['cards'][0][7]<(dt.date.today()-dt.timedelta(days=2)).isoformat(): bad.append('first event is in the past')
    if len(new.get('rk',[]))<10: bad.append(f'only {len(new.get("rk",[]))} ranking divisions parsed')
    if sum(1 for r in new['f'] if r[13])<0.6*len(new['f']): bad.append('fewer than 60% of fighters have a rating')
    if old:
        if len(new['f'])<0.8*len(old['f']): bad.append(f'fighter count dropped >20% ({len(old["f"])} -> {len(new["f"])})')
        ob=sum(1 for c in old['cards'] for b in c[6] if b[11]); nb=sum(1 for c in new['cards'] for b in c[6] if b[11])
        if ob>=10 and nb<0.3*ob: bad.append(f'bouts with odds dropped sharply ({ob} -> {nb})')
    return bad
backup()
if MODE not in ('full','odds'): sys.exit('mode must be full or odds')
if MODE=='odds':
    # Cheap UFC.com event-page check for late card changes (next 8 days). Fetch/parse failure
    # must not fail the odds run. A real bout-list change upgrades this job to a full run.
    r=step('Card check','check_card.py',fatal=False)
    out=(r.stdout or '')+(r.stderr or '')
    if 'CARD_CHANGED=1' in out:
        print('odds -> full: card change detected',flush=True)
        MODE='full'
        REPORT['mode']='full'
        REPORT['mode_note']='odds -> full: card change detected'
        REPORT['card_check']='changed'
    elif 'CARD_CHECK_FAILED=1' in out:
        print('card check failed - continuing as odds',flush=True)
        REPORT['card_check']='failed'
    else:
        REPORT['card_check']='unchanged'
if MODE=='full':
    step('UFCStats data','update_mirror.py',fatal=False)
    step('UFC.com pages','fetch_sources.py')          # exit 2 = events/rankings failed or layout changed -> abort
    step('DWCS results','fetch_dwcs.py',fatal=False)  # Wikipedia season pages; display-only fight history
    step('News feeds','fetch_news.py',fatal=False)
    step('Injury news scan','injury_scan.py',fatal=False)   # unverified injury/withdrawal flags (display only); self-test + last-good fallback inside
    step('Odds','refresh_odds.py',fatal=False)          # odds failure: keep last odds, still publish the rest, flag it
    if REPORT['steps']['Odds']['exit']: REPORT['problems'].append('odds not refreshed this run (kept the last good odds)')
elif MODE=='odds':
    r=step('Odds','refresh_odds.py')
    if 'ODDS_CHANGED=1' not in r.stdout and '--force' not in sys.argv:
        d=subprocess.run([sys.executable,A+'/picks.py','--due'],cwd=A)   # a model pick is due to be locked (card <24h away)
        if d.returncode!=10:
            REPORT['published']=False; save(); print('odds unchanged - nothing to publish'); sys.exit(0)
        print('odds unchanged, but model picks are due to lock - rebuilding')
# weekly refit only on a scheduled/manual full run, not when an odds run was upgraded after a card change
if MODE=='full' and STARTED=='full':   # weekly refit of the rating weights on past fights (Mondays, or if the last fit is over 8 days old)
    wf=A+'/weights_fit.json'
    try: age=(dt.datetime.now()-dt.datetime.fromisoformat(json.load(open(wf))['fitted'])).days
    except Exception: age=99
    if (dt.date.today().weekday()==0 and age>=1) or age>8:
        step('Refit Elo settings','fit_settings.py',fatal=False)   # K, new-fighter boost, decay, finish/split multipliers
        r=step('Refit weights','fit_weights.py','--rebuild',fatal=False)   # weights + rating scale settings (train <2022, test 2022+)
        step('Refit parlay calibration','parlay_calib.py',fatal=False)   # leg blend/penalties on the refreshed stats estimate (incl. age term)
        step('Refit pick blends','fit_flagb.py',fatal=False)   # flagr50 pick of record + flagb5h shadow/fallback coefficients and the shown-estimate blend; stability + held-out gate
step('Build data','build_app_data.py')
step('Stats model (r50)','stats50_step.py',fatal=False)   # market-free r50 stats model p50 + shown estimate; failure -> picks fall back to flagb5h
step('Model picks','picks.py',fatal=False)   # score / lock / grade picks + late-news flags (no AI step)
step('Build page','make_html.py')
bad=validate()
if bad: abort('; '.join(bad))
shutil.copy(A+'/ufc-stats-app.html',SITE+'/index.html'); shutil.copy(A+'/data.json',SITE+'/data.json')
for f in ('manifest.webmanifest','icon-192.png','icon-512.png','apple-touch-icon.png'): shutil.copy(A+'/web/'+f,SITE+'/'+f)
REPORT['published']=True; save(); print('published index.html + data.json')
