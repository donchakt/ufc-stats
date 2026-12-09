"""Analyst overrides for the auto (stats-built) v0.4.4 tables - per FIELD, merged on top of the auto table (never replaces the file).
File: pipeline/app/v044_overrides.json (committed; the Action reads it every run; model/v044_auto.py validates each field and drops bad ones).
  {"version":1,"fighters":{"diegolopes":{"name":"Diego Lopes","reviewed":false,"reviewed_at":null,
     "rows":{"fight iq":{"v":7,"src":"analyst-footage","why":"reads counters well vs Evloev tape","at":"2026-12-09"}}}}}
  v = 1-10, or null = reviewed but genuinely unscoreable (shown as a dash, counted as unrated). src = analyst-footage | analyst-reports | analyst-stats.
Commands (run from anywhere; then commit + push pipeline/app/v044_overrides.json, or let the next routine commit it):
  python3 pipeline/app/v044_override.py show  "Diego Lopes" [--card 2026-12-12]     # current merged table: value, source, reason, what is missing
  python3 pipeline/app/v044_override.py set   "Diego Lopes" "fight iq" 7 --src analyst-footage --why "reads counters well"
  python3 pipeline/app/v044_override.py set   "Diego Lopes" "jab" none --src analyst-footage --why "too little tape to judge"   # dash
  python3 pipeline/app/v044_override.py rm    "Diego Lopes" "fight iq"                 # back to the auto value
  python3 pipeline/app/v044_override.py review "Diego Lopes" [--undo]                  # mark reviewed: app shows a normal analyst table, no auto/missing chips
  (set ... --mark-reviewed does both in one go)   missing --card 2026-12-12   # list every missing field on a card's auto tables
"""
import os,sys,json,argparse,datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE); sys.path.insert(0,HERE+'/model')
import v044_auto as A
F=os.path.join(HERE,'v044_overrides.json')
def load():
    try: return json.load(open(F))
    except FileNotFoundError: return dict(version=1,fighters={})
def save(D):
    tmp=F+'.tmp'; json.dump(D,open(tmp,'w'),indent=1,ensure_ascii=False,sort_keys=True); json.load(open(tmp)); os.replace(tmp,F); print('saved',F)
def ent(D,name):
    k=A.nm(name); return D['fighters'].setdefault(k,dict(name=name,reviewed=False,reviewed_at=None,rows={}))
def row_name(r):
    r=r.strip().lower(); rows=A._load()['ROWS']
    if r not in rows: sys.exit(f'unknown row {r!r}; rows: '+', '.join(rows))
    return r
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('cmd',choices=['show','set','rm','review','missing']); ap.add_argument('args',nargs='*')
    ap.add_argument('--src',choices=A.SRCS[2:]); ap.add_argument('--why'); ap.add_argument('--card'); ap.add_argument('--undo',action='store_true'); ap.add_argument('--mark-reviewed',action='store_true')
    o=ap.parse_args(); D=load(); today=dt.date.today().isoformat()
    if o.cmd=='set':
        name,row,val=o.args; row=row_name(row)
        v=None if val.lower() in ('none','null','-') else int(val)
        if v is not None and not 1<=v<=10: sys.exit('value must be 1-10 or none')
        if not o.src or not (o.why or '').strip(): sys.exit('--src and --why are required')
        e=ent(D,name); e['rows'][row]=dict(v=v,src=o.src,why=o.why.strip()[:140],at=today)
        if o.mark_reviewed: e.update(reviewed=True,reviewed_at=today)
        save(D)
    elif o.cmd=='rm':
        name,row=o.args; e=ent(D,name); e['rows'].pop(row_name(row),None); save(D)
    elif o.cmd=='review':
        e=ent(D,o.args[0]); e.update(reviewed=not o.undo,reviewed_at=None if o.undo else today); save(D)
    elif o.cmd=='show':
        name=o.args[0]; iso=o.card or today
        rec=A.table_record(name,iso,name,A.load_overrides())
        print(f"{name} as of {iso}: {rec['counts']}  reviewed={rec['reviewed']}  thin={rec['thin']}")
        for r,x in rec['rows'].items(): print(f"  {r:18s} {'-' if x['v'] is None else x['v']:>2}  {x['src']:16s} {x['why']}")
    elif o.cmd=='missing':
        T=json.load(open(os.path.join(HERE,'v044_auto_tables.json')))
        for iso,c in sorted(T.get('cards',{}).items()):
            if o.card and iso!=o.card: continue
            for k,rec in c.items():
                m=[r for r,x in rec['rows'].items() if x['src']=='missing']
                if m and not rec.get('reviewed'): print(iso,rec['name'],':',', '.join(m))
if __name__=='__main__': main()
