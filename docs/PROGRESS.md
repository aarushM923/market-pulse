# Progress

Running log: what is done, what is next, open questions. Newest first.

## 2026-12-08: interview notes kept off GitHub

- `docs/INTERVIEW_NOTES.md` is no longer tracked: it stays on this Mac only and is listed in
  `.gitignore`. Copies remain in earlier commits on GitHub.

## 2026-12-07 (late): fresh-clone rebuild test passed

- Cloned the repo from GitHub into a scratch folder, copied `.env`, ran `make setup` and
  `make update` exactly as the README says, against a new empty database.
- It rebuilt the same data: 101,320 FRED rows, 227 statements (all 249 Fed pages downloaded
  again), 321 Taylor months, 152 alerts, beta 2.02, curve variance 95.8%. Tone scoring was
  not rerun (it needs a new approval at gate H3, about $0.05); `make update` correctly
  printed that step instead of spending.
- 154 tests passed (1 skipped: the Postgres test, which runs in CI) and lint was clean in
  the clone.

### Final checklist (SPEC 15): all items done
- [x] Fresh clone plus README steps rebuild everything (scoring needs its own approval)
- [x] Dashboard shows current FRED data (R1)
- [x] Every statement from 2000 to today has a tone score with a reason; tone chart renders (R2)
- [x] Backtest report shows n of at least 200 (224) and all metrics from 8.2 (R3)
- [x] Taylor rule chart renders with the expected historical shape (R4)
- [x] A real alert email has been received (R5): the test alert sent through Gmail on
      2026-12-07 arrived (gate H4). The alerts page lists 152 historical alerts.
- [x] Q1 to Q4 results on their pages and in `reports/`, computed as pre-registered
- [x] CI green; coverage targets met
- [x] No secrets in git history (gitleaks in CI)
- [x] `docs/METHODOLOGY.md` explains every number in plain English
- [x] Gate H5: 5-statement spot check done at your request against the statement text
      and FRED's actual rate changes: 4 right, Dec 16 2015 probably the wrong sign (see
      METHODOLOGY); scores accepted without changing the prompt

## 2026-12-07 (night): tone scored; Phases 3, 4, 7, 8, 9 run on real data

- **Gate H3:** you approved about $0.08. Only the Anthropic key was set, so scoring used
  Claude Haiku: 227 of 227 statements scored on the first pass, 0 failed, 263,376 input and
  23,997 output tokens (about $0.04), plus 50 stability calls.
- **Phase 3:** stability 0.04 (target under 0.1), sign agreement 98.6% of 74, all three
  anchors pass; the anchor test fixture now holds the real recorded replies. Tone page
  renders with every score. Waiting on gate H5 (your 5-statement spot check).
- **Phase 4 accepted:** n = 224; next day r = 0.043 (p = 0.517), hit rate 51.6%; same day
  r = 0.049 (p = 0.464). The page matches `reports/backtest.md` number for number. The
  summary paragraph claimed a same-day effect that the data does not show; fixed (see
  DECISIONS).
- **Phase 7 accepted:** Newey-West, permutation, Holm and out-of-sample results on the page
  and in the report; none of the 8 tests significant after Holm; out-of-sample R squared
  -0.009.
- **Phase 8 accepted:** all 6 event tests with Holm; slope on the statement day is the only
  significant one (r = -0.23, Holm p = 0.003).
- **Phase 9 accepted:** every statement has a word-count score (216 of 227 match a
  phrase); all four comparisons in `reports/tone_baseline.md`; the LLM did not beat the
  word count at predicting yields.
- **Phase 11 (part):** screenshots of all six pages in `docs/img/`, README results table and
  extension results, METHODOLOGY results, interview notes filled in with real numbers.

### Still open
- Gate H5: you read the 5 statements I listed and confirm the scores look right.
- Gate H4: email credentials for the test alert (Phase 6).
- Fresh-clone rebuild test (Phase 11).

