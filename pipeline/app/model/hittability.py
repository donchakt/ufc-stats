"""Pre-fight clean-hittability differential (r34 F_HIT trial term, 2026-11-30).

hit = 100 * (prior knockdowns absorbed) / (prior significant head strikes absorbed)
  knockdowns absorbed = opponent KD; head absorbed = opponent significant HEAD landed.
Shrunk toward a year-walk-forward division mean: (n*raw + k*div_mean)/(n+k),
  n = prior head absorbed, k = 40; valid only if n >= 80.
Differential = hit_shrunk_A - hit_shrunk_B when both sides are valid, else 0.
Career totals use prior UFC fights only (date < this fight). Never uses the current fight.
Division means: for a fight in calendar year Y, mean raw rate among valid sides in that
division with date < Y-01-01 (fallback: overall past mean if the division-year has <20 sides).
The fitted add-on weight lives in flagb.json as e_hit (never hand-set).
"""
from __future__ import annotations
import os, re, unicodedata
from collections import defaultdict
from datetime import date, datetime

MIN_HEAD = 80
K_HIT = 40.0
MIN_DIV_MEAN = 20
ALIAS = {
    "UFC Fight Night: Lopes vs. Silva": "Noche UFC: Lopes vs. Silva",
    "UFC Fight Night: Grasso vs. Shevchenko 2": "Noche UFC: Grasso vs. Shevchenko 2",
}

def nk(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)

def parse_of(s):
    if s is None:
        return (None, None)
    s = str(s).strip()
    if s in ("", "---", "--", "nan", "None"):
        return (None, None)
    m = re.match(r"(\d+)\s+of\s+(\d+)", s)
    if m:
        return int(m.group(1)), int(m.group(2))
    return (None, None)

def parse_date(s):
    if s is None:
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s).strip()
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    try:
        return date.fromisoformat(s[:10])
    except Exception:
        return None

def div_of(w):
    w = str(w or "").lower()
    for d in (
        "strawweight", "flyweight", "bantamweight", "featherweight", "lightweight",
        "welterweight", "middleweight", "light heavyweight", "heavyweight",
    ):
        if d in w:
            return ("w_" if ("women" in w or "women's" in w) else "") + d
    return "other"

def data_dir():
    env = os.environ.get("UFCSTATS_DIR")
    if env and os.path.isdir(env):
        return env.rstrip("/") + "/"
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [
        "/workspace/ufc-analyst/tracker/db/ufcstats/",
        os.path.abspath(os.path.join(here, "..", "..", "sources", "featherweight", "ufcstats-mirror")) + "/",
        "/workspace/ufc-stats-site/pipeline/sources/featherweight/ufcstats-mirror/",
    ]
    for c in cands:
        if os.path.isfile(c + "ufc_fight_stats.csv"):
            return c
    raise FileNotFoundError("UFCStats CSVs not found (set UFCSTATS_DIR)")

_BUILT = False
_OUT = None          # nk -> list of (date, o_kd, o_h_l) fight outcomes, date-sorted
_MU = None           # (year, div|None) -> mean raw hit among valid past sides
_SOURCE = None
_DIV = None          # (date, nk) -> division of that fight (for means only)


