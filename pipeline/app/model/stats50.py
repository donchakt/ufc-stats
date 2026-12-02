"""r50 market-free stats model ("stats50"; LIVE from Dec 2, 2026, tdizzy pt503u). Research: /workspace/ufc-exp/r50 (STATE.md).
Never sees betting odds. Everything is strictly pre-fight and rebuilt from the UFCStats mirror on every pipeline run.
  1. Elo redesign (Glicko-style uncertainty): results weighted by margin (sig-strike share, knockdowns, finish/split) plus a
     performance score, idle decay toward the debut level after ~0.5 yr, division-change shift. Hyperparameters fitted on
     2008-2021 UFC fights (model/stats50.json 'elo'); frozen here.
  2. Side features (half-life 1.5 yr recency weighting): per-minute striking/grappling rates, accuracy/defence, opponent-adjusted
     rates, record/finish rates, damage (KO losses, strikes absorbed), age curve, reach/height/stance, layoff, weight-class moves.
  3. "Stat Elos": opponent-adjusted recency ratings for strike/head/distance/ground/control/TD/KD share and offence/defence
     Poisson ratings (fitted K/decay, model/stats50.json 'selo').
  4. Logistic regression (L2 0.01, standardised, mirrored rows, no intercept) on every completed UFC bout since 2008 before the
     scored date. Refit on each run, so it updates itself as results come in.
Backtest (walk-forward, frame of 2,723 fights with closing odds): 2022-23 log loss 0.6357 vs old gap+age 0.6411; 2024+ 0.6059 vs 0.6147.
API: score(bouts, cutoff=None) -> list of P(a wins) (None if a side cannot be resolved); bouts = dicts with
     a, b (UFCStats names or plain names), date (iso), wc (weight class text), five (0/1), optional dob_a/dob_b, reach_a/..., height_a/...
CLI: python3 stats50.py --selftest | --backtest YEAR"""
import os,sys,csv,json,math,datetime as dt
import numpy as np,pandas as pd
from scipy.optimize import minimize
HERE=os.path.dirname(os.path.abspath(__file__)); APP=os.path.dirname(HERE)
CFG=json.load(open(HERE+'/stats50.json'))
os.environ['UFC_NAME_SPLIT']='1'
sys.path.insert(0,os.path.abspath(APP+'/../backtest/tools'))
import prefight_profile as PP, data_ratings as DR
K=['kd','sl','sa','tl','ta','td','tda','sub','rev','ctrl','head','body','leg','dist','clin','grd','r1sl','r1sa','lastsl','lastsa']
WCL=[("Women's Strawweight",1115),("Women's Flyweight",1125),("Women's Bantamweight",1135),("Women's Featherweight",1145),
     ('Light Heavyweight',205),('Strawweight',115),('Flyweight',125),('Bantamweight',135),('Featherweight',145),('Lightweight',155),
     ('Welterweight',170),('Middleweight',185),('Heavyweight',265)]
def wcl(s):
    s=str(s or '').replace('\u2019',"'")
    for k,v in WCL:
        if k.lower() in s.lower(): return v
    return 0
