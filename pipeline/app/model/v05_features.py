"""PIPELINE COPY of backtest/studies/style-matchup/features.py (feature part only, unchanged maths) for the v0.5-fit port.
Pre-fight continuous style vectors + archetype labels for every study bout (README.md, Part 1/2).
Writes bouts.json (one row per bout, fav frame) and labels.csv (fighter, date, label, tags, metrics).
Only fights dated strictly before each bout date are used. Outcomes enter only as the label y (fav_won)
and, for the style-record feature, as results of EARLIER fights."""
import os,sys,csv,json,math,re,unicodedata,collections,datetime as dt
import numpy as np
os.environ['UFC_NAME_SPLIT']='1'
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.abspath(HERE+'/../..')+'/'; BT=ROOT+'backtest/'
sys.path.insert(0,BT+'tools')   # pipeline copy of the analyst tools (same UFCStats mirror)
import prefight_profile as PP
import data_ratings as DR
TUNE_END=dt.date(2022,1,1); POP0=dt.date(2005,1,1)
HL=3.0
def wfun(k): return 0.5**(k/HL)
# ---------------- per-fight raw records ----------------
KEYS=['kd','sl','sa','td','tda','sub','rev','ctrl','head','body','leg','dist','clin','grd']
def zero(): return {k:0 for k in KEYS}
FX=collections.defaultdict(list)
for r in PP.RES:
    e=r['EVENT'].strip(); d=PP.EVD.get(e)
    if d is None: continue
    ab=[x.strip() for x in r['BOUT'].split(' vs. ')]
    if len(ab)!=2: continue
    rows=PP.STX.get((e,r['BOUT'].strip()),[])
    rnd=int(r['ROUND'] or 1); last=PP.sec(r['TIME']); mins=((rnd-1)*300+last)/60
    o=r['OUTCOME'].split('/'); meth=r['METHOD'].strip()
    for i,(me,op) in enumerate(((ab[0],ab[1]),(ab[1],ab[0]))):
        tot={'me':zero(),'op':zero()}; early={'me':0,'op':0}; late={'me':0,'op':0}; emin=lmin=0.0
        for s in rows:
            who=s['FIGHTER'].strip()
            if who not in (me,op): continue
            sd='me' if who==me else 'op'; t=tot[sd]
            rn=int((s['ROUND'] or 'Round 0').split()[-1] or 0)
            t['kd']+=int(float(s['KD'] or 0)); a,b=PP.of(s['SIG.STR.']); t['sl']+=a; t['sa']+=b
            a,b=PP.of(s['TD']); t['td']+=a; t['tda']+=b; t['sub']+=int(float(s['SUB.ATT'] or 0)); t['rev']+=int(float(s['REV.'] or 0))
            t['ctrl']+=PP.sec(s['CTRL'] or '0:00')
            for k,c in (('head','HEAD'),('body','BODY'),('leg','LEG'),('dist','DISTANCE'),('clin','CLINCH'),('grd','GROUND')): t[k]+=PP.of(s.get(c))[0]
            if rnd>=3:
                if rn<=2: early[sd]+=PP.of(s['SIG.STR.'])[0]
                else: late[sd]+=PP.of(s['SIG.STR.'])[0]
        if rnd>=3:
            emin=10.0; lmin=(rnd-3)*5+last/60
        wl=o[i] if len(o)==2 else '?'
        FX[me].append(dict(date=d,opp=op,wl=wl.strip(),method=meth,mins=mins,has=bool(rows),me=tot['me'],op=tot['op'],
                           e_sl=early['me'],l_sl=late['me'],emin=emin,lmin=lmin))
for k in FX: FX[k].sort(key=lambda f:f['date'])
# ---------------- population priors (2005..2021 fights) ----------------
def pool(fs,weights):
    S=collections.defaultdict(float)
    for f,w in zip(fs,weights):
        if w<=0: continue
        S['n']+=w; S['kol']+=w*int(f['wl']=='L' and 'KO' in f['method'])
        if not f['has']: continue
        m=f['mins']; S['mins']+=w*m; S['ctrl']+=w*f['me']['ctrl']/60; S['octrl']+=w*f['op']['ctrl']/60
        for k in KEYS:
            if k!='ctrl': S[k]+=w*f['me'][k]; S['o'+k]+=w*f['op'][k]
        if f['emin']>0 and f['lmin']>0:
            S['e_sl']+=w*f['e_sl']; S['l_sl']+=w*f['l_sl']; S['emin']+=w*f['emin']; S['lmin']+=w*f['lmin']
    return S