## 2026-12-07 (later): real data loaded; Phases 1, 2, 5 and 10 accepted

- **Gates:** FRED key is in `.env` and works (gate H1, FRED half). Docker Desktop was
  installed but never opened; opened it, Postgres 16 runs in Docker (gate H2 done). The
  `docker` command is not on PATH on this Mac, so the Makefile now also looks inside
  Docker Desktop. Still missing: an LLM key (rest of H1).
- **Phase 1 accepted:** 19 FRED series, 101,320 rows, first run 21 seconds. A second run
  fetched only the last 60 days and the row count stayed 101,320 with 0 duplicate
  (series, date) pairs; 3,012 holiday "." values are stored as empty. The dashboard shows
  real data through the latest FRED dates (yields and fed funds 2026-12-04, 2s10s
  2026-12-07, payrolls and unemployment 2026-11). CPI year-over-year ends 2026-09 because
  FRED has no CPI for 2025-10 (not published during the shutdown).
- **Phase 2 accepted:** 227 statements stored in Postgres, 2000-02-02 to 2026-10-28,
  13 unscheduled, none empty; 0 new downloads (all from cache).
- **Phase 5 accepted:** 321 months. The rule is below zero in 2009 (low -2.67%, Jan 2009)
  and spring 2020 (-7.85%, Apr 2020) and far above the actual rate in 2021-2022 (10.40% vs
  2.56% in Sep 2022), the shapes SPEC 8.3 asks for.
- **Phase 6 partly:** 152 historical alert days backfilled and listed on the Alerts page and
  as markers on the dashboard; none emailed (history). Waiting on gate H4 for the test email.
- **Phase 8 partly:** 6,733 curve days; level 77.5%, slope 12.9%, curvature 5.3% (95.8%,
  check passes); 2000-2014 cosine similarities 1.000, 0.993, 0.992. The 6 event tests wait
  for tone scores.
- **Phase 10 accepted:** primary-sample beta 2.02, gamma 1.08, rho 0.954; full, `ex_zlb`,
  per-chair and 152 rolling estimates on the Taylor page and in `reports/taylor_estimate.md`.
- Checked the Dashboard, Taylor rule, Yield curve and Alerts pages in a browser on the real
  database.

### Next
1. LLM key in `.env` (OpenAI or Anthropic), then the dry-run estimate (gate H3), scoring,
   stability check, spot check (gate H5).
2. Then backtest (Phases 4 and 7), curve tone tests (Phase 8), word-count baseline (Phase 9).
3. Email credentials (gate H4) and the test alert.
4. Screenshots, README results, fresh-clone test (Phase 11).

## 2026-12-07: interview notes for the extensions; still waiting on gates H1 and H2

- Drafted answers 6 to 11 in `docs/INTERVIEW_NOTES.md` (Newey-West, Holm, curve PCA,
  dictionary baseline, estimated Taylor rule, pre-registration). Every number that needs real
  data is marked **[after live run]**; none is filled in.
- Checked again: no `.env`, no Docker, and no Anthropic CLI login on this Mac, so Phase 1
  cannot start. All code for Phases 0 to 10 is written, tested and green in CI.
- Everything from here on needs real data: Phase 1 to 10 acceptance, screenshots, README
  results, and the fresh-clone test (Phase 11).

## 2026-12-05 (later): code complete for Phases 7 to 10; waiting on gates H1 and H2

### Done
- **Phase 7 code (Q1):** `analysis/stats.py` with hand-written OLS, Newey-West, permutation
  test and Holm; the backtest now reports all four robustness tests and the out-of-sample
  result in `reports/backtest.md` and on the Backtest page.
- **Phase 8 code (Q2):** seven more Treasury maturities in the FRED ingest; `curve_pca.py`,
  `python -m marketpulse curve`, tables `curve_pca_runs` and `curve_factors` (migration
  0002), `reports/curve_pca.md`, and a new Yield curve page.