def _load():
    global _BUILT, _OUT, _MU, _SOURCE, _DIV
    if _BUILT:
        return
    import csv
    D = data_dir()
    _SOURCE = D
    evd = {}
    with open(D + "ufc_event_details.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            evd[r["EVENT"].strip()] = parse_date(r.get("DATE"))
    # Key by date+bout+fighter (not event name) so the two official names for
    # Noche UFC 2023/2025 are not double-counted when both appear in the CSVs.
    raw = defaultdict(lambda: dict(kd=0, h_l=0))
    seen_src = {}
    with open(D + "ufc_fight_stats.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ev_raw = r["EVENT"].strip()
            ev = ALIAS.get(ev_raw, ev_raw)
            d = evd.get(ev) or evd.get(ev_raw)
            if d is None:
                continue
            who = (r.get("FIGHTER") or "").strip()
            if not who:
                continue
            bout = (r.get("BOUT") or "").strip()
            key = (d, bout, nk(who))
            src = ev
            if key in seen_src and seen_src[key] != src:
                continue  # duplicate event title for the same bout
            seen_src[key] = src
            rec = raw[(d, ev, bout, who)]
            rec["kd"] += int(float(r["KD"] or 0) or 0)
            landed, _ = parse_of(r.get("HEAD"))
            rec["h_l"] += 0 if landed is None else landed
    by_bout = defaultdict(list)
    for (d, ev, bout, who), rec in raw.items():
        by_bout[(d, ev, bout)].append((who, rec))
    sides = []
    for (d, ev, bout), people in by_bout.items():
        seen = {}
        for who, rec in people:
            seen[nk(who)] = rec
        if len(seen) != 2:
            continue
        items = list(seen.items())
        (nk1, r1), (nk2, r2) = items[0], items[1]
        sides.append((nk1, d, r2["kd"], r2["h_l"]))
        sides.append((nk2, d, r1["kd"], r1["h_l"]))
    _DIV = {}
    with open(D + "ufc_fight_results.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ev_raw = r["EVENT"].strip()
            ev = ALIAS.get(ev_raw, ev_raw)
            d = evd.get(ev) or evd.get(ev_raw)
            if d is None:
                continue
            parts = re.split(r"\s+vs\.?\s+", (r.get("BOUT") or "").strip(), flags=re.I)
            if len(parts) != 2:
                continue
            div = div_of(r.get("WEIGHTCLASS"))
            for nm in parts:
                _DIV[(d, nk(nm.strip()))] = div
    sides.sort(key=lambda x: (x[0], x[1]))
    _OUT = defaultdict(list)
    acc = {}
    valid_raw = []
    for nkey, d, o_kd, o_h_l in sides:
        p_kd, p_h = acc.get(nkey, (0, 0))
        div = _DIV.get((d, nkey), "other")
        if p_h >= MIN_HEAD and p_h > 0:
            valid_raw.append((d, div, 100.0 * p_kd / p_h))
        _OUT[nkey].append((d, o_kd, o_h_l))
        acc[nkey] = (p_kd + o_kd, p_h + o_h_l)
    _MU = {}
    for Y in range(2006, 2029):
        cutoff = date(Y, 1, 1)
        past = [t for t in valid_raw if t[0] < cutoff]
        _MU[(Y, None)] = (sum(t[2] for t in past) / len(past)) if past else float("nan")
        bydiv = defaultdict(list)
        for t in past:
            bydiv[t[1]].append(t[2])
        for div, xs in bydiv.items():
            _MU[(Y, div)] = (sum(xs) / len(xs)) if len(xs) >= MIN_DIV_MEAN else float("nan")
    _BUILT = True


def mu_of(year, div):
    _load()
    v = _MU.get((int(year), div))
    if v is None or not (v == v):
        v = _MU.get((int(year), None))
    if v is None or not (v == v):
        return 0.0
    return float(v)


def resolve_name(name):
    _load()
    nkey = nk(name)
    if nkey in _OUT:
        return nkey
    toks = re.sub(
        r"[^a-z ]", " ",
        unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower(),
    ).split()
    toks = [t for t in toks if t not in ("jr", "sr", "ii", "iii")]
    if not toks:
        return nkey
    last, first = toks[-1], toks[0][:3]
    hits = [k for k in _OUT if k.endswith(re.sub(r"[^a-z]", "", last)) and k.startswith(first)]
    if len(hits) == 1:
        return hits[0]
    return nkey


def career_as_of(name, d):
    """Prior knockdowns absorbed, head strikes absorbed, and UFC fight count (date < d)."""
    _load()
    d = parse_date(d)
    nkey = resolve_name(name)
    kd = h = n = 0
    for fd, o_kd, o_h in (_OUT.get(nkey) or ()):
        if fd < d:
            kd += o_kd
            h += o_h
            n += 1
    return kd, h, n


def hit_shrunk(name, d, wc):
    """Shrunk HIT rate as of date d in upcoming division wc, or None if invalid."""
    d = parse_date(d)
    if d is None:
        return None
    kd, h, _n = career_as_of(name, d)
    if h < MIN_HEAD or h <= 0:
        return None
    raw = 100.0 * kd / h
    m = mu_of(d.year, div_of(wc))
    return (h * raw + K_HIT * m) / (h + K_HIT)


def diff(name_a, name_b, d, wc):
    """F_HIT = hit_shrunk_A - hit_shrunk_B if both valid else 0.0."""
    ha = hit_shrunk(name_a, d, wc)
    hb = hit_shrunk(name_b, d, wc)
    if ha is None or hb is None:
        return 0.0
    return float(ha - hb)


def describe(name_a, name_b, d, wc):
    _load()

    def one(nm):
        kd, h, n = career_as_of(nm, d)
        hs = hit_shrunk(nm, d, wc)
        return dict(
            name=nm, key=resolve_name(nm), prior_kd=kd, prior_head=h, prior_fights=n,
            valid=bool(h >= MIN_HEAD),
            hit=None if hs is None else round(float(hs), 4),
            mu=round(mu_of(parse_date(d).year, div_of(wc)), 4),
        )

    a, b = one(name_a), one(name_b)
    return dict(
        source=_SOURCE, a=a, b=b, div=div_of(wc),
        diff=0.0 if (a["hit"] is None or b["hit"] is None) else round(a["hit"] - b["hit"], 4),
    )
