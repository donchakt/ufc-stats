# UFC Stats app
- `fetch_sources.py` – pulls public UFC.com pages (events, upcoming/completed event pages, rankings, athlete pages) into `cache/` (`--refresh` to re-download).
- `check_card.py` – on odds runs, re-fetches public UFC.com event pages for upcoming cards in the next 8 days and compares the parsed fighter pairs to the cached pages; a real card change upgrades the job to a full run. Fetch failures do not fail the odds run (`--self-test` for the no-network checks).
- `fetch_dwcs.py` – pulls public Wikipedia Dana White's Contender Series season pages (2017 onward, plus Brazil) into `cache/dwcs.json`. Display only: previous-fight lists in the app, never model features.
- `build_app_data.py` – builds `app-data.json` (all upcoming-card fighters + current UFC.com top-15/champions) from the cache + UFCStats mirror + supplement.
- `compact.py` – tuple-packs the data; `make_html.py` – writes the offline single-file app `ufc-stats-app.html` (all 225 fighters).
- Page (canvas) = card fighters only (90) for size; its source is saved as `page-source.canvas.tsx`. Weekly refresh: fetch --refresh -> build -> make_html -> rewrite the Page data arrays (EV/FD/CARDS) from `compact.compact(True)`.

## v2 app (5 bottom tabs) — Nov 10 2026
Tabs: Events (cards → fights in running order → matchup + win probability), Rankings (accordion, one division open), News (news.json, curated, links checked), Search (profile), Compare.
Pipeline: `fetch_sources.py` (UFC.com + BestFightOdds into cache/) → `build_app_data.py` (→ app-data.json; uses `ratings.py`) → `make_html.py` (→ ufc-stats-app.html, deep links like `#tab=rankings&div=2`, `#v=m,0,0`). `compact.py` packs data for both the HTML and the Page (Page keeps 6 fights for card fighters, 3 for others).

