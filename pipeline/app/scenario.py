"""Scenario pick + 4.4.4 (Dec 28, 2026, tdizzy pt629u). DISPLAY + TRACKING ONLY: never changes the Picks model, v0.4.4,
the stats number, analyst tables or tdizzy's own picks. Called by picks.py at the end of its run (so GitHub Actions computes it).

4.4.4 = the three-rule test model (box script /workspace/ufc-analyst/backtest/tools/track_v044_combo3.py, combo3), ported here:
  baseline = the app's v0.4.4 pick (analyst tables override auto tables) -> G1 + G2 layoff guards -> weaker-chin filter on the
  underdogs the ORIGINAL v0.4.4 picked (underdog durability < favourite durability -> favourite) -> kick rule (current pick is the
  favourite and underdog kicks >= favourite leg-kick defence + 4 -> underdog).
Scenario pick = tdizzy's 8-row checklist (first row that fits decides; favourite/underdog by market odds):
  1 no clear favourite (pick'em) -> Stats | 2 no model picks the underdog -> favourite | 3 v0.4.4, 4.4.4 & Stats all pick the underdog -> underdog
  4 either fighter < 3 UFC fights -> Stats | 5 only v0.4.4 picks the underdog -> favourite | 6 4.4.4 picks the underdog, Stats doesn't -> underdog
  7 only Stats picks the underdog -> favourite | 8 anything else -> Picks
  No odds -> 'waiting for odds' (no favourite/underdog, row 1 is not matched).
Writes bout['tk']['sc'] (scenario) and bout['tk']['c4'] (4.4.4) in app-data.json, and keeps the pre-fight record in
picks.json['scenario'] (refreshed until the card starts, then frozen = the last pre-fight value)."""
import os, csv, json, re, unicodedata, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
MIRROR = os.path.join(HERE, '..', 'sources', 'featherweight', 'ufcstats-mirror')

ROWS = {
 1: ("No clear favourite (even odds)", "Stats", "1\u20130 (100%)"),
 2: ("No model picks the underdog", "The favourite", "25\u20135 (83%)"),
 3: ("v0.4.4, 4.4.4 & Stats all pick the underdog", "The underdog", "6\u20131 (86%)"),
 4: ("A fighter has fewer than 3 UFC fights", "Stats", "5\u20130 (100%)"),
 5: ("Only v0.4.4 picks the underdog", "The favourite", "1\u20130 (100%)"),
 6: ("4.4.4 picks the underdog, Stats doesn't", "The underdog", "3\u20130 (100%)"),
 7: ("Only Stats picks the underdog", "The favourite", "2\u20130 (100%)"),
 8: ("Anything else", "Picks", "0 fights yet"),
}

