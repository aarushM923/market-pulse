# Progress

Running log: what is done, what is next, open questions. Newest first.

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
