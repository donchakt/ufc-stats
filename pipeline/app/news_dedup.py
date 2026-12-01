"""Automatic news dedup for the News tab. Used by fetch_news.py every run, and as a
front-end-mirrored last pass in build_app_data.py, so weekly refreshes do not need a hand pass.

An item is [date, title, category, confidence, fighters, url, source] (fighters may be names or ids).
Clusters exact URL matches, near-identical titles, and same-fighter + same-event stories with
similar headlines. Keeps the most informative item (official UFC.com first, then longest title),
uses the earliest date, and merges source names. Never invented content."""
import re, unicodedata
from difflib import SequenceMatcher
from urllib.parse import urlparse

def fold(s):
    return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()

def canon_url(u):
    if not u: return ''
    p = urlparse(u.strip())
    host = (p.netloc or '').lower()
    if host.startswith('www.'): host = host[4:]
    path = re.sub(r'/+', '/', (p.path or '')).rstrip('/')
    return host + path

def norm_title(t):
    t = fold(t)
    t = re.sub(r'https?://\S+', ' ', t)
    t = re.sub(r'[^a-z0-9 +]+', ' ', t)
    t = re.sub(r'\b(latest|here s|heres|report|reported|reportedly|video|photos?)\b', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()

# event mentions we can match across outlets (card names, numbered events)
_EV = re.compile(
    r'\b(?:ufc\s*(?:fight\s*night\s*)?\d+|ufc\s+\d+|ufc\s+(?:saudi(?:\s*arabia)?|riyadh|vegas(?:\s*\d+)?|sydney|paris|london|abu\s*dhabi)|'
    r'dwcs\s*\d+|contender series)\b', re.I)

_STORY = [
    ('injury', re.compile(r'\b(injur\w*|withdraw\w*|pulls? out|forced out|medical|scratched|ruled out|on ice)\b', re.I)),
    ('replacement', re.compile(r'\b(replac\w*|steps? in|short notice|new opponent|swoops in)\b', re.I)),
    ('cancelled', re.compile(r'\b(cancel\w*|scrapped|called off|falls? through|disappears from .{0,20}lineup)\b', re.I)),
    ('retire', re.compile(r'\b(retir\w*|last fight|one more fight|could be his last)\b', re.I)),
    ('preview', re.compile(r'\b(preview|start time|how to watch|full card|fight card,|paramount)\b', re.I)),
    ('weigh', re.compile(r'\b(weigh-?ins?|misses weight|missed weight|weight miss)\b', re.I)),
]

def event_keys(title):
    return set(re.sub(r'\s+', ' ', m.group(0).lower()) for m in _EV.finditer(title or ''))

def story_keys(title):
    return {name for name, rx in _STORY if rx.search(title or '')}

def fighters_of(item):
    raw = item[4] if len(item) > 4 else []
    out = []
    for x in raw or []:
        n = fold(x) if isinstance(x, str) else str(x)
        if n: out.append(n)
    return set(out)

def _tokens(s):
    return set(s.split()) if s else set()

def title_sim(a, b):
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb: return 0.0
    if na == nb: return 1.0
    sm = SequenceMatcher(None, na, nb).ratio()
    ta, tb = _tokens(na), _tokens(nb)
    jac = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return max(sm, jac)

def _strip_fighters(title, fighters):
    t = norm_title(title)
    parts = set()
    for f in fighters:
        for part in re.findall(r'[a-z]{4,}', fold(str(f))):
            parts.add(part)
    if parts:
        t = re.sub(r'\b(?:' + '|'.join(map(re.escape, parts)) + r')\b', ' ', t)
    return re.sub(r'\s+', ' ', t).strip()

def content_sim(a, b):
    """Title similarity after removing shared fighter names, so two different
    stories about the same person do not collapse together."""
    names = fighters_of(a) | fighters_of(b)
    ca, cb = _strip_fighters(a[1], names), _strip_fighters(b[1], names)
    if not ca or not cb: return 0.0
    if ca == cb: return 1.0
    sm = SequenceMatcher(None, ca, cb).ratio()
    ta, tb = _tokens(ca), _tokens(cb)
    jac = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return max(sm, jac)

# injury scratch reports and "fight comes off the card" write-ups are the same story
_COMPAT = {
    frozenset(('injury', 'cancelled')),
    frozenset(('cancelled', 'replacement')),
}

def same_story(a, b):
    """True when two items are the same story (or a near-duplicate rewrite)."""
    if canon_url(a[5]) and canon_url(a[5]) == canon_url(b[5]):
        return True
    ta, tb = a[1], b[1]
    sim = title_sim(ta, tb)
    csim = content_sim(a, b)
    if sim >= 0.68 and csim >= 0.45:
        return True
    if csim >= 0.62:
        return True
    fa, fb = fighters_of(a), fighters_of(b)
    overlap = fa & fb
    ev = event_keys(ta) & event_keys(tb)
    sa, sb = story_keys(ta), story_keys(tb)
    sk = sa & sb
    kind = bool(sk) or (frozenset(sa | sb) in _COMPAT)
    # same fighters + same card + same kind of headline, and the remaining wording still lines up
    # looser when both headlines share a story key, tighter for cousins (injury vs replacement)
    need = 0.28 if sk else 0.42
    if overlap and ev and kind and csim >= need:
        return True
    # same two (or more) named fighters and a clearly similar headline, even without a parsed event
    if len(overlap) >= 2 and csim >= 0.33 and sim >= 0.52:
        return True
    if len(overlap) >= 1 and fa and fb and (fa <= fb or fb <= fa) and csim >= 0.55 and sim >= 0.55:
        return True
    return False

def inform_score(item):
    src = (item[6] if len(item) > 6 else '') or ''
    title = item[1] or ''
    conf = item[3] if len(item) > 3 else ''
    n = 0
    if src == 'UFC.com': n += 40
    if conf == 'Confirmed': n += 8
    n += min(len(title), 180) / 4
    n += 3 * len(fighters_of(item))
    return n

def cluster(items):
    """Greedy clusters: each item joins the first matching cluster."""
    groups = []
    for it in items:
        placed = False
        for g in groups:
            if any(same_story(it, x) for x in g):
                g.append(it)
                placed = True
                break
        if not placed:
            groups.append([it])
    return groups

def _merge_sources(group):
    seen, out = set(), []
    for it in group:
        src = it[6] if len(it) > 6 else ''
        for part in re.split(r'\s*(?:,|&|\+|and|·|/)\s*', src):
            p = part.strip()
            if p and p.lower() not in seen:
                seen.add(p.lower()); out.append(p)
    return ', '.join(out) if out else (group[0][6] if len(group[0]) > 6 else '')

def dedup(items):
    """Return unique items, earliest date, merged sources, most informative title kept.
    Order follows the kept item's original relative order (then date desc)."""
    if not items:
        return []
    groups = cluster(items)
    kept = []
    for g in groups:
        best = max(g, key=inform_score)
        dates = sorted(x[0] for x in g if x[0])
        row = list(best)
        if dates:
            row[0] = dates[0]
        if len(row) > 6:
            row[6] = _merge_sources(g)
        kept.append((items.index(best) if best in items else 0, row, len(g)))
    kept.sort(key=lambda x: (x[1][0], -x[0]), reverse=True)
    return [row for _, row, _ in kept]

def stats(before, after):
    return dict(before=len(before), after=len(after), removed=max(0, len(before) - len(after)))

if __name__ == '__main__':
    import json, os
    here = os.path.dirname(os.path.abspath(__file__))
    news = json.load(open(here + '/news.json'))
    after = dedup(news)
    print(stats(news, after))
    print('--- kept ---')
    for n in after:
        print(n[0], '|', n[6], '|', n[1][:100])
