"""Parse official UFC.com rankings (the first All Rankings block, not Meta Rankings).

Used by fetch_sources.py (accept/reject a freshly downloaded page) and build_app_data.py
(champion + top-15 lists, slug aliases, title-fight sanity, staleness metadata).
"""
import re,os,json,html,unicodedata,datetime as dt

STALE_DAYS=8   # flag (and retry) if the cached rankings page is older than this

# UFC.com slug / spelling variants that do not tokenize as the same name (Petr/Peter, hyphenation).
# Resolved only when the target (or the source) is a known fighter in the app.
SLUG_ALIAS={
    'peter-yan':'petr-yan','petr-yan':'peter-yan',
    'su-mudaerji':'sumudaerji','sumudaerji':'su-mudaerji',
    'su-mu-daerji':'sumudaerji',
}

def clean(s):
    return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',s or ''))).strip()

def official_block(html_text):
    """Keep the official 'All Rankings' section; drop 'All Meta Rankings' if present."""
    cuts=[m.start() for m in re.finditer(r'<div class="view-content"',html_text)]
    return html_text[:cuts[1]] if len(cuts)>1 else html_text

def _slug(href):
    m=re.search(r'(?:https://www\.ufc\.com)?/athlete/([a-z0-9-]+)',href or '')
    return m.group(1) if m else None

def parse_rankings(html_text):
    """Return a list of dicts: div, champ (slug or None), champ_name, list, names, nums, is_p4p."""
    rk=official_block(html_text)
    out=[]
    for g in re.split(r'<div class="view-grouping">',rk)[1:]:
        hm=re.search(r'view-grouping-header">(.*?)</div>',g,re.S)
        if not hm: continue
        h=clean(hm.group(1)).replace(' Top Rank','')
        cap=re.search(r'rankings--athlete--champion\b(.*?)(?:</caption>|<tbody>)',g,re.S)
        cap_html=cap.group(1) if cap else g[:4000]
        ch=re.search(r'<h5>\s*<a href="([^"]+)"[^>]*>(.*?)</a>',cap_html,re.S)
        if not ch:
            ch=re.search(r'<h5>\s*<a href="([^"]+)"',cap_html)
        champ=_slug(ch.group(1)) if ch else None
        champ_name=clean(ch.group(2)) if ch and ch.lastindex and ch.lastindex>=2 else ''
        # table-body rows only (the champion sits in the caption, not the list)
        body=g[g.find('<tbody>'):] if '<tbody>' in g else g
        lst,names,rows=[],[],[]
        for row in re.finditer(r'<tr\b.*?</tr>',body,re.S):
            block=row.group(0)
            num=re.search(r'views-field-weight-class-rank">\s*([^<]*?)\s*<',block)
            link=re.search(r'views-field-title[^>]*>\s*<a href="([^"]+)"[^>]*>(.*?)</a>',block,re.S)
            if not link:
                link=re.search(r'<a href="([^"]*athlete/[^"]+)"[^>]*>(.*?)</a>',block,re.S)
            if not link: continue
            s=_slug(link.group(1))
            if not s: continue
            lst.append(s); names.append(clean(link.group(2)))
            rows.append((num.group(1).strip() if num else ''))
        nums=[(rows[i] if i<len(rows) and rows[i].isdigit() else str(i+1)) for i in range(len(lst))]
        out.append(dict(div=h,champ=champ,champ_name=champ_name,list=lst,names=names,nums=nums,
                        is_p4p='Pound-for-Pound' in h))
    return out

def quality_ok(parsed,min_divs=10,min_list=14,require_champs=True):
    """True if a freshly downloaded page looks like a complete official rankings table."""
    reasons=[]
    if len(parsed)<min_divs:
        reasons.append(f'only {len(parsed)} ranking divisions (expected at least {min_divs})')
    nlist=sum(len(p['list']) for p in parsed)
    if nlist<min_divs*min_list:
        reasons.append(f'only {nlist} ranked-list fighters (expected about {min_divs*15})')
    missing=[]
    short=[]
    for p in parsed:
        if require_champs and not p['is_p4p'] and not p['champ']:
            missing.append(p['div'])
        if len(p['list'])<min_list:
            short.append(f"{p['div']} ({len(p['list'])})")
    if missing: reasons.append('no champion parsed for: '+', '.join(missing))
    if short: reasons.append('short lists: '+', '.join(short))
    return (not reasons, reasons)