### Overall rating (/10) — ratings.py v2 (Nov 10, 2026; v1 kept in ratings_v1.py)
**1. Results vs. quality of opposition (RES)** — `elo.py`: Elo over every UFC fight in the data (UFCStats mirror + Oct 2026 event pages + UFC.com results to Nov 7, 2026). Start 1500; K = 64 × (1 + 1/(prior fights + 1)); expected score 1/(1+10^(−ΔElo/400)), so beating strong opponents counts more. KO/TKO or submission ×1.25, split/majority decision ×0.5, DQ ×0.5, draw = 0.5, no-contest = activity only. Inactivity decay toward 1500 before each fight and at "now": R = 1500 + (R−1500)·exp(−max(0, idle years − 0.75)/2.5). RES = 1 + 9/(1+exp(−(Elo−1550)/130)).
**2. Skill (SKILL), opponent-adjusted** — the five area scores (analyst `fighters/<slug>.md` where present, else `data_ratings.py` percentiles: 60% career / 40% last 4, score = 1 + 9 × percentile). Strength of schedule SoS = recency-weighted (0.8^i) mean pre-fight Elo of the last 6 UFC opponents; area' = 5.5 + (area−5.5)·m + (SoS−1500)/400 with m = clip(1 + (SoS−1500)/600, 0.6, 1.3), clipped 1–10. SKILL = 0.25 Striking + 0.15 Wrestling + 0.15 Grappling + 0.25 Defence + 0.20 Cardio/Durability (adjusted areas; the 5 bars show adjusted areas).
**3. Ranking (RANK)** — current UFC.com rank in the fighter's division: Champion 10; #k → 9.3 − (k−1)·1.8/14 (#1 9.3 … #15 7.5); unranked 5.0.
**Overall** (v5, Nov 10 2026) = 0.70·PERF + 0.30·RANK, PERF = prior + shrink·((0.40·RES + 0.30·SKILL)/0.70 − prior), shrink = min(1, (UFC fights+1)/3), prior = pro-record prior for <5 UFC fights else 5.5. I.e. 40% results / 30% skill / 30% ranking for anyone with 2+ UFC fights, plus the résumé bonus; unranked fighters use implied rank = min(7.2, PERF). (v4 was 50/20/30 with shrink (n+1)/5; changed because it scored better on held-out 2022+ fights, see below.)
Consistency rule: a ranked contender whose last UFC fight was a loss to the reigning champion of that division is capped at champion − 0.1 (applies now to Topuria and Chimaev, both 9.0 → 8.6).
Checks (`check_ratings.py`, `spearman.json`): Spearman of overall vs official order (champ + #1–15) per division: FLY 0.86, BW 0.91, FW 0.88, LW 0.78, WW 0.86, MW 0.87, LHW 0.67, HW 0.91, W-SW 0.90, W-FLY 0.92, W-BW 0.75. No unranked fighter rates at or above his division's champion. Fewer than 3 UFC fights → marked *; UFC debutants NR.
Limits: Elo is cross-division (one number per fighter); rankings component is current only; analyst scores exist for 14 fighters.

### Win probabilities
- **Our model** (v0.4.4): shown only when `events/<card>.v044.json` exists for that card (none yet for upcoming cards).
- **Stats estimate** (v3 fit, `fit_overall.py`): P(A) = 1 / (1 + exp(−k · (OVERALL_A − OVERALL_B))) on the overall rating exactly as displayed (1 dp), so the higher overall is always the favourite and a bigger gap is always a bigger edge (equal overall = 50%). Fitted on the same 3,539 UFC fights 2018-01-01..2026-11-07 with every input computed strictly before each fight. Historical UFC rankings are not in the data, so the ranking part uses a point-in-time proxy: champion = winner of the latest title bout in the class (vacated if they leave the class or are idle 2+ years), #1-#15 = pre-fight Elo order among fighters active in the class in the last 2 years (today's proxy matches 11/11 official champions and has 128/165 official ranked fighters in its top 15). k = 0.43, log loss 0.6697 (old perf fit 0.6675), Brier 0.2387 (old 0.2375), 58.1% winners excluding 156 equal-rating ties (old 58.5%). Calibration (predicted → actual): 55% → 54% (2,149), 64% → 62% (1,003), 73% → 81% (221), 82% → 80% (10). Held-out (fit 2018-21, test 2022+, n 2,032): log loss 0.6652, Brier 0.2364, 58.7% (v4 weights on the same setup: 0.6686 / 0.2380 / 58.3%). Weight grid on 2018-21: the train-best 25/50/25 tested a little better (0.6649) but flipped more current-market favourites (14/20 vs 16/20 agree) and put Nunes over Harrison; 40/30/30 was chosen as a smaller step that also beats v4 on held-out (log-loss diff −0.0016, 95% bootstrap CI −0.0027..−0.0006). Cached in winprob_fit.json (version 3), components in winprob_hist_components.json; `python3 fit_overall.py --rebuild` recomputes everything.
- **Market**: median no-vig implied % across sportsbooks on BestFightOdds event pages (book count shown). Context only.

## v3 ratings + redesign (Nov 10, 2026)
- Unranked fighters: rank component implied from results/Elo (capped 7.2) instead of a flat 5.0.
- Thin UFC samples (<~5 fights) blend in the pro record as a light prior. Badges: Prospect (<=4 UFC fights, pro win% >=80%, UFC W>L) and Small sample (<3 fights).
- "Capped 0.1 below the champion who beat him" rule removed.
- Résumé bonus: Q = sum over UFC wins of max(0,(opp pre-fight Elo-1600)/100)*exp(-yrs/8); bonus = 0.6*(1-exp(-Q/6)), shrunk for thin samples. Elo blended 25% toward the 4-year peak. Overall capped at 9.8.
- Win-prob fit unchanged (k=0.48, n=3539, 58.5% picks, log loss 0.6675).
- HTML app: broadcast-style design (web/app.html -> make_html.py). Fighter photos are hotlinked from public UFC.com athlete pages (upper-body style, then full-body, then initials). Unofficial fan app; no UFC logos. PWA manifest + generated octagon icons in web/.

## Odds + area scores v4 (Nov 10, 2026, ~10:25 PM CST)
- refresh_odds.py: re-pulls public BestFightOdds pages -> cache/odds.json (median moneyline, best line + book, no-vig %, books, opening line from the fighter's BFO page), rebuilds, deploys to GitHub Pages only if odds changed (--force to rebuild anyway, --no-push, --no-verify). ~3-5 s to fetch/build, ~35 s including the Pages md5 check.
- areas.py: area scores are opponent-adjusted, recency- and opponent-quality-weighted sub-scores on a smooth 1-9.9 logistic scale (see docstring). Tap an area in the app for sub-scores. Win-prob k not refit (historical fit still uses v2 areas).
- Tale-of-the-tape/profile: gold diamond = division average, "Div avg x" under each stat, legend chip.

## Nov 29, 2026: roster, rank ties, fitted weights
- Fighters: 269 -> 818 (all ranked + card fighters + everyone with a UFC fight since Nov 2024). See pipeline/README.md.
- Rankings tab shows UFC.com's own numbers incl. ties (e.g. Pantoja and Kape both #1 at flyweight), not list position.
- Weights fitted on past fights (`fit_weights.py`, `weights_fit.json`), replacing the hand-set .25/.15/.15/.25/.20 skill weights and
  .40/.30/.30 blend. Fit on 1,507 fights 2018-2021, scored on 2,062 held-out fights 2022+: log loss 0.6657 -> 0.6602, Brier
  0.2367 -> 0.2341, winners 58.6% -> 60.5% (log-loss gain 95% bootstrap CI -0.0093..-0.0015). Production weights (refit on all
  3,569 fights): skill = .39 Striking + .10 Wrestling + .19 Grappling + .32 Defence + .00 Cardio/Durability proxy;
  overall = .21 Results + .64 Skill + .16 Ranking (plus the résumé bonus). Win-prob slope k = 0.51.
  Structural settings (Elo K/multipliers, shrink 3, unranked cap 7.2, rank scale, bonus) are unchanged and not yet fitted.
- Parlay leg weights fitted in `parlay_calib.py` (924 legs 2018-2021 -> 1,125 legs 2022+: log loss 0.5868 -> 0.5778);
  the fit puts 0% on the stats estimate (closing market already contains it).
- UFCStats lists Patricio Freire's 2026 fights as "Patricio Pitbull"; `update_mirror.py` merges the names (NAME_FIX).

## Dec 2, 2026: r50 stats model + flagr50 pick of record
- `model/stats50.py` (+ `stats50.json`): market-free r50 stats model. Glicko-style performance Elo (hyperparameters fitted on
  2008-2021 fights, frozen), recency-weighted side features (half-life 1.5 yr) and per-stat Elos -> 70 features -> L2 logistic
  regression (no intercept, mirrored rows) refit on all completed UFC bouts since 2008 on every run. No betting prices are inputs.
  Walk-forward 2024+ (n 971): log loss 0.6059 / 67.9% on its own (betting market 0.5850 / 70.2%; old shown estimate 0.6147 / 66.9%).
- `stats50_step.py` (pipeline step after Build data, non-fatal): writes `p50` per bout and replaces the shown stats estimate with the
  fitted display blend sig(.5901 lg p50 + .6397 lg old Sherdog-based estimate + .1936 chin term) (walk-forward 2024+: 0.5984 / 68.6%).
  Bouts where a fighter has no UFC fights get no p50 and keep the old estimate. Old values are kept as `est_old`/`estf_old`.
- Pick of record `flagr50` (`model/flagr50.json`): logistic(1.0445 lg market + .1893 lg p50 + 1.4382 max(0, p50 fav - market fav)
  - .3214 five-round + .2213 chin term), fitted 2019-2023; untouched 2024+ (n 971): log loss 0.5734 / 71.2% vs
  flagb5h 0.5784 / 70.8% vs market 0.5850 / 70.2% (gain -0.0051, 95% CI -0.0086..-0.0017). Falls back to flagb5h (kept as shadow, `shadow.flagb5h`) when p50 is missing.
  Layoff guards unchanged. `fit_flagb.py` refits flagr50 weekly with a held-out last-365-day gate (no worse log loss, stable
  signs on 3 expanding refits, bounded steps, >=150 fights); it is only promoted when all checks pass.
- Backup + REVERT.sh: /workspace/ufc-analyst/app/backups/2026-12-02-before-r50/.

## Dec 5, 2026: Next fight strip on fighter profiles
A compact "Next fight" strip sits under the photo on a fighter profile when that fighter is booked on an upcoming card in the published card data. It shows the opponent, event, date (America/Regina, labelled CST), and the same pick / market % as the event page, and it links to the matchup. Unbooked fighters (and fighters who have just been replaced off a card) get no strip. Generated by `make_html.py` from `web/app.html` on every full and odds run. Backup + REVERT.sh: /workspace/ufc-analyst/app/backups/2026-12-05-before-nextfight/.

## Dec 28, 2026: Upset watch replaces the 0.4.4≠ badge
Display only: web/app.html (upsetTag) shows "Upset watch: <last name>" when the stored Scenario pick is the market underdog. Historical v0.4.4 disagreement records are kept and labelled "Old v0.4.4 flag". Backup + REVERT.sh: /workspace/ufc-stats-site/pipeline/app/backups/2026-12-28-upset-watch/REVERT.sh.

## Dec 6, 2026: "0.4.4≠" tag + flag label
See pipeline/README.md ("Two flags on upcoming bouts"). Files: `model/v044_flag.py` (decision + vendored v0.4.4 maths), `v044_analyst.json` (analyst tables + card results, written on the analyst's box), `picks.py` section 1b and `record.flag` / `record.v44`, `compact.py` pick element [5], `web/app.html` (`v44tag`, `v44of`, bout row, matchup view, strip, track panel). Backup + REVERT.sh: /workspace/ufc-analyst/app/backups/2026-12-06-before-v044flag/.

## Model toolkit + "Your picks" (Dec 8, 2026, tdizzy pt553u) — display and tracking only; no pick, confidence or model changes
- **Fight view → "Model toolkit"** (collapsed `<details>`): market no-vig %, picks model, v0.4.4 (`est.` for prebuild tables, `THIN` for a debut or <3 UFC fights), r50 stats model; the Picks/v0.4.4/Stats **Fav/Dog pattern** with its *past* record (`toolkit_history.json`, 2024+ backtest + live to Dec 5, with newer graded live fights added by `picks.py`; labelled "not a prediction", n shown, "small sample" under 30); each fighter's top-3 table-row edges (`v044_analyst.json` tables); injury notes (with the analyst's confidence) and habits (`v044_analyst.json` `notes`, parsed from the profiles by the analyst's `publish_v044_app.py`).
- Built by `toolkit.py`, called from `picks.py` on every run (stored as `bout['tk']`, packed as bout row index 15 by `compact.py`, drawn by `tkPanel()` in `web/app.html`). Nothing to do by hand: the analyst publisher (`v044-app-publish` routine / prebuild) refreshes tables + notes + history; the Action does the rest.
- **Your picks**: `backtest/tools/log_my_pick.py --card 335 --fighter Lopes [--conf 70]` writes `my_picks.json` (committed + pushed before the card = proof) and `backtest/live/gut-picks.csv`. `picks.py` grades each pick from UFC.com results (`picks.json` → `mine`), tallies it beside picks model / v0.4.4 / stats / favourite on the same fights (`record.mine`), and the track-record panel shows "Your picks" only once one exists. Picks logged after a card starts are tracking-only and never counted.
- Backup + revert: `backups/2026-12-08-toolkit/REVERT.sh`.

## Dec 8, 2026: auto v0.4.4 tables, analyst overrides, unverified news flags
See pipeline/README.md (section 'Auto v0.4.4 tables + analyst overrides + unverified news flags'). Files: model/v044_auto.py, model/v044_auto_map.json, v044_override.py, v044_overrides.json, v044_auto_tables.json, injury_scan.py, news_flags.json, news_scan_archive.json, tests/injury_scan_cases.json.