def nm(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return ' '.join(t for t in re.sub(r'[^a-z ]', ' ', s).split() if t not in ('jr', 'sr', 'ii', 'iii'))

def other(s): return 'b' if s == 'a' else 'a'

# ---------------- mirror history: layoffs (same as the box tracker) ----------------
_FIGHTS = None
def mirror_fights():
    global _FIGHTS
    if _FIGHTS is None:
        dates = {}
        try:
            for e in csv.DictReader(open(os.path.join(MIRROR, 'ufc_event_details.csv'), encoding='utf-8')):
                try: dates[e['EVENT'].strip()] = dt.datetime.strptime(e['DATE'].strip(), '%B %d, %Y').date().isoformat()
                except Exception: pass
            out = []
            for r in csv.DictReader(open(os.path.join(MIRROR, 'ufc_fight_results.csv'), encoding='utf-8')):
                if ' vs. ' not in r['BOUT']: continue
                f1, f2 = [x.strip() for x in r['BOUT'].split(' vs. ', 1)]
                out.append((dates.get(r['EVENT'].strip()), nm(f1), nm(f2)))
            _FIGHTS = out
        except Exception:
            _FIGHTS = []
    return _FIGHTS

def layoff_days(name, iso, f=None):
    n = nm(name)
    h = sorted(d for d, a, b in mirror_fights() if d and d < iso and n in (a, b))
    if h: return (dt.date.fromisoformat(iso) - dt.date.fromisoformat(h[-1])).days
    l6 = [x[0] for x in ((f or {}).get('hist') or (f or {}).get('last6') or []) if x and x[0] and x[0] < iso]   # fallback if the mirror is unavailable
    return (dt.date.fromisoformat(iso) - dt.date.fromisoformat(max(l6))).days if l6 else None

# ---------------- guards (G1 + G2), same as the analyst engine ----------------
def hu(x):
    import math
    return int(math.floor(x + 0.5))

def guards(base, p_mkt_a, lay_a, lay_b):
    r = dict(base); fired = []
    lay = {'a': lay_a, 'b': lay_b}
    mp = lambda s: None if p_mkt_a is None else round(100 * (p_mkt_a if s == 'a' else 1 - p_mkt_a), 1)
    def flip(s, why):
        m = mp(s); r['side'] = s; r['conf'] = int(hu(max(52, min(58, m)))) if m is not None else 52; fired.append(why)
    side = r['side']
    if r['conf'] < 58 or (mp(side) is not None and 40 <= mp(side) <= 60):
        lp, lo = lay[side], lay[other(side)]
        if lp is not None and lo is not None and lp >= 730 and lo <= 365: flip(other(side), 'G1')
    s2 = r['side']; l2 = lay[s2]
    if l2 is not None and l2 >= 365:
        cap = 60 if l2 >= 730 else 70
        if r['conf'] > cap: r['conf'] = cap; fired.append('G2')
    r['fired'] = fired
    return r

def combo3(base, T, p_mkt_a, lay_a, lay_b):
    """base = dict(side, conf) = v0.4.4; T = {row: [a, b]} table values (canon applied by caller)."""
    val = lambda row, s: (T.get(row) or [None, None])[0 if s == 'a' else 1]
    mf = None if p_mkt_a is None or p_mkt_a == 0.5 else ('a' if p_mkt_a > 0.5 else 'b')
    fired = []
    def chin(s):
        if mf is None or s == mf or base['side'] == mf: return s
        dd, fd = val('durability', s), val('durability', mf)
        if dd is not None and fd is not None and dd < fd:
            fired.append('chin'); return mf
        return s
    def kick(s):
        if mf is None or s != mf: return s
        dog = other(mf); dk, fl = val('kicks', dog), val('leg-kick defence', mf)
        if dk is not None and fl is not None and dk - fl >= 4:
            fired.append('kick'); return dog
        return s
    g = guards(base, p_mkt_a, lay_a, lay_b)
    fired += g['fired']
    s_g = g['side']
    s = kick(chin(s_g))
    conf = g['conf']
    if s != s_g:
        conf = base['conf']
        l = lay_a if s == 'a' else lay_b
        if l is not None and l >= 365:
            cap = 60 if l >= 730 else 70
            if conf > cap: conf = cap; fired.append('G2')
    return dict(side=s, conf=int(conf), fired=fired, mf=mf)

# ---------------- tables used for the chin / kick rules (same choice as the box tracker) ----------------
def tables_for(FLG, VF, VA, e, b, fa, fb, pm, OVR, auto_ok=True):
    ta, tb = FLG.table(b['a'], b.get('sa')), FLG.table(b['b'], b.get('sb'))
    T = T_rules = None
    if ta and tb:
        T = {k: [ta['rows'][k], tb['rows'][k]] for k in VF.ROWSET if k in ta['rows'] and k in tb['rows']}
        T_rules = {k: [ta['rows'].get(k), tb['rows'].get(k)] for k in VF.ROWSET if k in ta['rows'] or k in tb['rows']}
    if T is None or not VF.ratings_edge(T, 3)['usable']:
        if not auto_ok: return None
        try:
            ra = VA.compute(e['iso'], fa.get('mirror'), fb.get('mirror'), None if pm is None else pm / 100, None, OVR)
            if ra and ra.get('tables') and not ra.get('insufficient'):
                r0, r1 = ra['tables'][0].get('rows') or {}, ra['tables'][1].get('rows') or {}
                val = lambda x: x.get('v') if isinstance(x, dict) else x
                T_rules = {k: [val(r0.get(k)), val(r1.get(k))] for k in set(r0) | set(r1)}
        except Exception:
            return None
    return VF.canon(T_rules) if T_rules else None

# ---------------- checklist ----------------
def scenario(pm, v4, c4, st, pk, n_a, n_b, names):
    """pm = no-vig % for a (None = no odds). Sides 'a'/'b'/None. st = stats % for a (p50 or p50_debut). Returns dict for tk['sc']."""
    miss = []
    if pm is None:
        return dict(st='odds', c4=c4, **({'v': v4} if v4 else {}))
    stats = None if st is None else ('a' if st > 50 else 'b' if st < 50 else None)
    if pm == 50:
        row = 1
        if stats: pick = stats
        elif st == 50: pick = None; miss.append('Stats is exactly 50%')
        else:
            miss.append('Stats'); pick = pk
    else:
        fav = 'a' if pm > 50 else 'b'; dog = other(fav)
        if stats is None and st is not None and st != 50: stats = fav
        if st == 50: stats = fav          # exact 50% counts as the favourite (as in the 49-fight study)
        mods = {'Picks': pk, 'v0.4.4': v4, '4.4.4': c4, 'Stats': stats}
        for k, s in mods.items():
            if s is None: miss.append(k)
        D = {k: (s == dog) for k, s in mods.items()}
        thin = None
        try: thin = min(int(n_a), int(n_b)) < 3
        except Exception: miss.append('UFC fight count')
        if not any(D.values()) and not miss: row, pick = 2, fav
        elif D['v0.4.4'] and D['4.4.4'] and D['Stats']: row, pick = 3, dog
        elif thin: row, pick = 4, (stats or pk or fav)
        elif D['v0.4.4'] and not D['4.4.4'] and not D['Stats'] and not D['Picks'] and not miss: row, pick = 5, fav
        elif D['4.4.4'] and not D['Stats'] and stats is not None: row, pick = 6, dog
        elif D['Stats'] and not D['v0.4.4'] and not D['4.4.4'] and not D['Picks'] and not miss: row, pick = 7, fav
        else: row, pick = 8, (pk or stats or fav)
        if row == 4 and stats is None: miss.append('Stats missing, used ' + ('Picks' if pk else 'the favourite'))
    lab, go, rec = ROWS[row]
    out = dict(st='ok', row=row, s=pick, rec=rec, fav=None if pm == 50 else ('a' if pm > 50 else 'b'))
    if miss: out['miss'] = miss
    return out

def run(D, P, ST, FLG, NOW, NT, pair, AUTO_OK=True, OVR=None):
    import v044_flag as VF, v044_auto as VA
    F = D['fighters']
    S = ST.setdefault('scenario', {})
    live_keys = set(); n_ok = n_wait = 0
    for e in D['events']:
        ts = e.get('ts')
        started = bool(ts) and NT >= ts
        for b in e['bouts']:
            k = e['iso'] + '|' + pair(b)
            live_keys.add(k)
            if started:   # frozen: show the stored pre-fight scenario if there is one
                if k in S and b.get('tk'):
                    b['tk']['sc'] = S[k].get('sc'); 
                    if S[k].get('c4'): b['tk']['c4'] = S[k]['c4']
                continue
            fa, fb = F.get(b.get('sa')) or {}, F.get(b.get('sb')) or {}
            od = b.get('odds') or [None] * 10
            pm = od[9] if len(od) > 9 and od[9] is not None else b.get('mkt')
            v = P.get(k)
            tk = b.get('tk')
            if not isinstance(tk, dict): tk = b['tk'] = {}
            v4 = None; v4c = None
            if v and v.get('v44'): v4, v4c = v['v44']['side'], v['v44']['conf']
            elif b.get('_v44'): v4, v4c = b['_v44']['side'], b['_v44']['conf']
            elif tk.get('v'):
                v4 = 'a' if tk['v'][0] >= 50 else 'b'; v4c = tk['v'][0] if v4 == 'a' else 100 - tk['v'][0]
            pk = v['side'] if v and v.get('side') else None
            stp = b.get('p50') if b.get('p50') is not None else b.get('p50_debut')
            c4 = None; c4info = None
            if v4:
                try:
                    T = tables_for(FLG, VF, VA, e, b, fa, fb, pm, OVR, AUTO_OK)
                    la = layoff_days(fa.get('mirror') or b['a'], e['iso'], fa); lb = layoff_days(fb.get('mirror') or b['b'], e['iso'], fb)
                    c = combo3(dict(side=v4, conf=v4c), T or {}, None if pm is None else pm / 100, la, lb)
                    c4 = c['side']; c4info = dict(s=c4, c=c['conf'], f=c['fired'], la=la, lb=lb)
                except Exception as ex:
                    print('4.4.4 failed', b['a'], b['b'], repr(ex))
            if c4info: tk['c4'] = c4info
            sc = scenario(pm, v4, c4, stp, pk, fa.get('ufc'), fb.get('ufc'), (b['a'], b['b']))
            sc['in'] = dict(v=v4, c=c4, s=stp, p=pk, m=pm, n=[fa.get('ufc'), fb.get('ufc')])
            tk['sc'] = sc
            if sc['st'] == 'ok': n_ok += 1
            else: n_wait += 1
            S[k] = dict(ev=e['title'], iso=e['iso'], a=b['a'], b=b['b'], sc=sc, c4=c4info, updated_at=NOW.isoformat(timespec='seconds'))
    for k in [k for k in S if k not in live_keys and k[:10] >= NOW.date().isoformat()]:
        pass   # bouts that left a card stay in the record (harmless history)
    print(f'scenario pick: {n_ok} fights scored, {n_wait} waiting for odds; stored pre-fight in picks.json[scenario]')
    return n_ok, n_wait