def hyphen_key(s):
    return re.sub(r'[^a-z0-9]','',(s or '').lower())

def same_person_name(a,b):
    t=lambda s:[x for x in re.sub(r'[^a-z ]','',unicodedata.normalize('NFKD',s or '').encode('ascii','ignore').decode().lower().replace('-',' ')).split() if x not in ('jr','sr','ii','iii','iv')]
    A,B=t(a),t(b)
    if not A or not B: return False
    if set(A)<=set(B) or set(B)<=set(A): return True
    if ''.join(A)==''.join(B) or ''.join(A)==''.join(reversed(B)) or ''.join(sorted(A))==''.join(sorted(B)): return True
    return False

def resolve_slug(s,F,display_name=''):
    """Map a UFC.com rankings slug (or display name) to the fighter key used in the app."""
    if not s: return s,False
    if s in F: return s,False
    for cand in (SLUG_ALIAS.get(s),):
        if cand and cand in F: return cand,True
    hk=hyphen_key(s)
    hits=[k for k in F if hyphen_key(k)==hk or hyphen_key((F[k].get('slug') or ''))==hk]
    if len(hits)==1: return hits[0],True
    if display_name:
        nhits=[k for k in F if same_person_name(display_name,F[k].get('name') or '') or same_person_name(display_name,F[k].get('mirror') or '')]
        if len(nhits)==1: return nhits[0],True
        # Petr / Peter and similar one-letter given-name differences, same surname
        toks=lambda n:[x for x in re.sub(r'[^a-z ]','',unicodedata.normalize('NFKD',n or '').encode('ascii','ignore').decode().lower().replace('-',' ')).split() if x not in ('jr','sr','ii','iii','iv')]
        dt_=toks(display_name)
        if len(dt_)>=2:
            close=[]
            for k in F:
                ft=toks(F[k].get('name') or '') or toks(F[k].get('mirror') or '')
                if len(ft)>=2 and ft[-1]==dt_[-1] and ft[0][:3]==dt_[0][:3] and abs(len(ft[0])-len(dt_[0]))<=2:
                    close.append(k)
            if len(close)==1: return close[0],True
    return s,False

def resolve_lists(parsed,F):
    """Rewrite champ/list slugs to keys in F. Returns (parsed, unresolved, aliased)."""
    unresolved=[]; aliased=[]
    for p in parsed:
        if p['champ']:
            ns,used=resolve_slug(p['champ'],F,p.get('champ_name') or '')
            if used: aliased.append((p['div']+' champion',p['champ'],ns))
            if ns not in F: unresolved.append((p['div']+' champion',p['champ'],p.get('champ_name') or ''))
            p['champ']=ns
        new,nums,names=[],[],[]
        for i,s in enumerate(p['list']):
            nm=p['names'][i] if i<len(p.get('names') or []) else ''
            ns,used=resolve_slug(s,F,nm)
            if used: aliased.append((p['div']+' #'+(p['nums'][i] if i<len(p['nums']) else '?'),s,ns))
            if ns not in F: unresolved.append((p['div']+' #'+(p['nums'][i] if i<len(p['nums']) else '?'),s,nm))
            new.append(ns)
            nums.append(p['nums'][i] if i<len(p['nums']) else str(i+1))
            names.append(nm)
        p['list'],p['nums'],p['names']=new,nums,names
    return parsed,unresolved,aliased

def rank_map(parsed):
    """slug -> list of (division, 'C' or '#n') in official order."""
    R={}
    for p in parsed:
        if p['champ'] and not p['is_p4p']:
            R.setdefault(p['champ'],[]).append((p['div'],'C'))
        for i,s in enumerate(p['list']):
            R.setdefault(s,[]).append((p['div'],'#'+p['nums'][i]))
    return R


def best_rank(entries, div=None):
    """Pick the official rank to display: the fighter's own weight class if ranked there,
    otherwise the best weight-class rank (champion first, then #1..#15). Pound-for-Pound is
    used only when the fighter has no divisional ranking."""
    if not entries: return None
    weight=[r for r in entries if 'Pound' not in r[0]]
    pool=weight or list(entries)
    if div:
        d=(div or '').replace(' Division','')
        m=[r for r in pool if r[0]==d]
        if m: pool=m
    def key(r):
        if r[1]=='C': return (0,0)
        try: return (1,int(str(r[1]).lstrip('#')))
        except Exception: return (2,99)
    return min(pool, key=key)