- **Phase 9 code (Q3):** DFEDTAR in the ingest; `dictionary.py` with the SPEC word lists,
  `python -m marketpulse baseline`, tables `dictionary_scores` and `baseline_runs`
  (migration 0003), `reports/tone_baseline.md`, and a word-count line, matched phrases and
  comparison card on the Fed tone page.
- **Phase 10 code (Q4):** `taylor_estimate.py`, `python -m marketpulse taylor-estimate`,
  table `taylor_estimates` (migration 0004), `reports/taylor_estimate.md`, and an estimated
  rule line, per-chair table and rolling chart on the Taylor rule page.
- `make update` now also runs the estimated Taylor rule, the curve PCA and the baseline.
- 152 backend tests pass (plus the Postgres end-to-end test in CI, which now covers all
  three new commands). Each formula has a hand-checked test; Newey-West, Holm and PCA are
  also cross-checked against statsmodels and numpy.
- Looked at every new page in a browser against a throwaway SQLite database of made-up
  data (kept outside the repo). That found and fixed two display problems: the factor
  history always ended at zero (see DECISIONS), and the rolling Taylor chart hid the
  near-zero years instead of leaving a gap.

### Acceptance still pending real data
Phases 7 to 10 accept on real data (SPEC 9), so they wait for Phases 1 to 6, which wait for
gates H1 (API keys) and H2 (Docker).

## 2026-12-05: four quant extensions pre-registered in SPEC

- Added Q1 to Q4 to SPEC (section 2.1): robust backtest statistics (Newey-West, permutation
  test, Holm correction, out-of-sample test), yield-curve PCA, a dictionary baseline for the
  tone scores, and an estimated Taylor rule. They become Phases 7 to 10; polish moves to 11.
- Pre-registered before any real-data run: `reports/` was empty and no live LLM call had been
  made. The tests, samples, split dates and word lists must not change after seeing results.
- No code yet. These phases start after Phases 1 to 6 pass on real data (gates H1 and H2).

## 2026-12-01 (later): pushed to GitHub, CI green

- Public repo: https://github.com/aarushM923/market-pulse
- CI run 46749172657 passed all three jobs: backend (ruff, mypy, 98 tests plus the Postgres
  end-to-end test, coverage gate), frontend (type check, lint, build), and a gitleaks scan of
  all 14 commits with no leaks found. Phase 0 acceptance is met.
- CI fixes: the gitleaks GitHub Action cannot scan a repo's very first push (it asks git for
  the parent of the first commit), so CI runs the gitleaks binary directly; and
  `.secrets.baseline` (hashes of accepted false positives) is allowlisted for gitleaks.

## 2026-12-01: code complete for all phases; waiting on gates H1 and H2

### Done
- **Phase 0 scaffold:** repo layout, Makefile (`setup`, `dev`, `update`, `test`, `lint`),
  Docker Compose for Postgres 16, Alembic migration for every table, FastAPI `/health`,
  Next.js app with a nav bar for the five pages, GitHub Actions CI (backend tests on a real
  Postgres, ruff, mypy, frontend build, gitleaks), pre-commit secret scan.
- **Phase 1 code:** FRED client (2 requests per second, 3 tries with backoff on 429/5xx,
  key redaction, "." stored as NULL, full history then 60-day lookback), upserts, series
  API with date range and transforms, dashboard page with all charts and 1Y/5Y/Max.
- **Phase 2 done with real data:** the scraper found **227 statements from 2000 to
  2026-10-28** (above the 200 needed for R3) and validation passes with zero problems.
  Pages are cached in `data/cache/fomc/` (not committed). Parser tests use real saved pages
  from all four eras.
- **Phase 3 code:** LLM interface (OpenAI, Anthropic, FakeLLM), prompt v1, retry with the
  validation error, idempotent scoring, dry-run cost estimate, stability check, sign
  agreement, sanity anchors, tone page with clickable chart and searchable table.
- **Phase 4 code:** backtest with DGS2's own trading calendar, all pre-registered metrics,
  subperiods, `reports/backtest.md` writer with SVG scatter, backtest page.