# ---------------------------------------------------------------- bouts
def bouts_table(app_data=None):
    rows=[]
    for r in PP.RES:
        e=r['EVENT'].strip(); d=PP.EVD.get(e)
        if d is None: continue
        ab=[x.strip() for x in r['BOUT'].split(' vs. ')]
        if len(ab)!=2: continue
        st=PP.STX.get((e,r['BOUT'].strip()),[])
        rnd=int(r['ROUND'] or 1); last=PP.sec(r['TIME'])
        o=r['OUTCOME'].split('/'); wl=o[0] if len(o)==2 else '?'
        tf=r['TIME FORMAT']; sched=5 if tf.startswith('5 Rnd') else 3 if tf.startswith('3 Rnd') else (int(tf[0]) if tf[:1].isdigit() else 3)
        tot={s:{k:0 for k in K} for s in ab}
        for s in st:
            w=s['FIGHTER'].strip()
            if w not in tot: continue
            rn=int((s['ROUND'] or 'Round 0').split()[-1] or 0); t=tot[w]
            t['kd']+=int(float(s['KD'] or 0)); a,b=PP.of(s['SIG.STR.']); t['sl']+=a; t['sa']+=b
            if rn==1: t['r1sl']+=a; t['r1sa']+=b
            if rn==rnd: t['lastsl']+=a; t['lastsa']+=b
            a,b=PP.of(s['TOTAL STR.']); t['tl']+=a; t['ta']+=b
            a,b=PP.of(s['TD']); t['td']+=a; t['tda']+=b
            t['sub']+=int(float(s['SUB.ATT'] or 0)); t['rev']+=int(float(s['REV.'] or 0)); t['ctrl']+=PP.sec(s['CTRL'])
            for c,k in (('HEAD','head'),('BODY','body'),('LEG','leg'),('DISTANCE','dist'),('CLINCH','clin'),('GROUND','grd')): t[k]+=PP.of(s[c])[0]
        rows.append(dict(date=d,event=e,a=ab[0],b=ab[1],wl=wl,method=r['METHOD'].strip(),rnd=rnd,last=last,sched=sched,wc=r['WEIGHTCLASS'],
            title=int('Title' in r['WEIGHTCLASS']),has=1 if st else 0,**{'a_'+k:tot[ab[0]][k] for k in K},**{'b_'+k:tot[ab[1]][k] for k in K}))
    mend=max(PP.EVD.values())
    for r in csv.DictReader(open(DR.SUPP)):
        d=dt.date.fromisoformat(r['date'])
        if d<=mend: continue
        a=DR.resolve(r['winner']) or r['winner']; b=DR.resolve(r['loser']) or r['loser']
        x=dict(date=d,event=r['event'],a=a,b=b,wl='W',method=r['method'],rnd=int(r['round']),last=PP.sec(r['time']),sched=int(r['rounds_sched'] or 3),wc='',title=0,has=2)
        for k in K: x['a_'+k]=0; x['b_'+k]=0
        for s,p in (('a','w'),('b','l')):
            x[s+'_kd']=int(r[p+'_kd']); x[s+'_sl']=int(r[p+'_sl']); x[s+'_td']=int(r[p+'_td']); x[s+'_sub']=int(r[p+'_sub'])
        rows.append(x)
    seen=set((str(r['date']),tuple(sorted([r['a'],r['b']]))) for r in rows); mx=max(r['date'] for r in rows)
    ad=app_data
    if ad is None and os.path.exists(APP+'/app-data.json'): ad=json.load(open(APP+'/app-data.json'))
    for s,f in ((ad or {}).get('fighters') or {}).items():   # UFC.com results newer than the mirror (results only)
        me=f.get('mirror') or f['name']
        for x in f.get('last6',[]) or []:
            try: d=dt.date.fromisoformat(x[0])
            except Exception: continue
            if d<=mx or x[2] not in ('W','L','D','NC'): continue
            op=DR.resolve(x[1]) or x[1]; k=(str(d),tuple(sorted([me,op])))
            if k in seen: continue
            seen.add(k); y=dict(date=d,event='app',a=me,b=op,wl=x[2],method=x[3] or '',rnd=0,last=0,sched=3,wc='',title=0,has=3)
            for kk in K: y['a_'+kk]=0; y['b_'+kk]=0
            rows.append(y)
    return rows
TT={k:dict(dob=v.get('DOB'),h=v.get('HEIGHT'),r=v.get('REACH'),st=v.get('STANCE')) for k,v in PP.TOTT.items()}
def _dob(n,over=None):
    if over:
        try: return dt.datetime.fromisoformat(str(over)[:10])
        except Exception: pass
    v=(TT.get(n) or {}).get('dob')
    try: return dt.datetime.strptime(v,'%b %d, %Y')
    except Exception: return None
def _inch(s):
    if s is None or s=='--' or s=='': return np.nan
    if isinstance(s,(int,float)): return float(s)
    s=s.replace('"','').strip()
    if "'" in s: f,i=s.split("'"); return int(f)*12+int(i or 0)
    try: return float(s)
    except Exception: return np.nan
