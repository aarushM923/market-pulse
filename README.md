# Market Pulse

Market Pulse is a personal web app I built to guide my own investing research by tracking
the Federal Reserve and interest rates. It pulls interest rate, inflation and jobs data from
FRED, uses an LLM to rate whether each Fed statement since 2000 leans toward raising or
cutting rates, tests whether shifts in that tone predict the next day's move in the 2-year
Treasury yield, compares the Fed's actual rate with the Taylor rule, and alerts me by email
when the gap between 2-year and 10-year yields moves sharply. Four extra analyses, each
written down before any real result existed, check those findings harder: robust
statistics for the backtest, the yield curve's level, slope and curvature, a word-count
baseline for the LLM, and the Taylor rule the Fed actually followed. It is a research and
tracking tool: it gives no buy or sell signals.

## Screenshots

All six pages on real data (taken 2026-12-07).

**Dashboard**: rates, inflation, jobs and the 2s10s spread with alert days
![Dashboard](docs/img/dashboard.png)

**Fed tone**: every statement's LLM score, the word-count comparison and a searchable table
![Fed tone](docs/img/tone.png)

**Backtest**: does a tone shift predict the 2-year yield's next move?
![Backtest](docs/img/backtest.png)

**Taylor rule**: the 1993 rule, the estimated rule and the actual rate
![Taylor rule](docs/img/taylor.png)

**Yield curve**: level, slope and curvature, and which one Fed tone moves
![Yield curve](docs/img/curve.png)

**Alerts**: every day the 2s10s spread moved more than 10 bps or crossed zero
![Alerts](docs/img/alerts.png)

## Setup on a Mac

1. **Install the tools.** Python 3.11, Node 20 or newer, and
   [Docker Desktop](https://www.docker.com/products/docker-desktop/) (runs the Postgres
   database). Start Docker Desktop once so the `docker` command works.
2. **Get the code.**
   ```bash
   git clone <your repo url> market-pulse
   ```
   ```bash
   cd market-pulse
   ```
