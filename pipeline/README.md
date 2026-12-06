# UFC Stats app – data pipeline (self-updating)

The site (`index.html` + `data.json` at the repo root) is rebuilt by GitHub Actions: **`.github/workflows/update-data.yml`**.

| When (CST, Saskatoon) | Mode | What |
|---|---|---|
| Daily ~5:37 AM | full | UFCStats fight data, UFC.com events/results/rankings/athlete pages, news feeds, odds → rebuild |
| Sat ~5:37 PM, Sun ~12:37 AM | full | fight-night card changes and results |
| Every 3 h (hourly Fri/Sat UTC) | odds | BestFightOdds lines; also re-checks UFC.com event pages for cards in the next 8 days and upgrades the run to full if the parsed bout list changed; publishes only if a line moved or the card changed |
| Any time | either | Actions tab → *Update data* → *Run workflow* |

`python3 pipeline/run.py full|odds` runs the same thing locally (stdlib Python + curl). An odds run that detects a late UFC.com card change (added, removed, or swapped fighter pairs on an event in the next 8 days) prints `odds -> full: card change detected` and continues as a full run in the same job. The check compares parsed bouts only, so title or rank noise on the page is ignored; if the UFC.com fetch fails, the odds run continues unchanged.

Steps (all in `pipeline/app/`): `update_mirror.py` (UFCStats CSVs from the public Greco1899 scrape) → `fetch_sources.py`
(UFC.com) → `fetch_news.py` (RSS headlines naming app fighters + `news_manual.json`) → `refresh_odds.py` (BestFightOdds).
Odds runs first call `check_card.py` (public UFC.com event pages for cards in the next 8 days) and may escalate to full.
→ `build_app_data.py` (ratings via `ratings.py`/`elo.py`/`areas.py`, stats estimate via `fit_overall.py`) → `make_html.py`
(`ufc-stats-app.html` + `data.json`). The page embeds its data (works offline) and re-checks `data.json` on load, reloading
once if a newer build exists.

**Safety.** Listing pages are validated before they replace the cached copy; mirror CSVs only replace the current copy when
the header matches and rows did not shrink. After building, `run.py` compares with the last published `data.json` and refuses
to publish (restores the old files, exits 1 → failed run, red X in Actions) if there are no events, an event has no bouts,
the first event is in the past, <10 ranking divisions, <60% of fighters rated, fighter count down >20%, or odds coverage
collapsed.

**Health check.** `health_check.py` runs after every run (even failed ones) and keeps one issue labelled `data-health` open
listing: failed/aborted runs, scraper or feed failures and layout changes, stale UFCStats data, missing odds for fights in the
next 10 days, card fighters (next 21 days) missing height/reach/age/record/rating/stats, unlinked (TBD) fighters, and short
rankings lists. The issue closes itself when the list is empty.

Sources are public pages only, fetched ~1 request every 0.5–2 s with an identifying user agent. Unofficial fan app.
**Fighters (Nov 29, 2026).** The app holds every fighter on an upcoming card, every fighter in the official UFC.com rankings
(champions, top 15, P4P), and the active roster = everyone with a UFC fight in the last 2 years (UFCStats data; `ROSTER_DAYS`).
Roster athlete pages are found by name (`cache/roster.json` remembers the UFC.com slug, re-checked weekly; redirects that land on a
different person are rejected) and refreshed every 7 days, at most `ROSTER_MAX_FETCH` (450) new pages per run. A fighter with no
usable UFC.com page is still listed from UFCStats data alone (no photo/pro record). Rankings keep UFC.com's tied numbers (shown as T).
**Weights.** Rating weights are fitted, not hand-set: `app/fit_weights.py` (skill composite + results/skill/ranking blend, fit on
2018-2021 fights, checked on held-out 2022+, production = refit on all fights) runs in the first full run each Monday; the parlay
leg weights are fitted in `app/parlay_calib.py` the same way. Results in `app/weights_fit.json` and `app/parlay_calib.json`.
Ratings/model docs: `app/README.md`. Analyst technical scores in `fighters/` are score tables only.

## Parlay builder (event page → *Parlay builder*)
Computed in the page from each data refresh, so it updates with every workflow run. A leg is eligible only when the stats
estimate and the no-vig market pick the same winner. Leg % = fitted blend of stats estimate and market minus fitted penalties for 730+ day layoffs, <2 UFC fights and
big stats/market gaps (`parlay_calib.json` → `leg`; Nov 29 fit: 0% stats / 100% market, small thin-sample penalties). Ranking = historical win rate of similar legs (shrunk toward the leg %), tie-break on leg % then style
(striking differential, takedowns vs opponent TDD, last-3 form). Combined % = product (correlation ignored); odds = product of
median decimal lines. Historical rates: `app/parlay_calib.py` → `app/parlay_calib.json` (legs on UFC fights 2022+ joined
with public closing odds from `sources/parlay-hist.csv`; buckets = band × agreement (within 10 pts or not) × risk flags,
shown when n ≥ 40). Re-run it by hand only if the leg rule or rating model changes. For fun/info, not betting advice.