def rank_label(entries, div=None):
    r=best_rank(entries, div)
    if not r: return None
    return ('Champion' if r[1]=='C' else r[1])+' · '+r[0]

def title_winners(results,events=None):
    """Most recent completed non-interim title winner per division, from UFC.com event pages.

    results: app-data style [{iso,bouts:[{a,b,sa,sb,out,meth},...]}] or equivalent.
    Also accepts a list of raw event dicts with bouts that include wc, names, slugs, out.
    """
    DIVS=("Women's Strawweight","Women's Flyweight","Women's Bantamweight","Women's Featherweight",
          'Light Heavyweight','Flyweight','Bantamweight','Featherweight','Lightweight','Welterweight','Middleweight','Heavyweight')
    def div_of(w):
        w=(w or '').replace('UFC ','').replace(' Bout','').replace('Tournament','').strip()
        if re.search(r'\binterim\b',w,re.I): return None   # interim belts do not replace the champion
        if not re.search(r'\btitle\b',w,re.I): return None
        for d in DIVS:
            if d.lower() in w.lower(): return d
        return None
    latest={}  # div -> (iso, slug, name)
    def consider(iso,wc,names,slugs,out):
        d=div_of(wc)
        if not d or not out or len(names)<2: return
        winner=None; wname=''
        for i,o in enumerate(out[:2]):
            if str(o).strip().lower() in ('win','w'):
                winner=(slugs[i] if i<len(slugs) else None); wname=names[i] if i<len(names) else ''; break
        if not winner and not wname: return
        prev=latest.get(d)
        if not prev or (iso or '')>=prev[0]:
            latest[d]=(iso or '',winner,wname)
    src=results or []
    for e in src:
        iso=e.get('iso') or e.get('date') or ''
        for b in e.get('bouts') or []:
            wc=b.get('wc') or b.get('weight') or ''
            names=[b.get('a') or (b.get('names') or [None,None])[0], b.get('b') or (b.get('names') or [None,None])[1]]
            slugs=[b.get('sa') or (b.get('slugs') or [None,None])[0], b.get('sb') or (b.get('slugs') or [None,None])[1]]
            out=b.get('out') or []
            consider(iso,wc,names,slugs,out)
    if events:
        for e in events:
            iso=e.get('iso') or ''
            for b in e.get('bouts') or []:
                consider(iso,b.get('wc') or '', b.get('names') or [b.get('a'),b.get('b')],
                         b.get('slugs') or [b.get('sa'),b.get('sb')], b.get('out') or [])
    return latest

def check_titles(parsed,winners,F=None):
    """Compare parsed champions to the latest completed title-fight winners. Returns warnings, and fills a missing champ from a title result when it can."""
    warns=[]
    F=F or {}
    by={p['div']:p for p in parsed}
    for div,(_iso,slug,name) in winners.items():
        p=by.get(div)
        if not p or p['is_p4p']: continue
        got=p.get('champ')
        want=slug
        if want and want not in F and name:
            ns,_=resolve_slug(want,F,name)
            want=ns
        if not got and want and (want in F or want):
            p['champ']=want
            p['champ_from_title']=True
            warns.append(f"{div}: no champion on the UFC.com rankings parse; used {name or want}, winner of the latest title fight")
            continue
        if got and want and got!=want:
            # same person under two slugs?
            if want in F and got in F and (same_person_name(F[got].get('name') or '',F[want].get('name') or '') or want==got):
                continue
            if want==got: continue
            warns.append(f"{div}: rankings list {got} as champion, but the latest title-fight winner is {name or want}")
    return warns

def cache_age_days(path,now=None):
    if not path or not os.path.exists(path): return None
    now=now or dt.datetime.now()
    return (now-dt.datetime.fromtimestamp(os.path.getmtime(path))).total_seconds()/86400

def load_meta(path):
    try: return json.load(open(path))
    except Exception: return {}

def save_meta(path,meta):
    os.makedirs(os.path.dirname(path),exist_ok=True)
    json.dump(meta,open(path,'w'),indent=1)

def stale_flag(age_days,fetched_ok=True):
    """True when the cached page itself is older than STALE_DAYS (a failed same-day refresh is 'used_cache', not stale)."""
    if age_days is None: return True
    return age_days>STALE_DAYS