STN={'Orthodox':0,'Southpaw':1,'Switch':2}
# ---------------------------------------------------------------- engine
class Model:
    def __init__(s,upcoming=(),app_data=None):
        rows=bouts_table(app_data); up=[]
        for i,u in enumerate(upcoming):
            a=DR.resolve(u['a']) or u['a']; b=DR.resolve(u['b']) or u['b']
            x=dict(date=dt.date.fromisoformat(str(u['date'])[:10]),event='~upcoming',a=a,b=b,wl='?',method='',rnd=0,last=0,sched=5 if u.get('five') else 3,
                   wc=u.get('wc') or '',title=0,has=0,up=i)
            for k in K: x['a_'+k]=0; x['b_'+k]=0
            up.append(x)
        B=pd.DataFrame(rows+up); B['up']=B['up'] if 'up' in B else np.nan
        B['date']=pd.to_datetime(B.date); B=B.sort_values(['date','event','a'],kind='mergesort').reset_index(drop=True)
        s.B=B; s.U=upcoming; s.over={}
        for i,u in enumerate(upcoming):
            for side in 'ab':
                nm=DR.resolve(u[side]) or u[side]
                s.over[nm]=dict(dob=u.get('dob_'+side),r=u.get('reach_'+side),h=u.get('height_'+side),st=u.get('stance_'+side))
        s._prep()
    def _prep(s):
        B=s.B; s.names=pd.unique(pd.concat([B.a,B.b])); NID={n:i for i,n in enumerate(s.names)}
        s.IA=B.a.map(NID).values; s.IB=B.b.map(NID).values
        s.T=((B.date-pd.Timestamp('1993-01-01')).dt.days/365.25).values; s.YR=B.date.dt.year.values
        s.S=np.array([1. if w=='W' else 0. if w=='L' else .5 if w=='D' else np.nan for w in B.wl])
        m=B.method.str.lower()
        s.FIN=(m.str.contains('ko')|m.str.contains('sub')).values.astype(float)
        s.SPL=(m.str.contains('split')|m.str.contains('majority')).values.astype(float); s.DQ=m.str.contains('dq').values.astype(float)
        secs=((B.rnd.clip(lower=1)-1)*300+B.last).values; tot=B.sched.values*300.
        s.EARLY=np.where(s.FIN>0,1-np.clip(secs/np.maximum(tot,1),0,1),0)
        sgn=np.where(s.S==1,1,np.where(s.S==0,-1,0))
        s.SDS=sgn*(B.a_sl-B.b_sl).values/(B.a_sl+B.b_sl+10).values; s.KDD=sgn*np.clip((B.a_kd-B.b_kd).values,-3,3)
        s.HAS=(B.has==1).values
        s.SDA=(B.a_sl-B.b_sl).values/(B.a_sl+B.b_sl+10).values; s.KDA=np.clip((B.a_kd-B.b_kd).values,-3,3)
        s.CTA=(B.a_ctrl-B.b_ctrl).values/np.maximum(secs,60); s.TDA=np.clip((B.a_td-B.b_td).values,-6,6)
        s.WC=np.array([wcl(x) for x in B.wc]); s.secs=secs
        s.pre=(B.date<'2022').values
    # ---- 1. Elo / Glicko-perf
    def elo(s):
        P=CFG['elo']; B=s.B; NB=len(B); NF=len(s.names); IA,IB,T,S=s.IA,s.IB,s.T,s.S
        R=np.full(NF,P['DEBUT']); N=np.zeros(NF); L=np.full(NF,np.nan); W=np.zeros(NF); RD=np.full(NF,P['RD0'])
        ra_=np.empty(NB); rb_=np.empty(NB); da_=np.empty(NB); db_=np.empty(NB)
        Kk,RHO,I0,TAU,deb=P['K'],P['RHO'],P['IDLE0'],P['TAU'],P['DEBUT']; q=math.log(10)/400; C2=P['C']**2; RD0=P['RD0']
        for j in range(NB):
            a=IA[j]; b=IB[j]; t=T[j]
            for i in (a,b):
                if L[i]==L[i]:
                    y=t-L[i]; R[i]=deb+(R[i]-deb)*math.exp(-RHO*y-max(0.,y-I0)/TAU); RD[i]=min(RD0,math.sqrt(RD[i]**2+C2*y))
                w=s.WC[j]
                if w and W[i] and w!=W[i] and (w>1000)==(W[i]>1000):
                    R[i]=deb+(R[i]-deb)*(1-P['DIVS'])+(P['DIVU'] if w>W[i] else P['DIVD']); RD[i]=min(RD0,RD[i]*1.0+P['C'])
                if w: W[i]=w
            ra_[j]=R[a]; rb_[j]=R[b]; da_[j]=RD[a]; db_[j]=RD[b]
            sv=S[j]
            if B.wl.values[j]!='?': L[a]=t; L[b]=t   # completed bouts (incl. no contests) count as activity
            if sv!=sv: continue
            mu=1.
            if sv!=.5:
                if s.FIN[j]: mu=P['FIN']*(1+P['EARLY']*s.EARLY[j])
                elif s.SPL[j]: mu=P['SPLIT']
                elif s.DQ[j]: mu=P['DQ']
                if s.HAS[j]: mu=mu*max(.05,1+P['SD']*s.SDS[j]+P['KD']*s.KDD[j])
            if P['WP'] and s.HAS[j]:
                sv=(1-P['WP'])*sv+P['WP']/(1+math.exp(-(P['PA']*s.SDA[j]+P['PK']*s.KDA[j]+P['PC']*s.CTA[j]+P['PT']*s.TDA[j])))
            ga=1/math.sqrt(1+3*q*q*RD[b]**2/math.pi**2); gb=1/math.sqrt(1+3*q*q*RD[a]**2/math.pi**2)
            ea=1/(1+10**(-ga*(R[a]-R[b])/400)); eb=1/(1+10**(-gb*(R[b]-R[a])/400))
            d2a=1/(q*q*ga*ga*ea*(1-ea)); d2b=1/(q*q*gb*gb*eb*(1-eb))
            ia=1/RD[a]**2+1/d2a; ib=1/RD[b]**2+1/d2b
            R[a]+=Kk/65.*mu*q/ia*ga*(sv-ea); R[b]+=Kk/65.*mu*q/ib*gb*((1-sv)-eb)
            RD[a]=max(P['RDMIN'],math.sqrt(1/ia)); RD[b]=max(P['RDMIN'],math.sqrt(1/ib))
            N[a]+=1; N[b]+=1
        d=(ra_-rb_)/400*math.log(10); g=1/np.sqrt(1+3*q*q*(da_**2+db_**2)/math.pi**2)
        return d*g,(da_-db_)/100
    # ---- 2. side features
    def sides(s,H,M0=15.):
        B=s.B; pre=s.pre
        def mins_of(r): return max(((max(r.rnd,1)-1)*300+r.last)/60,0.5)
        hb=B[pre&(B.has==1)]; M=sum(mins_of(r) for r in hb.itertuples())*2
        POP=dict(sl=(hb.a_sl.sum()+hb.b_sl.sum())/M,td=(hb.a_td.sum()+hb.b_td.sum())/M,kd=(hb.a_kd.sum()+hb.b_kd.sum())/M,sub=(hb.a_sub.sum()+hb.b_sub.sum())/M,
                 ctrl=(hb.a_ctrl.sum()+hb.b_ctrl.sum())/60/M,head=(hb.a_head.sum()+hb.b_head.sum())/M)
        POP['acc']=(hb.a_sl.sum()+hb.b_sl.sum())/(hb.a_sa.sum()+hb.b_sa.sum()); POP['tdacc']=(hb.a_td.sum()+hb.b_td.sum())/max(1,(hb.a_tda.sum()+hb.b_tda.sum()))
        hist={}; out=[]; TY=s.T
        NANK=('slpm','sapm','td15','otd15','kd15','kda15','sub15','osub15','ctrl','octrl','headab','acc','sdef','tdacc','tdd','sl_adj','sa_adj','td_adj','otd_adj','ctrl_adj','net3','abs3','hab3','abs_car','kda_car','abs_last','war_last')
        for j,r in enumerate(B.itertuples()):
            t=TY[j]; mn=mins_of(r); w=wcl(r.wc); sides=[]
            for me in (r.a,r.b):
                h=hist.get(me,[]); f={}; hs=[]
                n=len(h); f['n']=n; f['logn']=math.log1p(n); f['debut']=int(n==0)
                ov=s.over.get(me) or {}
                tt=TT.get(me) or {}
                d=_dob(me)
                if d is None: d=_dob(me,ov.get('dob'))
                f['age']=(r.date.to_pydatetime()-d).days/365.25 if d else np.nan
                f['reach']=_inch(tt.get('r')); f['height']=_inch(tt.get('h'))
                if f['reach']!=f['reach'] and ov.get('r'): f['reach']=_inch(ov.get('r'))
                if f['height']!=f['height'] and ov.get('h'): f['height']=_inch(ov.get('h'))
                f['stance']=STN.get(tt.get('st') or ov.get('st'),np.nan)
                f['layoff']=t-h[-1]['t'] if n else np.nan
                f['short']=int(n>0 and f['layoff']<0.25)
                f['wcup']=int(n>0 and w and h[-1]['w'] and (w>1000)==(h[-1]['w']>1000) and w>h[-1]['w']); f['wcdn']=int(n>0 and w and h[-1]['w'] and (w>1000)==(h[-1]['w']>1000) and w<h[-1]['w'])
                if n:
                    ww=np.array([0.5**((t-x['t'])/H) for x in h])
                    hs=[x for x in h if x['has']]; wh=np.array([0.5**((t-x['t'])/H) for x in hs])
                    S_=np.array([x['s'] for x in h])
                    f['wr']=(np.sum(ww*S_)+1*.5)/(ww.sum()+1); f['finr']=(np.sum(ww*np.array([x['fin']*(x['s']==1) for x in h]))+.3)/(ww.sum()+1)
                    f['kol']=sum(x['ko']*(x['s']==0) for x in h); f['kol2']=sum(x['ko']*(x['s']==0) for x in h[-2:]); f['finl']=sum(x['fin']*(x['s']==0) for x in h)
                    f['l3']=sum(x['s']==0 for x in h[-3:]); f['w3']=sum(x['s']==1 for x in h[-3:])
                    st=0
                    for x in reversed(h):
                        if x['s']==1 and st>=0: st+=1
                        elif x['s']==0 and st<=0: st-=1
                        else: break
                    f['streak']=st
                else:
                    for k in ('wr','finr'): f[k]=np.nan
                    for k in ('kol','kol2','finl','l3','w3','streak'): f[k]=0
                if hs:
                    Mi=np.array([x['mins'] for x in hs]); WM=np.sum(wh*Mi)
                    A_=lambda k: np.array([x[k] for x in hs])
                    def rate(k,pop,m0=M0): return (np.sum(wh*A_(k))+m0*pop)/(WM+m0)
                    f['slpm']=rate('sl',POP['sl']); f['sapm']=rate('osl',POP['sl']); f['td15']=15*rate('td',POP['td']); f['otd15']=15*rate('otd',POP['td'])
                    f['kd15']=15*rate('kd',POP['kd']); f['kda15']=15*rate('okd',POP['kd']); f['sub15']=15*rate('sub',POP['sub']); f['osub15']=15*rate('osub',POP['sub'])
                    f['ctrl']=rate('ctrl',POP['ctrl']); f['octrl']=rate('octrl',POP['ctrl']); f['headab']=rate('ohead',POP['head'])
                    sa=np.sum(wh*A_('sa')); sl=np.sum(wh*A_('sl')); osa=np.sum(wh*A_('osa')); osl=np.sum(wh*A_('osl'))
                    f['acc']=(sl+100*POP['acc'])/(sa+100); f['sdef']=1-(osl+100*POP['acc'])/(osa+100)
                    tda=np.sum(wh*A_('tda')); td=np.sum(wh*A_('td')); otda=np.sum(wh*A_('otda')); otd=np.sum(wh*A_('otd'))
                    f['tdacc']=(td+8*POP['tdacc'])/(tda+8); f['tdd']=1-(otd+8*POP['tdacc'])/(otda+8)
                    f['sl_adj']=np.sum(wh*(A_('sl')-Mi*A_('op_sapm')))/(WM+M0); f['sa_adj']=np.sum(wh*(A_('osl')-Mi*A_('op_slpm')))/(WM+M0)
                    f['td_adj']=15*np.sum(wh*(A_('td')-Mi*A_('op_otd')))/(WM+M0); f['otd_adj']=15*np.sum(wh*(A_('otd')-Mi*A_('op_td')))/(WM+M0)
                    f['ctrl_adj']=np.sum(wh*(A_('ctrl')-Mi*A_('op_octrl')))/(WM+M0)
                    l3=hs[-3:]; m3=sum(x['mins'] for x in l3)
                    f['net3']=(sum(x['sl']-x['osl'] for x in l3))/(m3+5); f['abs3']=sum(x['osl'] for x in l3)/100; f['hab3']=sum(x['ohead'] for x in l3)/100
                    f['abs_car']=sum(x['osl'] for x in hs)/100; f['kda_car']=sum(x['okd'] for x in hs)
                    f['abs_last']=hs[-1]['osl']/100; f['war_last']=int(hs[-1]['osl']>=80 or hs[-1]['okd']>0)
                else:
                    for k in NANK: f[k]=np.nan
                f['net']=f['slpm']-f['sapm'] if hs else np.nan
                f['trend']=f['net3']-f['net'] if hs else np.nan
                sides.append(f)
            out.append(sides)
            sv=1. if r.wl=='W' else 0. if r.wl=='L' else .5 if r.wl=='D' else None
            if sv is None: continue
            m=r.method.lower(); fin=int('ko' in m or 'sub' in m); ko=int('ko' in m)
            for i,(me,p,q) in enumerate(((r.a,'a_','b_'),(r.b,'b_','a_'))):
                o=sides[1-i]; g=lambda k:getattr(r,k)
                fx=lambda v,dflt: v if v==v else dflt
                hist.setdefault(me,[]).append(dict(t=t,w=w,has=int(r.has==1),mins=mn,s=sv if i==0 else 1-sv,fin=fin,ko=ko,
                     sl=g(p+'sl'),sa=g(p+'sa'),td=g(p+'td'),tda=g(p+'tda'),kd=g(p+'kd'),sub=g(p+'sub'),ctrl=g(p+'ctrl')/60,
                     osl=g(q+'sl'),osa=g(q+'sa'),otd=g(q+'td'),otda=g(q+'tda'),okd=g(q+'kd'),osub=g(q+'sub'),octrl=g(q+'ctrl')/60,ohead=g(q+'head'),
                     op_sapm=fx(o['sapm'],POP['sl']),op_slpm=fx(o['slpm'],POP['sl']),op_otd=fx(o['otd15']/15,POP['td']) if o['otd15']==o['otd15'] else POP['td'],
                     op_td=o['td15']/15 if o['td15']==o['td15'] else POP['td'],op_octrl=fx(o['octrl'],POP['ctrl'])))
        return pd.DataFrame([x[0] for x in out]),pd.DataFrame([x[1] for x in out])
    # ---- 3. stat Elos
    STATS={'sig':('a_sl','b_sl'),'head':('a_head','b_head'),'ctrl':('a_ctrl','b_ctrl'),'td':('a_td','b_td'),'kd':('a_kd','b_kd'),'dist':('a_dist','b_dist'),'grd':('a_grd','b_grd')}
    def selo(s):
        B=s.B; NB=len(B); NF=len(s.names); IA,IB,T=s.IA,s.IB,s.T; out={}
        mins=np.maximum(s.secs/60,0.5)
        for st,(Kk,tau) in ((k[3:],v) for k,v in CFG['selo'].items() if k.startswith('sh_')):
            xa=B[s.STATS[st][0]].values.astype(float); xb=B[s.STATS[st][1]].values.astype(float)
            R=np.zeros(NF); L=np.full(NF,np.nan); pa=np.zeros(NB); pb=np.zeros(NB)
            for j in range(NB):
                a,b=IA[j],IB[j]
                for i in (a,b):
                    if L[i]==L[i]: R[i]*=math.exp(-(T[j]-L[i])/tau)
                pa[j]=R[a]; pb[j]=R[b]
                if B.wl.values[j]!='?': L[a]=T[j]; L[b]=T[j]
                if not s.HAS[j]: continue
                e=1/(1+math.exp(-(R[a]-R[b]))); sh=(xa[j]+1)/(xa[j]+xb[j]+2); w=min(1.,(xa[j]+xb[j])/20)
                R[a]+=Kk*w*(sh-e); R[b]-=Kk*w*(sh-e)
            out['sh_'+st]=pa-pb
        for st,(Kk,tau) in ((k[3:],v) for k,v in CFG['selo'].items() if k.startswith('od_')):
            xa=B[s.STATS[st][0]].values.astype(float); xb=B[s.STATS[st][1]].values.astype(float)
            pre=(s.YR<2022)&s.HAS; mu=(xa[pre].sum()+xb[pre].sum())/(2*mins[pre].sum())
            O=np.zeros(NF); Dd=np.zeros(NF); L=np.full(NF,np.nan); oa=np.zeros(NB); ob=np.zeros(NB); da=np.zeros(NB); db=np.zeros(NB)
            for j in range(NB):
                a,b=IA[j],IB[j]
                for i in (a,b):
                    if L[i]==L[i]: f=math.exp(-(T[j]-L[i])/tau); O[i]*=f; Dd[i]*=f
                oa[j]=O[a]; ob[j]=O[b]; da[j]=Dd[a]; db[j]=Dd[b]
                if B.wl.values[j]!='?': L[a]=T[j]; L[b]=T[j]
                if not s.HAS[j]: continue
                m=mins[j]; ea=mu*m*math.exp(O[a]-Dd[b]); eb=mu*m*math.exp(O[b]-Dd[a])
                ga=(xa[j]-ea)/(ea+5); gb=(xb[j]-eb)/(eb+5)
                O[a]+=Kk*ga; Dd[b]-=Kk*ga; O[b]+=Kk*gb; Dd[a]-=Kk*gb
            out['off_'+st]=oa-ob; out['def_'+st]=da-db
        return pd.DataFrame(out)
    # ---- 4. design + fit
    def design(s):
        z,rd=s.elo(); A,Bf=s.sides(CFG['H'])
        WCV=s.WC.astype(float); WLB=np.where(WCV>1000,WCV-1000,np.where(WCV==0,170,WCV)); WOM=(WCV>1000).astype(float); FIVE=(s.B.sched.values==5).astype(float)
        ageA=A.age.values; ageB=Bf.age.values; ok=~np.isnan(ageA)&~np.isnan(ageB); ag=np.where(ok,ageA-ageB,0)
        def dif(k):
            med=np.nanmedian(np.r_[A[k].values[s.pre],Bf[k].values[s.pre]])
            return A[k].fillna(med).values.astype(float)-Bf[k].fillna(med).values.astype(float)
        c={'elo':z}
        for k in CFG['features']:
            if k=='elo': continue
            if k=='age': c[k]=ag
            elif k=='age2': c[k]=np.where(ok,(ageA-30)**2-(ageB-30)**2,0)/10
            elif k=='age33': c[k]=np.where(ok,np.maximum(0,ageA-33)-np.maximum(0,ageB-33),0)
            elif k=='age_x_lb': c[k]=ag*(WLB-170)/50
            elif k=='age_x_women': c[k]=ag*WOM
            elif k=='age_x_five': c[k]=ag*FIVE
            elif k=='south': c[k]=((A.stance==1)&(Bf.stance==0)).astype(float).values-((Bf.stance==1)&(A.stance==0)).astype(float).values
            elif k=='switch': c[k]=(A.stance==2).astype(float).values-(Bf.stance==2).astype(float).values
            elif k=='layoff_c': c[k]=np.clip(A.layoff.fillna(1).values,0,4)-np.clip(Bf.layoff.fillna(1).values,0,4)
            elif k=='five_x_elo': c[k]=z*FIVE
            elif k=='rd': c[k]=rd
            elif k.startswith(('sh_','off_','def_')): continue
            else: c[k]=dif(k)
        SE=s.selo()
        X=pd.DataFrame(c); X=pd.concat([X,SE],axis=1)[CFG['features']]
        return X
    def fit_predict(s,train_mask,pred_idx,X=None):
        X=s.design() if X is None else X; Xv=X.values.astype(float)
        tr=train_mask&~np.isnan(s.S)&(s.YR>=CFG['train_from'])&(s.S!=.5)
        Zt=np.r_[Xv[tr],-Xv[tr]]; yt=np.r_[s.S[tr],1-s.S[tr]]; sd=Zt.std(0)+1e-9; Zs=Zt/sd; lam=CFG['lam']
        f=lambda b: np.mean(np.logaddexp(0,-Zs@b)*yt+np.logaddexp(0,Zs@b)*(1-yt))+lam*np.sum(b*b)
        def g(b): p=1/(1+np.exp(-(Zs@b))); return Zs.T@(p-yt)/len(yt)+2*lam*b
        b=minimize(f,np.zeros(Zs.shape[1]),jac=g,method='L-BFGS-B').x
        return 1/(1+np.exp(-((Xv[pred_idx]/sd)@b))),dict(n_train=int(tr.sum()),coef=dict(zip(X.columns,(b/sd).round(5).tolist())))