- **Phase 5 code:** Taylor rule, monthly table, Taylor page with the gap shaded.
- **Phase 6 code:** 2s10s detection, backfill, console/SMTP/Resend senders, 3-email cap,
  `--dry-run`, `--test-email`, alerts page, markers on the dashboard spread chart,
  launchd file.
- **Tests:** 98 passing, 1 skipped locally (Postgres integration, runs in CI). Coverage for
  `analysis` and `alerts`: 98% (target 85%). ruff and mypy (strict) clean. `next build` clean.
- **UI check:** all five pages loaded and clicked through in a browser against a throwaway
  database of real statements plus synthetic numbers (not saved anywhere). With real meeting
  dates the backtest sample is n = 224 (227 minus the first statement and two weekend
  releases).

### FOMC statements per year (Phase 2 acceptance)

| Year | Scheduled | Unscheduled | Total |
| --- | --- | --- | --- |
| 2000 | 8 | 0 | 8 |
| 2001 | 8 | 3 | 11 |
| 2002 | 8 | 0 | 8 |
| 2003 | 8 | 0 | 8 |
| 2004 | 8 | 0 | 8 |
| 2005 | 8 | 0 | 8 |
| 2006 | 8 | 0 | 8 |
| 2007 | 8 | 2 | 10 |
| 2008 | 8 | 3 | 11 |
| 2009 | 8 | 0 | 8 |
| 2010 | 8 | 1 | 9 |
| 2011 | 8 | 0 | 8 |
| 2012 | 8 | 0 | 8 |
| 2013 | 8 | 0 | 8 |
| 2014 | 8 | 0 | 8 |
| 2015 | 8 | 0 | 8 |
| 2016 | 8 | 0 | 8 |
| 2017 | 8 | 0 | 8 |
| 2018 | 8 | 0 | 8 |
| 2019 | 8 | 1 | 9 |
| 2020 | 7 | 3 | 10 |
| 2021 | 8 | 0 | 8 |
| 2022 | 8 | 0 | 8 |
| 2023 | 8 | 0 | 8 |
| 2024 | 8 | 0 | 8 |
| 2025 | 8 | 0 | 8 |
| 2026 | 7 | 0 | 7 |
| All | | | 227 |

2026 has 7 so far; the December 8-9 meeting has not happened yet. 2020 has 7 scheduled
because the unscheduled March 15 meeting replaced March 17-18.

### Waiting on manual steps
1. **H1:** `FRED_API_KEY` and one LLM key in `.env`.
2. **H2:** Docker Desktop (Docker and Homebrew are both missing on this Mac).
4. Later: **H3** approve the dry-run cost estimate, **H5** spot-check 5 scores,
   **H4** pick Gmail app password or Resend for alert email.

### Next, in order, once the gates clear
1. `make setup`, `make migrate`, `python -m marketpulse ingest fred`, then check that the
   dashboard shows data through the latest FRED date and rerunning adds no rows.
2. `ingest fomc` (from cache, no network) and store the 227 statements.
3. `score --dry-run` and check the estimate (gate H3), then `score --yes`,
   `score --stability`, `score --report`; record the numbers in METHODOLOGY; replace the
   placeholder anchor replies with recorded ones; spot-check 5 (gate H5).
4. `backtest` and confirm the report matches the page; `taylor` and check the 2009, 2020 and
   2021-2022 shapes.
5. Email setup (gate H4) and `alerts --test-email`.
6. `taylor-estimate`, `curve` and `baseline` on real data (code done); check the curve
   sanity numbers, the rolling Taylor windows, and that every report matches its page.
7. Screenshots into `docs/img/`, README results table, fresh-clone rebuild test (Phase 11).

### Open questions
- None blocking. The five unused Next.js starter images in `frontend/public/` (`file.svg`,
  `globe.svg`, `next.svg`, `vercel.svg`, `window.svg`) can be removed; they are
  kept for now.