## Model picks, track record, late news (added Nov 29, 2026)
- `app/picks.py` (every run, after `build_app_data.py`): v0.5-fit/blend70 pick for each bout with a market (`app/model/`), locked 24h
  before the card (or the last pre-start pick), graded from UFC.com results; record counts only locked picks from Dec 5, 2026.
  History in `app/picks.json`; card diffs for replacement / off-the-card flags in `app/card_state.json`. Odds-only runs rebuild
  when a pick is due to lock (`picks.py --due`). Model weights are a frozen copy of the analyst's live file (`app/model/LIVE.json`).
- Monday refit: `fit_settings.py` (Elo K, new-fighter boost, decay, finish/split multipliers) then `fit_weights.py --rebuild`
  (skill/blend weights + rating scale settings + display scale). Train 2018-2021, test 2022+, accepted only if better on test.
- Nov 30, 2026: layoff decay is steady regression to the mean (RHO/yr) + extra decay after an IDLE0 >= 0.75 yr layoff (the free
  0.25-yr start only won by noise). Tested and rejected (held-out not better): extra gain for beating ELITE-rated opponents /
  smaller loss to them (elo.update EW/LS, kept neutral), résumé bonus with a fitted elite threshold (bonus still fits to 0;
  `FIT_Q=1` to retest). Weekly refits warm-start from the last accepted fit for stable ratings.

## Next fight strip on fighter profiles (Dec 5, 2026)
When a fighter is booked on an upcoming card the app already has (the same UFC.com card data used for Events, including after an odds-run card-change check), their profile shows one compact strip under the photo: opponent, event name, date (America/Regina, labelled CST), and the live model pick with its win % next to the market %, using the same numbers as the event/picks page. A weight-class or "5 rds" tag is included when it fits on that line. The strip links to the matchup. If the fighter is not booked, nothing is rendered (no empty state or "no upcoming fight" text). A replacement (for example Magomedov → Kopylov) drops the old fighter's strip and adds the new one on the next full or odds run. Built into `web/app.html` and published by `make_html.py` on every run; no manual weekly step and no change to the pick model or weights.

## Two flags on upcoming bouts (Dec 6, 2026)
Both are tags only: the pick of record (flagr50, flagb5h on debutant bouts) never changes.
- **Stats-vs-odds flag** (the existing green dot, now labelled "Stats back the favourite"): the market favourite that the odds-free r50 stats estimate backs by 5+ points more than the no-vig line. Computed in `picks.py` (`flag_of`, `FLAG_PTS`), locks with the pick.
- **0.4.4≠ tag** (purple pill, plus a "v0.4.4" bar in the matchup view and the pill on the Next fight strip): v0.4.4 would pick the other fighter. `picks.py` section 1b runs `app/model/v044_flag.py` for every picked bout until the card starts (frozen after) and stores `v44` in `picks.json`; only disagreements are shown.
  Source per bout, best first: **card** (the analyst's full real v0.4.4 for that bout) -> **tables** (both fighters have an analyst 1-10 profile table: v0.4.4 `ratings_edge` on the tables + market odds factor + KO marker, other factors 0) -> **est.** ("v0.4.4 (est.)": non-debut bouts only, the same maths on the data ratings the pick model already computes). Only est. bouts carry "(est.)".
  The real inputs live in `app/v044_analyst.json`, written on the analyst's box by `backtest/tools/publish_v044_app.py` (latest table per profile + real card results) and committed; the Action only reads it. It re-runs automatically whenever `v044.py score` / `v05fit.py score` run (card build and lock) and by a box routine, and it commits only when the content changed. Missing or stale file -> everything falls back to est.
- Record (Sunday and every run after results): `record.flag` (flagged favourite W-L vs wins the odds expected) and `record.v44` (v0.4.4 side W-L vs odds-expected, model-pick W-L and favourite W-L on the same fights) in `picks.json`; shown in the Model track record panel. `record.flag` counts every locked, graded flagged pick since Dec 5 (the flag already existed); `record.v44` counts from UFC 335 (Dec 12), the first card with the tag.
- `app/model/v044_flag.py selftest` checks the vendored `ratings_edge` is byte-identical to the analyst's `v044.py` (when that is on the machine).