def score(bouts,app_data=None,return_info=False):
    """P(a wins) for each upcoming bout (dicts as in the module doc), fitted on every completed bout before the earliest bout date."""
    if not bouts: return ([],{}) if return_info else []
    M=Model(bouts,app_data); up=M.B.up.values; idx=np.where(~np.isnan(up))[0]
    first=min(dt.date.fromisoformat(str(b['date'])[:10]) for b in bouts)
    train=(M.B.date<pd.Timestamp(first)).values
    p,info=M.fit_predict(train,idx); out=[None]*len(bouts)
    for j,pp in zip(idx,p): out[int(up[j])]=round(float(pp),4)
    info.update(n_bouts=len(M.B),last_bout=str(M.B[M.B.wl!='?'].date.max().date()),version=CFG['version'])
    return (out,info) if return_info else out
def backtest(year):
    """walk-forward check: fit on bouts before Jan 1 YEAR, predict that year's completed bouts. Returns (bouts frame rows, p)."""
    M=Model(); X=M.design(); m=(M.YR==year)&~np.isnan(M.S)&(M.S!=.5)
    p,info=M.fit_predict((M.YR<year),np.where(m)[0],X); return M.B[m],p,info
if __name__=='__main__':
    if '--backtest' in sys.argv:
        Y=int(sys.argv[sys.argv.index('--backtest')+1]); Bm,p,info=backtest(Y); yv=(Bm.wl=='W').values.astype(float)
        print(Y,'n',len(p),'log loss',round(float(np.mean(-np.log(np.where(yv==1,p,1-p)))),4),'n_train',info['n_train'])
        pd.DataFrame(dict(date=Bm.date.dt.date.astype(str),a=Bm.a,b=Bm.b,p=p)).to_csv(f'/tmp/stats50_bt_{Y}.csv',index=False)
    else:
        r,info=score([dict(a='Israel Adesanya',b='Roman Kopylov',date='2026-12-05',wc='Middleweight',five=1)],return_info=True); print(r,info['n_train'],info['last_bout'])