allp=[f for fs in FX.values() for f in fs if POP0<=f['date']<TUNE_END]
P=pool(allp,[1]*len(allp))
def rt(a,b): return P[a]/P[b]
PR=dict(SLpM=rt('sl','mins'),SApM=rt('osl','mins'),acc=rt('sl','sa'),strdef=1-rt('osl','osa'),TDA15=15*rt('tda','mins'),
        TD15=15*rt('td','mins'),TDacc=rt('td','tda'),TDD=1-rt('otd','otda'),ctrl=rt('ctrl','mins'),octrl=rt('octrl','mins'),
        REV15=15*rt('rev','mins'),getup=rt('octrl','otd'),SUB15=15*rt('sub','mins'),KD15=15*rt('kd','mins'),KDA15=15*rt('okd','mins'),
        head=rt('head','sl'),body=rt('body','sl'),leg=rt('leg','sl'),dist=rt('dist','sl'),clin=rt('clin','sl'),grd=rt('grd','sl'),
        OLEGpM=rt('oleg','mins'),erate=rt('e_sl','emin'),lrate=rt('l_sl','lmin'),KOL=rt('kol','n'))
M0=15.; KA=50.; KT=8.; KS=60.; KG=4.; KP=5.
def metrics(S):
    m=S['mins']; g=lambda a,pr,k: (S[a]+k*pr)
    v=dict(
      SLpM=(S['sl']+M0*PR['SLpM'])/(m+M0), SApM=(S['osl']+M0*PR['SApM'])/(m+M0),
      acc=(S['sl']+KA*PR['acc'])/(S['sa']+KA), strdef=1-(S['osl']+KA*(1-PR['strdef']))/(S['osa']+KA),
      TDA15=15*(S['tda']+M0*PR['TDA15']/15)/(m+M0), TD15=15*(S['td']+M0*PR['TD15']/15)/(m+M0),
      TDacc=(S['td']+KT*PR['TDacc'])/(S['tda']+KT), TDD=1-(S['otd']+KT*(1-PR['TDD']))/(S['otda']+KT),
      ctrl=(S['ctrl']+M0*PR['ctrl'])/(m+M0), octrl=(S['octrl']+M0*PR['octrl'])/(m+M0),
      REV15=15*(S['rev']+M0*PR['REV15']/15)/(m+M0), getup=(S['octrl']+KG*PR['getup'])/(S['otd']+KG),
      SUB15=15*(S['sub']+M0*PR['SUB15']/15)/(m+M0), KD15=15*(S['kd']+M0*PR['KD15']/15)/(m+M0), KDA15=15*(S['okd']+M0*PR['KDA15']/15)/(m+M0),
      OLEGpM=(S['oleg']+M0*PR['OLEGpM'])/(m+M0), KOL=(S['kol']+3*PR['KOL'])/(S['n']+3))
    for k in ('head','body','leg','dist','clin','grd'): v[k]=(S[k]+KS*PR[k])/(S['sl']+KS)
    v['pace']=math.log((S['l_sl']+KP*PR['lrate'])/(S['lmin']+KP))-math.log((S['e_sl']+KP*PR['erate'])/(S['emin']+KP))
    return v
METRICS=['SLpM','SApM','acc','strdef','TDA15','TD15','TDacc','TDD','ctrl','octrl','REV15','getup','SUB15','KD15','KDA15',
         'head','body','leg','dist','clin','grd','OLEGpM','pace','KOL']
TOTT=PP.TOTT
def inch(s):
    m=re.match(r"(\d+)' ?(\d+)",s or '');
    if m: return int(m[1])*12+int(m[2])
    m=re.match(r'(\d+)"',s or ''); return int(m[1]) if m else None
def age(name,d):
    try: return (d-dt.datetime.strptime(TOTT[name]['DOB'].strip(),'%b %d, %Y').date()).days/365.25
    except Exception: return None
CACHE={}
def vec(name,d):
    key=(name,d)
    if key in CACHE: return CACHE[key]
    fs=[f for f in FX.get(name,[]) if f['date']<d]
    ws=[wfun(len(fs)-1-i) for i in range(len(fs))]
    v=metrics(pool(fs,ws))
    t=TOTT.get(name,{})
    v.update(n=len(fs),kol_n=sum(1 for f in fs if f['wl']=='L' and 'KO' in f['method']),
             layoff=(d-fs[-1]['date']).days if fs else None,stance=(t.get('STANCE') or '').strip() or 'unknown',
             reach=inch(t.get('REACH')),height=inch(t.get('HEIGHT')),age=age(name,d),
             hist=[(str(f['date']),f['opp'],f['wl']) for f in fs])
    CACHE[key]=v; return v