3. **Add your keys.** Copy the example settings file, then open `.env` and fill in
   `FRED_API_KEY` (free at https://fred.stlouisfed.org/docs/api/api_key.html) and either
   `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. `.env` is never committed.
   ```bash
   cp .env.example .env
   ```
4. **Install everything** (Python packages, website packages, git hooks).
   ```bash
   make setup
   ```
5. **Start the app.** This starts Postgres, creates the tables, runs the API on
   http://127.0.0.1:8000 and the website on http://localhost:3000. Ctrl+C stops it.
   ```bash
   make dev
   ```
6. **Load data** (in a second terminal). Downloads FRED series and Fed statements, rebuilds
   the Taylor rule table and its estimated version, runs the yield-curve PCA and the
   word-count baseline, and checks for curve alerts.
   ```bash
   make update
   ```
7. **Score Fed tone, once.** First see the cost estimate; nothing is spent.
   ```bash
   cd backend && .venv/bin/python -m marketpulse score --dry-run
   ```
   If the estimate looks fine (it should be well under $1), score everything, then run the
   checks and the backtest:
   ```bash
   cd backend && .venv/bin/python -m marketpulse score --yes
   ```
   ```bash
   cd backend && .venv/bin/python -m marketpulse score --stability
   ```
   ```bash
   cd backend && .venv/bin/python -m marketpulse backtest
   ```
   From then on `make update` scores new statements automatically.
8. **Email alerts (optional).** Set `ALERT_CHANNEL=smtp` with a Gmail
   [app password](https://myaccount.google.com/apppasswords) in `SMTP_USER` and
   `SMTP_PASSWORD`, or `ALERT_CHANNEL=resend` with `RESEND_API_KEY`, plus `ALERT_EMAIL_TO`.
   Send yourself a test:
   ```bash
   cd backend && .venv/bin/python -m marketpulse alerts --test-email
   ```
9. **Run it every weekday at 6 pm (optional).** Installs the macOS launchd job in
   `ops/`, with this folder's path filled in:
   ```bash
   sed "s|REPO_PATH|$PWD|" ops/com.marketpulse.update.plist > ~/Library/LaunchAgents/com.marketpulse.update.plist
   ```
   ```bash
   launchctl load ~/Library/LaunchAgents/com.marketpulse.update.plist
   ```
   Output goes to `data/update.log`. Remove it with `launchctl unload` on the same file.

## How each feature works

Full plain-English detail for every number is in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

**Dashboard (FRED data).** Nineteen FRED series. The dashboard shows 2-year and 10-year Treasury yields, the
effective fed funds rate and its target range, CPI and core PCE (shown as year-over-year %),
unemployment, monthly payroll change, the 10-year minus 2-year spread, and the CBO natural
rate of unemployment; seven more Treasury maturities and the pre-2008 target rate feed the
extensions below. The client keeps to FRED's rate limit, retries failures, stores
missing values as empty rather than zero, and re-fetches the last 60 days on each update to
pick up revisions.

**Fed tone.** The scraper discovers every FOMC statement from 2000 on from the Fed's
calendar pages (227 statements, including emergency meetings such as Sep 17 2001 and
Mar 15 2020), keeps the raw page, and extracts only the statement text. An LLM scores each
one from -1 (leans toward cutting) to +1 (leans toward raising) with a one-sentence reason.
The date is withheld from the model to limit hindsight. Scores are checked for stability
(25 statements scored three times), sign agreement with hikes and cuts, and three
known-answer anchors.

**Backtest.** Tone shift = this statement's score minus the previous one's. Event day t is
the release date; trading days come from the 2-year yield's own data so holidays are
handled.

- Next-day move (primary) = 100 x (2-year close on the next trading day - close on t), in bps
- Same-day reaction (comparison) = 100 x (close on t - close on the previous trading day)

Metrics fixed in advance: n, Pearson and Spearman correlations with p-values, hit rate with a
binomial test against 50%, and the OLS slope with a 2,000-resample bootstrap 95% interval
(seed 42), for all meetings and for 2000-2008, 2009-2019 and 2020 to today.

**Taylor rule.** Monthly since 2000:

    i = r* + pi + 0.5 (pi - 2) + 0.5 x 2 (u* - u)

with r* = 2, pi = core PCE inflation year over year, u = unemployment rate, u* = the CBO
natural rate, and the actual rate = the monthly average of the effective fed funds rate.
The rule is not floored at zero.

**Curve alerts.** A day is flagged when the 2s10s spread changes by more than 10 bps
(strictly; exactly 10.0 does not alert), or when it crosses zero (inversion or
uninversion). All history since 2000 is shown on the dashboard; only new alerts are emailed,
at most 3 per run.

### Quant extensions (pre-registered)

All four were written into [SPEC.md](SPEC.md) (sections 2.1 and 8.2.1 to 8.8) on 2026-12-05,
before the backtest or tone scoring had run on real data, so none could be chosen to
flatter the results. Every one uses free FRED data and no LLM calls.

- **Robust backtest statistics.** Newey-West standard errors (tone is sticky from meeting to
  meeting), a 10,000-shuffle permutation test, a Holm correction for running 8 tests, and an
  out-of-sample test: fit on 2000-2014, predict 2015 onward.
- **Yield-curve factors** (Yield curve page). PCA on daily moves in nine maturities finds the
  level, slope and curvature patterns, then tests which of them Fed tone moves.
- **Word-count baseline** (Fed tone page). Fixed lists of hawkish and dovish phrases give a
  second tone score. It is compared with the LLM on agreement, on actual hikes and cuts from
  FRED, and on how well each predicts the 2-year yield.
- **Estimated Taylor rule** (Taylor rule page). A regression with interest-rate smoothing
  estimates how strongly the Fed really responded to inflation and unemployment, without the
  near-zero years, for each chair, and in rolling 10-year windows.

### Results of the quant extensions (pre-registered)

- **Robust statistics:** Newey-West and permutation p-values agree with the plain ones
  (next day: 0.554 and 0.507). None of the 8 correlation tests is significant after the
  Holm correction. Out of sample (fit 2000-2014, test 2015 on), R squared is -0.009 and the
  hit rate 51.9%: tone did not beat guessing the average move.
- **Yield-curve factors:** level, slope and curvature explain 77.5%, 12.9% and 5.3% of daily
  curve moves (95.8% together), with the same shapes when fitted on 2000-2014 only. The one
  significant link after Holm: a more hawkish statement **flattens the curve on the day**
  (slope r = -0.23, Holm p = 0.003), even though it does not move the 2-year alone.
- **Word-count baseline:** agrees with the LLM (rank correlation 0.75) and covers 95% of
  statements. The LLM matches actual hikes and cuts more often (98.7% vs 90.7%), but neither
  predicts the 2-year yield, so the LLM did not beat word counting on prediction.
- **Estimated Taylor rule:** without the near-zero months the Fed's long-run response to
  inflation is 2.02 (above 1, the Taylor principle; the 1993 rule uses 1.5) and to the
  output gap 1.08, with heavy smoothing (rho 0.954). Bernanke and Yellen have too few
  months above zero to estimate reliably.
- **Taylor rule (1993):** below zero in 2009 (-2.67%) and spring 2020 (-7.85%); far above the
  actual rate in 2021-2022 (10.40% vs 2.56% in Sep 2022).

## Backtest results

Tone scores: Claude Haiku, all 227 statements from 2000-02-02 to 2026-10-28 (run-to-run
difference 0.04; sign agreement with actual hikes and cuts 98.7%). n = 224 meetings.

| Window | n | Pearson r | p | Spearman rho | p | Hit rate | Binomial p | Slope (bps per unit) | 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Next day (primary) | 224 | 0.043 | 0.517 | 0.040 | 0.547 | 51.6% (64/124) | 0.788 | 0.95 | [-2.61, 3.77] |
| Same day | 224 | 0.049 | 0.464 | 0.041 | 0.540 | 50.7% (71/140) | 0.933 | 1.40 | [-4.00, 6.51] |

Shifts in the Fed's tone, as scored by the LLM, did not predict the 2-year yield's move on
the next trading day, and did not line up with the same-day move either: both correlations
are about 0.05 and the hit rate is a coin flip. The likely reason is that markets react to
how a statement compares with what they expected, which a tone score alone does not capture;
the one place tone does show up is in the shape of the curve (see above). Subperiods and
every meeting are in [reports/backtest.md](reports/backtest.md).

## Limitations

- **Look-ahead bias:** the LLM may know what happened after a statement from its training
  data. The date is withheld and the prompt forbids hindsight, but this cannot be removed
  entirely.
- **Daily data only:** the 2-year yield is one close per day, so reactions within the day
  are invisible.
- **LLM judgment is not ground truth:** the score is one model's reading of the text. The
  checks show it is consistent, not that it is correct.
- **Revised data:** FRED history is the latest vintage, not what was known at the time.
- **Estimated Taylor rule:** months with rates near zero are left out, and the Bernanke and
  Yellen samples are too short to trust on their own.

## Project structure

```
backend/marketpulse/
  __main__.py        command line: ingest, score, backtest, taylor, taylor-estimate, curve,
                     baseline, alerts, update
  config.py, db.py, models.py
  ingest/fred.py     FRED client          ingest/fomc.py    statement scraper
  analysis/llm.py    LLM providers        analysis/tone.py  tone scoring and checks
  analysis/backtest.py, analysis/report.py, analysis/taylor.py
  analysis/stats.py  Newey-West, permutation test, Holm (hand-written, checked against statsmodels)
  analysis/curve_pca.py, analysis/dictionary.py, analysis/taylor_estimate.py
  alerts/curve.py    2s10s detection      alerts/notify.py  console, SMTP, Resend
  api/               FastAPI app and one route file per page
backend/tests/       unit, API and integration tests with saved fixtures
frontend/app/        Next.js pages: /, /tone, /backtest, /taylor, /curve, /alerts
docs/                PROGRESS, DECISIONS, METHODOLOGY, INTERVIEW_NOTES
ops/                 launchd job
```

## Running the tests

Tests never call FRED, the Fed website or an LLM; they use saved pages, saved JSON and a
fake LLM.

```bash
make test
```

```bash
make lint
```

The Postgres integration test runs when `TEST_DATABASE_URL` points at a Postgres server
(CI does this automatically); otherwise it is skipped.
