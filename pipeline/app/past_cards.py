"""Last completed card archive (Dec 17, 2026, tdizzy pt570u). Display only; never read by any model.

Keeps the pre-fight view of each card (picks, v0.4.4 tags, odds, toolkit) so the main page can show the most recently
completed card with its recorded picks next to the results, after the card drops out of the upcoming list.

* Every run of make_html.py calls update(): for each upcoming card in data.json whose first fight has not started yet,
  the card (compact bout rows) is saved to past_cards.json together with the slug of every fighter it references.
  The last save before the start is the pre-fight record (picks are locked 24h out, so they are final by then).
  Once a card has started it is never overwritten.
* latest(): returns the most recent archived card that has started, with fighter indices remapped to the current
  fighter list (by slug), plus each bout's result (winner side, method, round, time, NC) from the results and the
  fighters' UFC fight lists. None if no archived card has started.
* Seed: UFC 335 (Dec 12, 2026) was saved from the last published pre-fight build in git (Dec 12, 2026 2:27 AM CST).
"""
import json, os, re, time, unicodedata, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
ARCH = HERE + '/past_cards.json'
KEEP_DAYS = 60   # archive only needs recent cards; older entries are pruned

def _load(p, d):
    try: return json.load(open(p))
    except Exception: return d

def _nrm(x):
    return ' '.join(re.sub(r'[^a-z ]', ' ', unicodedata.normalize('NFKD', str(x or '')).encode('ascii', 'ignore').decode().lower()).split())

def _same(a, b):
    a, b = _nrm(a), _nrm(b)
    if not a or not b: return False
    if a == b: return True
    ta, tb = a.split(), b.split()
    return len(ta) >= 2 and len(tb) >= 2 and ta[-1] == tb[-1] and ta[0] == tb[0]

def _start(card):
    ts = card[9] if len(card) > 9 else 0
    if ts: return ts
    try: return dt.datetime.fromisoformat(card[7] + 'T12:00:00').timestamp()
    except Exception: return 0

def update(obj, now=None):
    """Save pre-fight snapshots of upcoming cards that have not started. Returns number of cards saved."""
    now = now or time.time()
    A = _load(ARCH, {'cards': {}})
    F = obj['f']; n = 0
    for c in obj.get('cards', []):
        iso = c[7]
        if not iso or not c[6]: continue
        st = _start(c)
        if not st or now >= st: continue          # started: keep the last pre-fight snapshot untouched
        ids, names = {}, {}
        for b in c[6]:
            for x in (b[2], b[3]):
                if isinstance(x, int) and 0 <= x < len(F): ids[str(x)] = F[x][0]; names[str(x)] = F[x][1]
        A['cards'][iso] = dict(saved_at=dt.datetime.fromtimestamp(now).isoformat(timespec='seconds'), start=st, card=c, ids=ids, names=names)
        n += 1
    for iso in [k for k, v in A['cards'].items() if v.get('start', 0) < now - KEEP_DAYS * 86400]:
        A['cards'].pop(iso)
    old = _load(ARCH, None)
    if old != A:
        json.dump(A, open(ARCH, 'w'), ensure_ascii=False, separators=(',', ':'))
    return n

def short_m(m):   # same short method labels as the fighter fight lists (build_app_data.short_m)
    m=m.replace('Decision - Unanimous','U-DEC').replace('Decision - Split','S-DEC').replace('Decision - Majority','M-DEC')
    return m.replace('Submission','SUB').replace('Could Not Continue','CNC').strip()

def _result_for(res_ev, a, b):
    """(winner side 'a'/'b'/'nc'/'draw', method) from the UFC.com results of that card, or None."""
    if not res_ev: return None
    for r in res_ev.get('bouts', []):
        for x, y, flip in ((r['a'], r['b'], False), (r['b'], r['a'], True)):
            if _same(x, a) and _same(y, b):
                o = [str(s).lower() for s in (r['out'][::-1] if flip else r['out'])]
                m = r.get('meth') or ''
                if o[0] == 'win': return 'a', m
                if o[1] == 'win': return 'b', m
                if any(t in ('nc', 'no contest') for t in o): return 'nc', m
                if any(t == 'draw' for t in o): return 'draw', m
    return None

def _from_hist(hist_by_slug, sa, sb, a, b, iso):
    """Round/time (and result fallback) from the fighters' full UFC fight lists: [date, opp, res, meth, rd, tm, ev]."""
    try: d0 = dt.date.fromisoformat(iso)
    except Exception: return None
    for slug, me, opp, side in ((sa, a, b, 'a'), (sb, b, a, 'b')):
        for x in hist_by_slug.get(slug) or []:
            try: dd = dt.date.fromisoformat(x[0])
            except Exception: continue
            if abs((dd - d0).days) > 1 or not _same(x[1], opp): continue
            res = {'W': side, 'L': ('b' if side == 'a' else 'a')}.get(x[2], 'nc' if x[2] == 'NC' else 'draw' if x[2] == 'D' else None)
            return dict(res=res, meth=x[3], rd=x[4], tm=x[5])
    return None

def latest(obj, app, now=None):
    """Compact 'last completed card' for data.json, or None."""
    now = now or time.time()
    A = _load(ARCH, {'cards': {}})
    RES = {r['iso'] for r in (app.get('results') or [])}
    def over(iso, v):
        st = v.get('start', 0)
        return bool(st) and (now >= st + 6 * 3600 or (now >= st and iso in RES))
    done = sorted([iso for iso, v in A['cards'].items() if over(iso, v)], reverse=True)
    if not done: return None
    iso = done[0]; S = A['cards'][iso]
    F = obj['f']; cur = {r[0]: i for i, r in enumerate(F)}
    oldF = None
    card = json.loads(json.dumps(S['card']))
    ids = S.get('ids', {})
    res_ev = next((r for r in (app.get('results') or []) if r['iso'] == iso), None)
    hist = {s: (f.get('hist') or f.get('last6') or []) for s, f in (app.get('fighters') or {}).items()}
    out = []
    for b in card[6]:
        b = list(b)
        slugs = []
        for j in (2, 3):
            x = b[j]
            if isinstance(x, int):
                sl = ids.get(str(x))
                slugs.append(sl)
                b[j] = cur[sl] if sl in cur else (S.get('names', {}).get(str(x)) or '?')
            else:
                slugs.append(None)
        a = F[b[2]][1] if isinstance(b[2], int) else b[2]
        bb = F[b[3]][1] if isinstance(b[3], int) else b[3]
        r = _result_for(res_ev, a, bb)
        h = _from_hist(hist, slugs[0], slugs[1], a, bb, iso)
        if r: w, m = r
        elif h and h['res']: w, m = h['res'], h['meth']
        else: w, m = None, None
        # result row: [winner 'a'/'b'/'nc'/'draw' or None (pending), method, round, time]
        b.append([w, (h or {}).get('meth') or (short_m(m) if m else None), (h or {}).get('rd') or 0, (h or {}).get('tm') or ''])
        out.append(b)
    card[6] = out
    return dict(card=card, saved=S.get('saved_at'), done=sum(1 for b in out if b[-1][0]))
