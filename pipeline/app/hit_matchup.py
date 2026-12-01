"""Display-only hittability matchup for each fight's detail view.

Uses the SAME pre-fight hit_shrunk values as the live flagb5h picks model
(pipeline/app/model/hittability.py): knockdowns absorbed per 100 significant
head strikes absorbed, shrunk toward the division mean. This module never
changes picks, the stats estimate, or any model weight.

Labels (Solid chin / Average / Hittable) are tertiles of the active UFC
roster, recomputed each pipeline run — not hand-typed constants. Thresholds
are taken from the bout's division; if that division has fewer than MIN_POOL
fighters with enough data, we fall back to the same-sex active roster.
A side is 'Not enough data' when hit_shrunk is None (the model's own rule:
fewer than MIN_HEAD significant head strikes absorbed).
"""
from __future__ import annotations
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if HERE + '/model' not in sys.path:
    sys.path.insert(0, HERE + '/model')
import hittability as HIT

MIN_POOL = 15
MIN_HEAD = HIT.MIN_HEAD


def _norm_div(w):
    """Map a bout weight class or fighter division to a short roster key."""
    w = str(w or '')
    w = (w.replace('UFC ', '').replace('Interim ', '').replace(' Title', '')
           .replace(' Bout', '').replace('Tournament', '').replace(' Division', '').strip())
    for d in (
        "Women's Strawweight", "Women's Flyweight", "Women's Bantamweight",
        "Women's Featherweight", 'Light Heavyweight', 'Flyweight', 'Bantamweight',
        'Featherweight', 'Lightweight', 'Welterweight', 'Middleweight', 'Heavyweight',
    ):
        if d.lower() in w.lower():
            return d
    return None


def _is_women(div):
    d = (div or '')
    return "Women's" in d or d.startswith('W ')


def _pctile(xs, p):
    """Linear-interpolated percentile (p is 0-100) of a non-empty list."""
    xs = sorted(float(x) for x in xs)
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    k = (p / 100.0) * (len(xs) - 1)
    i = int(k)
    f = k - i
    if i + 1 >= len(xs):
        return xs[-1]
    return xs[i] * (1 - f) + xs[i + 1] * f


def _stats(xs):
    xs = [float(x) for x in xs]
    if not xs:
        return None
    return dict(
        p_solid=round(_pctile(xs, 100.0 / 3), 4),
        p_hittable=round(_pctile(xs, 200.0 / 3), 4),
        p95=round(_pctile(xs, 95), 4),
        n=len(xs),
    )


def _label(hit, st):
    """Assign a label from unrounded hit vs stored (rounded) tertile cuts."""
    if hit is None or not st:
        return None
    if hit <= st['p_solid']:
        return 'Solid chin'
    if hit >= st['p_hittable']:
        return 'Hittable'
    return 'Average'


def _one(name, d, wc):
    """One fighter's pre-fight hittability, same function the picks model uses."""
    kd, h, n = HIT.career_as_of(name, d)
    hs = HIT.hit_shrunk(name, d, wc)
    valid = hs is not None
    return dict(
        hit=None if hs is None else round(float(hs), 4),
        hit_raw=None if hs is None else float(hs),
        kd=int(kd),
        head=int(h),
        fights=int(n),
        valid=bool(valid),
    )


def _pool_phrase(div):
    """'active middleweights' / 'active women\'s flyweights'."""
    if not div:
        return 'the active roster'
    return 'active ' + div.lower() + 's'


def _pool_for(div, by_div, men, women, all_st):
    st = by_div.get(div) if div else None
    if st and st['n'] >= MIN_POOL:
        return st, div, _pool_phrase(div)
    if div and _is_women(div) and women and women['n'] >= MIN_POOL:
        return women, 'women', "the active women's roster"
    if men and men['n'] >= MIN_POOL:
        return men, 'men', "the active men's roster"
    return all_st, 'roster', 'the active roster'


def annotate(events, fighters, roster, asof):
    """Add b['hit'] on every bout and return the roster-threshold metadata.

    `roster` is cache/roster.json (UFCStats name -> {slug}). `asof` is the
    date used for the roster distribution (typically today). Bout values use
    the event date, matching flagb5h.
    """
    by_div_xs = {}
    men_xs, women_xs, all_xs = [], [], []
    n_roster = 0
    for name, v in (roster or {}).items():
        n_roster += 1
        slug = (v or {}).get('slug') if isinstance(v, dict) else v
        f = fighters.get(slug) if slug else None
        mn = (f or {}).get('mirror') or name
        div = _norm_div((f or {}).get('div') or '')
        hs = HIT.hit_shrunk(mn, asof, (f or {}).get('div') or div or '')
        if hs is None:
            continue
        hs = float(hs)
        all_xs.append(hs)
        if div:
            by_div_xs.setdefault(div, []).append(hs)
            (women_xs if _is_women(div) else men_xs).append(hs)

    by_div = {d: _stats(xs) for d, xs in by_div_xs.items()}
    men, women, all_st = _stats(men_xs), _stats(women_xs), _stats(all_xs)

    n_bouts = n_valid = 0
    for e in events:
        d = e.get('iso') or asof
        for b in e.get('bouts') or []:
            fa = fighters.get(b.get('sa'))
            fb = fighters.get(b.get('sb'))
            na = (fa or {}).get('mirror') or b.get('a') or ''
            nb = (fb or {}).get('mirror') or b.get('b') or ''
            wc = b.get('wc') or ''
            a, c = _one(na, d, wc), _one(nb, d, wc)
            div = _norm_div(wc) or _norm_div((fa or {}).get('div') or (fb or {}).get('div') or '')
            st, pool_key, pool_of = _pool_for(div, by_div, men, women, all_st)
            a['label'] = _label(a.pop('hit_raw'), st) if a['valid'] else None
            c['label'] = _label(c.pop('hit_raw'), st) if c['valid'] else None
            b['hit'] = dict(
                a=a, b=c,
                pool=pool_key,
                pool_of=pool_of,
                p_solid=None if not st else st['p_solid'],
                p_hittable=None if not st else st['p_hittable'],
                p95=None if not st else st['p95'],
                n=None if not st else st['n'],
            )
            n_bouts += 1
            n_valid += int(a['valid']) + int(c['valid'])

    meta = dict(
        min_head=MIN_HEAD,
        min_pool=MIN_POOL,
        asof=str(asof),
        n_roster=n_roster,
        n_valid=len(all_xs),
        method='tertiles of shrunk hittability among active-roster fighters with enough data, by division (same-sex fallback if a division has fewer than %d)' % MIN_POOL,
        all=all_st,
        men=men,
        women=women,
        by_div=by_div,
    )
    print(
        'HIT MATCHUP', meta['n_valid'], 'of', meta['n_roster'],
        'active-roster valid; min_head=', MIN_HEAD,
        'men p33/p67=', None if not men else (men['p_solid'], men['p_hittable']),
        'bouts=', n_bouts, 'sides-with-data=', n_valid,
    )
    return meta
