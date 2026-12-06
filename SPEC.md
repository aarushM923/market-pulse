# Market Pulse: build specification

Market Pulse is a personal web app that tracks the Federal Reserve and interest rates to guide my investing. It pulls macro data from FRED, scores the tone of every Fed statement since 2000 with an LLM, tests whether tone shifts predict moves in the 2-year Treasury yield, compares the Fed's rate with the Taylor rule, and alerts me when the yield curve moves sharply.

This file is the complete brief. Claude Code should be able to build the whole project from it, stopping only at the human gates listed in section 1.

---

## 0. Instructions for Claude Code

Read this whole file before writing any code. Then:

1. Create `CLAUDE.md` in the repo root with the rules in section 0.1, and `docs/PROGRESS.md` (a running log of what is done, what is next, and open questions).
2. Work through the phases in section 9 in order. Do not start a phase until the previous phase's acceptance checks pass.
3. At the end of every phase: run the full test suite, update `docs/PROGRESS.md`, commit, push, and write me a short summary of what was built and how to see it.
4. Keep going without asking unless you hit a human gate (section 1) or a decision this spec does not cover. When something is ambiguous, pick the option that keeps the resume claims in section 2 true, write the decision in `docs/DECISIONS.md` with one line of reasoning, and continue.
5. If a step fails three times in a row, stop, write what you tried in `docs/PROGRESS.md`, and ask me.

### 0.1 Rules for CLAUDE.md

- Python 3.11 for the backend, TypeScript for the frontend. Type hints everywhere.
- Every calculation has a unit test with a hand-checked expected value.
- Tests never call the real FRED API, the Fed website, or an LLM. Use saved fixtures and fakes. Live calls happen only in scripts I run on purpose.
- Secrets live only in `.env`, which is in `.gitignore`. Commit `.env.example` with every variable name and no values.
- Small commits with plain English messages, for example "Add FRED client with retry and caching". No emoji, no symbols for decoration.
- Never add Co-Authored-By lines, "Generated with Claude Code", or any mention of Claude in commits or pull requests.
- Ask before anything that costs money beyond the LLM scoring budget in section 12, and before deleting files.
- I am new to Python and the terminal. Before running a command, say in one line what it does. Comment any code that is not obvious. I need to explain every part of this project in a Citadel interview.

---

## 1. Human gates (Claude Code must stop and ask me)

| Gate | When | What I do |
| --- | --- | --- |
| H1. API keys | Start of Phase 1 | Put `FRED_API_KEY` and `OPENAI_API_KEY` (or `ANTHROPIC_API_KEY`) in `.env` |
| H2. Postgres running | Start of Phase 1 | Install Docker Desktop if `docker` is missing, or approve the Homebrew fallback |
| H3. LLM spend | Before scoring all statements in Phase 3 | Approve the cost estimate printed by the dry run |
| H4. Email | Start of Phase 6 | Choose Gmail app password or Resend, put credentials in `.env` |
| H5. Spot check | End of Phase 3 | Read 5 scored statements and confirm the scores look right |

Everything else Claude Code does on its own.

---

## 2. What this must make true (acceptance targets)

My resume says these five things. The project is done only when each is literally true and visible in the app and the README.

| # | Resume bullet | Proof required |
| --- | --- | --- |
| R1 | Building a web app to guide my personal investing by tracking interest rates, inflation, and jobs data from FRED | Dashboard page shows live charts of rates, inflation and jobs series, refreshed by one command |
| R2 | Uses an LLM to rate whether each Fed statement leans toward raising or cutting rates, and charts that tone over time | Every FOMC statement from 2000 to today has a stored score from -1 to +1 with a reason; a tone-over-time chart exists |
| R3 | Tested whether a shift in the Fed's tone predicts the next day's move in 2-year Treasury yields across 200+ meetings | Backtest page and `reports/backtest.md` show n of at least 200 meetings, correlation, hit rate, p-values, and a scatter plot |
| R4 | Compares the Fed's actual rate to the Taylor rule, a standard formula for where rates should be given inflation and jobs | Taylor rule page charts the rule against the actual rate, monthly, 2000 to today |
| R5 | Sends an alert when the gap between 2-year and 10-year Treasury yields moves more than 10 basis points in a day | Alert job flags those days, shows them on the dashboard, and sends an email; a test proves the threshold logic |

### 2.1 Quant extensions (added 2026-12-05)

Four extra analyses that deepen R2, R3 and R4. They are not resume bullets. They are **pre-registered**: every test, sample, threshold and word list below was written down on 2026-12-05, before the backtest or tone scoring had run on real data (`reports/` was empty and no live LLM call had been made). Do not change them after seeing results. If a change is unavoidable, log it in `docs/DECISIONS.md` as a post-registration change and report both the original and the changed version.

| # | Extension | Proof required |
| --- | --- | --- |
| Q1 | Robust backtest statistics (8.2.1) | Backtest page and `reports/backtest.md` show Newey-West p-values, permutation p-values, Holm-adjusted p-values and the out-of-sample result |
| Q2 | Yield-curve factors with PCA (8.5) | Curve page shows the loadings, explained variance and factor history; `reports/curve_pca.md` shows the tone-shift tests on level, slope and curvature |
| Q3 | Dictionary baseline for tone (8.6) | Every statement has a dictionary score; `reports/tone_baseline.md` reports every pre-registered comparison with the LLM score |
| Q4 | Estimated Taylor rule (8.7) | Taylor page and `reports/taylor_estimate.md` show the estimated rule beside the 1993 rule and the actual rate, the rolling coefficients, and a per-chair table |

---

## 3. Goals and non-goals

**Goals**
- Correct numbers first. Every derived number traces back to a raw source row.
- Runs on my MacBook with one command to start and one command to update data.
- Clean enough code and README that a reviewer can read it in ten minutes.

**Non-goals**
- No user accounts, no deployment to the cloud, no mobile app.
- No trading signals or buy/sell recommendations. This is a research and tracking tool.
- No intraday data. Daily and monthly series only.

---

## 4. Architecture

```
                 +------------------+         +---------------------+
   FRED API ---> |  ingest/fred.py  | ---+    |  federalreserve.gov |
                 +------------------+    |    +----------+----------+
                                         |               |
                                         v               v
                               +-------------------+  +-------------------+
                               |   PostgreSQL      |  | ingest/fomc.py    |
                               |  (series, obs,    |<-| scrape, clean,    |
                               |   statements,     |  | store raw + text  |
                               |   tone, alerts)   |  +-------------------+
                               +---------+---------+
                                         ^       \
         analysis/tone.py (LLM) ---------+        \
         analysis/backtest.py  ------------------- reads
         analysis/taylor.py    -------------------/
         alerts/curve.py       ------------------/
                                         |
                               +---------v---------+       +------------------+
                               |  FastAPI (api/)   | <---> | Next.js frontend |
                               |  JSON endpoints   |       | 5 pages + charts |
                               +-------------------+       +------------------+
```

- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2.x, Alembic migrations, httpx, pandas, numpy, scipy, BeautifulSoup4, pydantic v2, pytest, respx (HTTP mocking), ruff, mypy. statsmodels as a test-only dependency, used to cross-check the hand-written statistics in 8.8.
- **Database:** PostgreSQL 16 in Docker Compose. Fallback if Docker is unavailable: Homebrew `postgresql@16` (ask me first, gate H2).
- **Frontend:** Next.js (App Router) with TypeScript, Recharts for charts, Tailwind for styling.
- **LLM:** one provider behind an interface (`analysis/llm.py`). Default OpenAI `gpt-4o-mini` class model or Anthropic Haiku class model, whichever key is present. Temperature 0. Structured JSON output.
- **Scheduling:** a CLI command (`python -m marketpulse update`) that runs ingest, scoring of new statements, and alerts. Optional macOS `launchd` file in `ops/` to run it every weekday at 6:00 pm ET. No always-on server needed.

---

## 5. Repository layout

```
market-pulse/
  CLAUDE.md
  README.md
  SPEC.md                    # this file
  Makefile                   # make dev, make update, make test, make lint
  docker-compose.yml         # postgres
  .env.example
  backend/
    pyproject.toml
    alembic/                 # migrations
    marketpulse/
      __main__.py            # CLI: update, ingest, score, backtest, taylor, alerts
      config.py              # settings from .env via pydantic-settings
      db.py                  # engine, session
      models.py              # SQLAlchemy tables (section 6)
      ingest/
        fred.py              # FRED client
        fomc.py              # statement discovery, download, cleaning
      analysis/
        llm.py               # provider interface + OpenAI/Anthropic implementations + FakeLLM
        tone.py              # scoring prompt, validation, storage
        backtest.py
        taylor.py
        stats.py             # OLS, Newey-West, permutation test, Holm (8.8)
        curve_pca.py         # yield-curve factors (8.5)
        dictionary.py        # word-count tone baseline (8.6)
        taylor_estimate.py   # estimated Taylor rule (8.7)
      alerts/
        curve.py             # 2s10s detection
        notify.py            # email senders (SMTP, Resend, console)
      api/
        main.py              # FastAPI app
        routes/              # dashboard, tone, backtest, taylor, alerts
    tests/
      fixtures/              # saved FRED JSON, saved Fed HTML pages from several eras
      unit/
      integration/
  frontend/
    app/                     # pages: /, /tone, /backtest, /taylor, /alerts, /curve
    components/
    lib/api.ts
  reports/
    backtest.md              # generated
    curve_pca.md             # generated (8.5)
    tone_baseline.md         # generated (8.6)
    taylor_estimate.md       # generated (8.7)
  docs/
    PROGRESS.md
    DECISIONS.md
    METHODOLOGY.md           # plain-English explanation of every calculation
  ops/
    com.marketpulse.update.plist
  .github/workflows/ci.yml
```

---

## 6. Data model

All timestamps stored in UTC; display in America/New_York.

**series**: `id` (text, FRED series id, primary key), `title`, `units`, `frequency` (D, W, M, Q), `last_fetched_at`.

**observations**: `series_id` (fk), `date` (date), `value` (numeric, nullable; FRED uses "." for missing), `fetched_at`. Primary key (`series_id`, `date`). Upserts overwrite revised values and keep `fetched_at` current.

**fomc_statements**: `id` (serial), `meeting_date` (date, unique), `release_datetime` (timestamptz, nullable when unknown), `is_scheduled` (bool), `url`, `raw_html` (text), `clean_text` (text), `text_sha256`, `scraped_at`.

**tone_scores**: `id`, `statement_id` (fk), `model`, `prompt_version` (text), `score` (numeric between -1 and 1), `confidence` (numeric 0 to 1), `reason` (text), `rate_decision` (text: hike, cut, hold, other), `raw_response` (jsonb), `created_at`. Unique (`statement_id`, `model`, `prompt_version`, `run_index`). `run_index` lets the stability check score the same statement more than once.

**backtest_results**: `id`, `run_at`, `params` (jsonb), `metrics` (jsonb), `rows` (jsonb, the per-meeting table used).

**taylor_monthly**: `month` (date, first of month, primary key), `core_pce_yoy`, `unemployment`, `u_star`, `taylor_rate`, `actual_rate`, `gap` (actual minus Taylor).

**curve_alerts**: `date` (primary key), `spread_bps`, `change_bps`, `kind` (big_move, inversion, uninversion), `notified_at` (nullable), `channel`.

Tables for the quant extensions (section 2.1):

**curve_pca_runs**: `id`, `run_at`, `params` (jsonb), `loadings` (jsonb), `explained_variance` (jsonb), `metrics` (jsonb, including the event tests).

**curve_factors**: `date` (primary key), `pca_run_id` (fk), `level`, `slope`, `curvature` (daily factor scores in bps).

**dictionary_scores**: `statement_id` (fk), `dict_version`, `hawkish_count`, `dovish_count`, `score` (numeric between -1 and 1), `matched_terms` (jsonb). Unique (`statement_id`, `dict_version`).

**taylor_estimates**: `id`, `run_at`, `sample` (text: full, ex_zlb, greenspan, bernanke, yellen, powell, rolling), `window_end` (date, nullable; set only for rolling rows), `params` (jsonb), `coefficients` (jsonb, estimates with standard errors), `metrics` (jsonb, including n).

---

## 7. Data sources

### 7.1 FRED series

| Series | Meaning | Frequency | Used for |
| --- | --- | --- | --- |
| DGS2 | 2-year Treasury yield, % | Daily | Dashboard, backtest |
| DGS10 | 10-year Treasury yield, % | Daily | Dashboard |
| T10Y2Y | 10-year minus 2-year spread, % | Daily | Alerts, dashboard |
| DFF | Effective fed funds rate, % | Daily | Dashboard, Taylor actual rate |
| DFEDTARU, DFEDTARL | Fed funds target range upper and lower, % (from Dec 2008) | Daily | Dashboard band |
| CPIAUCSL | CPI, index | Monthly | Dashboard (shown as year-over-year %) |
| PCEPILFE | Core PCE price index | Monthly | Taylor rule inflation, dashboard |
| UNRATE | Unemployment rate, % | Monthly | Taylor rule, dashboard |
| PAYEMS | Nonfarm payrolls, thousands | Monthly | Dashboard (monthly change) |
| NROU | CBO natural rate of unemployment, % | Quarterly | Taylor rule u* |
| DGS3MO, DGS6MO, DGS1, DGS3, DGS5, DGS7, DGS20 | Treasury yields at 3 and 6 months and 1, 3, 5, 7 and 20 years, % | Daily | Curve PCA (8.5), together with DGS2 and DGS10 |
| DFEDTAR | Fed funds target rate, % (until Dec 15 2008) | Daily | Actual rate decision for the baseline comparison (8.6) |

The curve PCA leaves out DGS1MO (starts July 2001) and DGS30 (not published from February 2002 to February 2006), so all nine maturities it uses cover 2000 onward.

**FRED client requirements**
- Endpoint `https://api.stlouisfed.org/fred/series/observations` with `file_type=json`, plus `/fred/series` for metadata.
- Pull full history from 1999-01-01 on first run, then incremental from the last stored date minus 60 days (to catch revisions).
- Treat value "." as missing (store NULL).
- Respect FRED's limit of 120 requests per minute: at most 2 requests per second, retry on 429 and 5xx with exponential backoff (3 tries).
- Never log the API key. Redact it in any error message.

### 7.2 FOMC statements

Source: the Federal Reserve Board website. Statement URLs changed format over the years, so the scraper must discover them instead of guessing.

- Build a meeting manifest from the FOMC calendar pages: the current calendar page (`/monetarypolicy/fomccalendars.htm`) and the historical year pages (`/monetarypolicy/fomchistorical<YEAR>.htm`) for 2000 onward. For each meeting, find the link to the policy statement.
- Older statements live under `/boarddocs/press/monetary/<YEAR>/<DATE>/` and newer ones under `/newsevents/pressreleases/monetary<YYYYMMDD>a.htm`. Handle both.
- Include unscheduled meetings and conference-call actions that produced a statement (for example Jan 3 2001, Sep 17 2001, Jan 22 2008, Oct 8 2008, Mar 3 2020, Mar 15 2020). Mark them `is_scheduled = false`.
- Save the raw HTML, then extract the statement body only. Strip navigation, the "For release at" header, voting lists ("Voting for the FOMC monetary policy action were..."), and "Implementation Note" sections.
- Cache every downloaded page under `data/cache/fomc/` so reruns never hit the site twice. Send a descriptive User-Agent with my email from `.env`, and wait at least 1 second between requests.
- Save at least one fixture page from each era (2000 to 2005, 2006 to 2010, 2011 to 2019, 2020 to now) under `tests/fixtures/fomc/` and test the parser on each.
- Validation after scraping: at least 8 scheduled statements per full year from 2000 to the last full year, no duplicate dates, no empty `clean_text`, and every statement text contains words like "Committee" and "federal funds". Print a table of counts per year. If the total from 2000 to today is under 200, stop and report.

---

## 8. Analysis specifications

### 8.1 Fed tone scoring (R2)

**Prompt** (store as `PROMPT_V1` in `analysis/tone.py`; bump the version string whenever the text changes):

> You are a monetary policy analyst. Read this FOMC statement and judge only from its text which direction it leans on the federal funds rate. Score from -1.0 (strongly leans toward cutting or keeping policy very loose) through 0.0 (balanced) to +1.0 (strongly leans toward raising or keeping policy very tight). Consider the rate decision itself, guidance about future moves, and how the Committee describes inflation and employment risks. Do not use any knowledge of what happened after this statement. Return JSON with fields: score (number), confidence (number 0 to 1), rate_decision (one of hike, cut, hold, other), reason (one sentence, under 30 words, quoting or paraphrasing the statement).

- Send the statement date only as metadata for my records, not in the prompt, to reduce look-ahead bias.
- Validate the JSON with pydantic. Clamp nothing silently: if the score is outside [-1, 1] or the JSON is invalid, retry once with the validation error appended, then mark the statement as failed and continue.
- Scoring is idempotent: skip statements that already have a score for this model and prompt version.
- **Dry run first (gate H3):** count statements and tokens, print the estimated cost, and wait for my approval before the full run.
- **Stability check:** score a random 25 statements three times each (`run_index` 0, 1, 2). Report the mean absolute difference between runs. Target under 0.1. If above, tighten the prompt and rescore.
- **Sanity anchors** (unit tests with recorded LLM responses, plus a live check script): Dec 16 2008 (cut to the 0 to 0.25% range) must score below -0.5; Jun 15 2022 (75 basis point hike) must score above +0.5; at least one long hold during 2011 to 2015 with calendar guidance must score below 0.
- Agreement check: the sign of the score should match `rate_decision` for hikes and cuts in at least 90% of cases. Report the percentage.

**Tone shift** for meeting k is defined as:

$$
\Delta \text{tone}_k = \text{tone}_k - \text{tone}_{k-1}
$$

where k minus 1 is the previous statement in date order (scheduled or not).

### 8.2 Backtest (R3)

Question: does the change in Fed tone predict the 2-year yield's move on the next trading day?

Definitions, using daily DGS2 closes in percent, converted to basis points (1% = 100 bps):

- Event day t is the statement's release date. Statements come out in the afternoon, before the DGS2 close, so the close on day t already reflects the statement.
- **Same-day reaction:** close on t minus close on the previous trading day.
- **Next-day move (primary, matches the resume):** close on the next trading day after t minus close on t.

$$
\Delta y^{\text{next}}_k = 100 \times \left( y_{t+1} - y_t \right)
$$

Skip a meeting when either close is missing, and log which ones were skipped. Use FRED's own calendar of available DGS2 dates to find the next trading day, so holidays are handled automatically.

**Metrics (decided in advance, do not add more after seeing results):**
1. n, the number of meetings used. Must be at least 200.
2. Pearson correlation between tone shift and next-day move, with a two-sided p-value.
3. Spearman rank correlation with p-value.
4. Hit rate: share of meetings with a nonzero tone shift where the sign of the tone shift matches the sign of the next-day move. Binomial test against 50%.
5. OLS slope of next-day move on tone shift, with a 95% confidence interval from 2,000 bootstrap resamples (fixed seed 42).
6. The same five numbers for the same-day reaction, as a comparison.
7. Subperiods: 2000 to 2008, 2009 to 2019, 2020 to today.

**Output:** a scatter plot (tone shift on x, next-day move in bps on y, fitted line), a table of every meeting used, and `reports/backtest.md` with the numbers and a plain-English paragraph of what they mean. Report the result honestly whatever it is. A near-zero next-day correlation is a real finding (markets price the statement the same day) and must be written up as such, not hidden.

#### 8.2.1 Robustness tests (Q1, pre-registered 2026-12-05)

These are added to the metrics above before any real-data run. Unless stated otherwise, compute each one for both the next-day move and the same-day reaction, on the full sample and each subperiod.

1. **Newey-West standard error for the OLS slope.** The usual standard error assumes each meeting is independent. Fed tone is sticky from one meeting to the next, so allow for that. Use a Bartlett kernel with lag L = floor(4 (n/100)^(2/9)), which gives L = 4 for any n from 100 to 272. No small-sample adjustment. Report the slope, its Newey-West standard error, the t-statistic and a two-sided p-value from the normal distribution. With regressors X (intercept and tone shift) and residuals e:

$$
\hat V = (X^\top X)^{-1}\Big[\Gamma_0 + \sum_{l=1}^{L}\Big(1-\tfrac{l}{L+1}\Big)(\Gamma_l + \Gamma_l^\top)\Big](X^\top X)^{-1}, \qquad \Gamma_l = \sum_{t=l+1}^{n} e_t e_{t-l}\, x_t x_{t-l}^\top
$$

2. **Permutation test for the Pearson correlation.** Shuffle the tone shifts 10,000 times (seed 42), keeping the yield moves fixed, and recompute r each time. Two-sided p = (1 + number of shuffles with |r| at least |r observed|) / (1 + 10,000).

3. **Holm-Bonferroni correction over a fixed family of 8 tests:** the Pearson p-value for {next-day, same-day} times {full sample, 2000 to 2008, 2009 to 2019, 2020 to today}. Sort the p-values from smallest to largest, p(1) to p(m), and set adjusted p(i) = max over j up to i of min(1, (m minus j plus 1) times p(j)). Report raw and adjusted p-values side by side. Call a result significant only if its adjusted p-value is below 0.05.

4. **Out-of-sample test (next-day move only).** Fit the OLS intercept a and slope b on meetings released 2000-01-01 to 2014-12-31. Predict every meeting from 2015-01-01 to today with those fixed values: predicted move = a + b times tone shift. The split date is fixed here and must not be tuned. Report:
   - Out-of-sample R squared against the training-period mean (Campbell and Thompson, 2008). Positive means tone beat simply guessing the historical average move:

$$
R^2_{\text{OOS}} = 1 - \frac{\sum_k (y_k - \hat y_k)^2}{\sum_k (y_k - \bar y_{\text{train}})^2}
$$

   - Out-of-sample hit rate: how often the sign of the predicted move matches the sign of the actual move, leaving out 0 bps moves as metric 4 does, with a binomial test against 50%.

### 8.3 Taylor rule (R4)

Monthly, from 2000 to the latest month with data:

- Inflation: core PCE year-over-year percent change, computed from PCEPILFE as 100 times (index this month divided by index 12 months earlier, minus 1).
- Unemployment u: UNRATE.
- Natural rate u*: NROU, quarterly, assigned to each month of its quarter. If the latest quarters are missing, carry the last value forward and flag it.
- Neutral real rate r* = 2, inflation target = 2 (the 1993 Taylor rule).
- Output gap from the unemployment gap with Okun's law, gap = 2 (u* minus u).

$$
i = r^{*} + \pi + 0.5\,(\pi - 2) + 0.5 \cdot 2\,(u^{*} - u)
$$

- Actual rate: monthly average of DFF.
- Do not floor the rule at zero. Show negative values; that is part of the story in 2009 and 2020.
- Unit tests: hand-computed examples, for instance pi = 2, u = u* gives i = 4.0; pi = 5, u = 3.5, u* = 4.5 gives i = 2 + 5 + 1.5 + 1.0 = 9.5.
- Expected shape to sanity check: the rule sits far above the actual rate in 2021 to 2022, and well below zero in 2009 and spring 2020.

### 8.4 Curve alerts (R5)

- Use T10Y2Y (percent). Convert to bps. Daily change = today minus the previous available day.
- Flag `big_move` when the absolute daily change is greater than 10 bps (strictly greater; 10.0 exactly does not alert).
- Flag `inversion` when the spread goes from at or above 0 to below 0, and `uninversion` for the reverse. A day can carry more than one flag; store one row per date with the flags combined in `kind`.
- Backfill all history from 2000 so past alerts show on the dashboard chart as markers.
- On each `update`, send an email only for new alert dates that have not been notified. Never send more than 3 emails per run (protects against a bad backfill spamming me).
- Notifier interface with three implementations: console (default in development and tests), SMTP (Gmail app password), Resend API. `ALERT_CHANNEL` in `.env` picks one. A `--dry-run` flag prints instead of sending.
- Email subject example: "Market Pulse: 2s10s moved +12.4 bps on 2026-12-03". Body: the spread, the change, the 2-year and 10-year levels, and a link to the local dashboard.

### 8.5 Yield-curve factors (Q2, pre-registered 2026-12-05)

Question: does Fed tone move the whole curve (level), the gap between short and long rates (slope), or the middle against the ends (curvature)?

- **Data:** daily closes of nine maturities from 2000-01-01: DGS3MO, DGS6MO, DGS1, DGS2, DGS3, DGS5, DGS7, DGS10, DGS20. Use only days where all nine have a value; these days form the curve calendar. Daily changes in bps between consecutive curve-calendar days.
- **PCA:** take the covariance matrix (not the correlation matrix; all inputs are already in bps) of the daily changes over the full sample. Eigen-decompose it with `numpy.linalg.eigh`, sort by eigenvalue from largest to smallest, and keep the first three eigenvectors as loadings.
- **Sign convention** (an eigenvector's sign is arbitrary, so fix it to keep charts stable): level loadings sum to a positive number; the slope loading on 20 years is greater than on 3 months; the curvature loading on 5 years is greater than the average of its 3-month and 20-year loadings. Flip any vector that breaks its rule.
- **Factor scores:** score on day t = loadings times (change vector on day t minus the mean change vector). The history chart shows the running sum of loadings times the raw daily changes (the scores plus their average), so it shows where each factor has taken the curve; the de-meaned scores alone always sum to zero. (Display change made 2026-12-05 after a demo run on made-up data; the event tests are unaffected, since adding a constant to every score changes no correlation or slope.)
- **Explained variance:** report each factor's share of total variance. Sanity expectation: the first factor explains about 70 to 85% and the first three together more than 90%. If the first three explain less than 90%, stop and check the data before going on.
- **Look-ahead note:** full-sample loadings use data from after each meeting. That is acceptable because PCA here describes how the curve moves; it does not forecast. As a check, also fit on 2000 to 2014 only and report the cosine similarity between those loadings and the full-sample loadings for each factor (expected above 0.9). Write this up in METHODOLOGY.
- **Event tests:** for each factor (level, slope, curvature) and each window (same-day = score on day t; next-day = score on the next curve-calendar day after t), with t and the tone shift defined as in 8.2: n, Pearson r with p-value, and OLS slope with Newey-West p-value (8.2.1, item 1). Skip and log meetings whose day t is not on the curve calendar. Apply the Holm correction over this family of 6 tests (separate from the family in 8.2.1).
- **Output:** `reports/curve_pca.md` and a Curve page (`/curve`): loadings by maturity, explained-variance bars, factor history, and the event-test table with raw and Holm-adjusted p-values.

### 8.6 Dictionary baseline for tone (Q3, pre-registered 2026-12-05)

Question: does the LLM add anything beyond counting hawkish and dovish words?

- **Word lists** (`DICT_V1` in `analysis/dictionary.py`, fixed here and never edited after seeing scores). A `*` at the end of a word matches any ending, so `weak*` matches weak, weaker, weakness and weakened.
  - Hawkish: `tighten*`, `firming`, `raise its target`, `raise the target range`, `increase the target range`, `ongoing increases`, `further increases`, `additional increases`, `inflation pressures`, `inflationary pressures`, `upside risks`, `elevated inflation`, `inflation remains elevated`, `accommodation can be removed`, `reduc* its holdings`
  - Dovish: `ease`, `eased`, `easing`, `lower its target`, `lower the target range`, `reduce its target`, `downside risks`, `weak*`, `slack`, `subdued`, `deteriorat*`, `highly accommodative`, `exceptionally low`, `extended period`, `considerable time`, `patient`, `running below`
- **Matching:** lowercase `clean_text`, then count non-overlapping whole-word matches of each phrase (regex word boundaries, `*` becomes `\w*`). Store which terms matched.
- **Score** = (H minus D) / (H plus D), where H and D are the hawkish and dovish counts. Score is 0 when H plus D is 0. This gives the same -1 to +1 scale as the LLM score. Example: H = 3, D = 1 gives 0.5.
- **Actual rate decision** (ground truth that does not come from the LLM): compare the fed funds target on the first FRED date after the release date with the target on the last FRED date before it, where the target is DFEDTAR before 2008-12-16 and DFEDTARU from then on. Higher is a hike, lower is a cut, equal is a hold.
- **Pre-registered comparisons** (LLM score = prompt v1, `run_index` 0):
  1. Coverage: share of statements with H plus D greater than 0.
  2. Spearman correlation between the dictionary score and the LLM score, with p-value.
  3. Sign agreement with the actual decision on hikes and cuts, for the dictionary score and the LLM score, each with its count of meetings.
  4. Prediction: rerun the full-sample Pearson correlation from 8.2 (next-day and same-day) with the dictionary tone shift in place of the LLM tone shift. Report r for the LLM, r for the dictionary, and the difference (LLM minus dictionary) with a 95% confidence interval from 2,000 paired bootstrap resamples of meetings (seed 42). If the interval contains 0, write that the LLM did not beat the dictionary.
- **Output:** `reports/tone_baseline.md`. The Tone page shows the dictionary score as a second line that can be switched on, and the matched terms beside the statement text.
- **Cost:** none. No LLM calls.

### 8.7 Estimated Taylor rule (Q4, pre-registered 2026-12-05)

Question: how did the Fed actually respond to inflation and unemployment, and did that change across chairs?

- **Model** (monthly, with interest-rate smoothing, because the Fed moves gradually toward its target):

$$
i_t = \rho\, i_{t-1} + (1-\rho)\big(\alpha + \beta\, \pi_t + \gamma\, x_t\big) + \varepsilon_t
$$

  where i is the monthly average of DFF, pi is core PCE year-over-year (8.3), and x is the output gap 2(u* minus u) (8.3). The inputs are the same as the 1993 rule's, so beta compares directly with 1.5 and gamma with 0.5. Beta above 1 is the "Taylor principle": real rates rise when inflation rises.
- **Estimation:** OLS on the linear form i_t = c + rho i_{t-1} + b_pi pi_t + b_x x_t + e_t. Then alpha = c / (1 minus rho), beta = b_pi / (1 minus rho) and gamma = b_x / (1 minus rho). Example: rho = 0.8 and b_pi = 0.3 give beta = 1.5. Standard errors: Newey-West (8.2.1, item 1, with n counted in months) for c, rho, b_pi and b_x; delta method for alpha, beta and gamma. For beta, the gradient with respect to (rho, b_pi) is (b_pi / (1 minus rho) squared, 1 / (1 minus rho)). If the estimated rho is 1 or more, the long-run coefficients are undefined: report "undefined", never a number.
- **Zero lower bound:** when the rate is stuck near zero it cannot fall further, so OLS on those months would understate how much the Fed wanted to cut. The primary sample therefore drops months where i_t is below 0.25. The lagged rate i_{t-1} is kept even when the previous month was near zero.
- **Samples (fixed here):**
  - `full`: every month from 2000-02 (the first month with a lag) to the latest month.
  - `ex_zlb` (primary): the full sample without near-zero months.
  - By chair, without near-zero months: Greenspan to 2006-01, Bernanke 2006-02 to 2014-01, Yellen 2014-02 to 2018-01, Powell 2018-02 onward. Report n for each, and label any sample with fewer than 36 months "too few months to trust". Bernanke and Yellen will likely get that label, because most of their terms were near zero; say so plainly.
  - Rolling: 120-month windows ending each month, without near-zero months, estimated only when a window has at least 60 usable months.
- **Sanity expectation** (not a pass or fail): rho between 0.8 and 1.
- **Limitations for METHODOLOGY:** the data is revised, not what the Fed saw at the time (Orphanides, 2001); near-zero months are censored; the rolling windows overlap, so neighboring estimates are not independent.
- **Output:** `reports/taylor_estimate.md`. The Taylor page adds the estimated rule's implied target (alpha + beta pi + gamma x, using the `ex_zlb` estimates) beside the 1993 rule and the actual rate, a chart of rolling beta, gamma and rho with bands of plus or minus two standard errors, and the per-chair table.

### 8.8 Implementation notes for the extensions

- Write OLS, Newey-West, the permutation test, Holm, PCA and the Taylor regression by hand with numpy and scipy, so every line can be explained in an interview. Shared pieces go in `analysis/stats.py`.
- Each one gets a unit test with a hand-checked expected value. In addition, cross-check against statsmodels (test-only dependency) on random data with seed 42: Newey-West against `OLS(...).fit(cov_type="HAC", cov_kwds={"maxlags": L, "use_correction": False})`, and Holm against `multipletests(method="holm")`. Cross-check PCA against `numpy.linalg.svd`.
- Hand-checked examples to include: the covariance matrix [[4, 2], [2, 4]] has eigenvalues 6 and 2 (75% and 25% explained) with first eigenvector (1, 1) / sqrt 2; Holm on p = (0.01, 0.04, 0.03) gives (0.03, 0.06, 0.06); dictionary score with H = 3, D = 1 is 0.5; beta = 0.3 / (1 minus 0.8) = 1.5.
- Synthetic recovery tests: a curve where every maturity moves by the same amount gives a first factor that explains 100% with equal loadings; Taylor data generated with rho = 0.85, alpha = 1, beta = 1.5, gamma = 0.5 and noise SD 0.05 (2,000 months, seed 42) is recovered within 0.1 on each coefficient.
- Seed 42 everywhere. No new costs: free FRED data only, and no LLM calls.

---

## 9. Build phases

Each phase ends with: tests green, lint and type checks clean, `docs/PROGRESS.md` updated, commit and push.

### Phase 0: scaffold
- Repo layout from section 5, `CLAUDE.md`, `.env.example`, `Makefile`, Docker Compose for Postgres, Alembic set up, empty FastAPI app with `/health`, Next.js app with a nav bar for the five pages, GitHub Actions CI running backend tests, ruff, mypy, and the frontend build.
- **Accept when:** `make dev` starts Postgres, the API and the frontend; `/health` returns ok; CI is green on GitHub.

### Phase 1: FRED ingest and dashboard (R1). Gates H1, H2.
- FRED client, `observations` upserts, `python -m marketpulse ingest fred`.
- API endpoints returning series data with optional date range.
- Dashboard page: 2-year and 10-year yields with the fed funds rate and target band; CPI and core PCE year-over-year; unemployment; monthly payroll change; the 2s10s spread. Date range selector (1Y, 5Y, Max). Latest value and date shown on every chart.
- **Accept when:** charts show real data through the latest FRED date; rerunning ingest adds no duplicates; tests cover parsing ".", retries, and incremental fetch.

### Phase 2: FOMC statements
- Manifest discovery, download with cache, cleaning, storage, validation report from 7.2.
- **Accept when:** at least 200 statements from 2000 to today, counts per year printed and saved to `docs/PROGRESS.md`, parser tests pass on every era fixture.

### Phase 3: tone scoring (R2). Gates H3, H5.
- LLM interface, FakeLLM for tests, prompt v1, dry-run cost estimate, full scoring, stability check, sanity anchors, sign agreement check.
- Tone page: tone over time as a line with markers colored by rate decision; click a point to read the reason and the statement text; table view with search.
- **Accept when:** every statement has a score; stability and agreement numbers are recorded in `docs/METHODOLOGY.md`; I have approved the 5-statement spot check.

### Phase 4: backtest (R3)
- `analysis/backtest.py`, `python -m marketpulse backtest`, `reports/backtest.md`, backtest page with the scatter plot, metrics table, and per-meeting table.
- **Accept when:** n is at least 200; numbers in the report match the page; tests cover next-trading-day lookup across a holiday, missing data skips, and a synthetic dataset with a known correlation that the code recovers.

### Phase 5: Taylor rule (R4)
- `analysis/taylor.py`, table population, Taylor page with both lines and the gap shaded.
- **Accept when:** hand-computed tests pass; the 2021 to 2022 and 2009 shapes from 8.3 appear.

### Phase 6: alerts (R5). Gate H4.
- Detection, backfill, notifiers, `update` integration, alerts page listing every alert with filters, markers on the dashboard spread chart, `ops/` launchd file with install instructions in the README.
- **Accept when:** threshold tests cover 9.9, 10.0, 10.1 and negative moves; a forced test alert email reaches me; the 3-email cap is tested.

### Phase 7: robust backtest statistics (Q1)
- `analysis/stats.py` (OLS, Newey-West, permutation test, Holm), backtest extended with 8.2.1, results added to `reports/backtest.md` and the backtest page.
- **Accept when:** the hand-checked and statsmodels cross-check tests pass; the report and page show all four robustness results on real data, computed exactly as 8.2.1 says.

### Phase 8: yield-curve factors (Q2)
- Ingest the seven new maturities, `analysis/curve_pca.py`, `python -m marketpulse curve`, the two new tables, `reports/curve_pca.md`, Curve page.
- **Accept when:** the explained-variance sanity check from 8.5 passes; the 2000 to 2014 cosine similarities are reported; all 6 event tests appear with Holm-adjusted p-values.

### Phase 9: dictionary baseline (Q3)
- `analysis/dictionary.py`, ingest DFEDTAR, `python -m marketpulse baseline`, `reports/tone_baseline.md`, dictionary line and matched terms on the Tone page.
- **Accept when:** every statement has a dictionary score; the report has all four comparisons from 8.6.

### Phase 10: estimated Taylor rule (Q4)
- `analysis/taylor_estimate.py`, `python -m marketpulse taylor-estimate`, `reports/taylor_estimate.md`, the additions to the Taylor page.
- **Accept when:** the synthetic recovery test passes; the full, `ex_zlb`, per-chair and rolling estimates appear on the page and in the report.

### Phase 11: polish and proof
- README (section 14), `docs/METHODOLOGY.md`, screenshots of all six pages in `docs/img/`, a fresh-clone test: delete the database, follow the README from scratch, confirm everything rebuilds.
- **Accept when:** the final checklist in section 15 is fully ticked.

---

## 10. Testing strategy

- **Unit tests:** every formula (YoY change, bps conversion, tone shift, next-trading-day lookup, Taylor rule, alert thresholds, hit rate, bootstrap with fixed seed).
- **Extension tests:** Newey-West, permutation p-value, Holm, PCA and its sign convention, dictionary matching and score, Taylor coefficient transforms and delta method, each hand-checked, plus the statsmodels cross-checks and synthetic recovery tests in 8.8.
- **Parser tests:** saved FRED JSON and saved Fed HTML from four eras.
- **LLM tests:** FakeLLM returning canned JSON, including invalid JSON and out-of-range scores to test the retry path.
- **Integration tests:** a throwaway Postgres database (pytest fixture creates and drops it), running ingest, scoring with FakeLLM, backtest and alerts end to end on fixtures.
- **API tests:** FastAPI TestClient for every endpoint.
- **Frontend:** `next build` passes in CI; one Playwright smoke test that loads each page against the API with seeded data (optional if it slows CI past 5 minutes).
- **Coverage target:** 85% or higher for `backend/marketpulse/analysis` and `alerts`.
- CI must pass with no network access to FRED, the Fed site or LLM providers.

---

## 11. Risk register

| Risk | Likelihood | Impact | Detection | Mitigation |
| --- | --- | --- | --- | --- |
| Fed website layout differs by era and breaks the parser | High | High | Per-era fixture tests, validation counts per year | Discover links from calendar pages, cache raw HTML, parse with several strategies, fail loudly on empty text |
| Fewer than 200 statements found, so R3 is false | Low | High | Phase 2 validation | Include unscheduled statements; investigate missing years before Phase 3 |
| LLM look-ahead bias (the model knows what happened next) | Medium | Medium | Discussed in METHODOLOGY | Prompt forbids hindsight, date withheld from prompt, limitation written up honestly |
| LLM scores unstable between runs | Medium | Medium | Stability check | Temperature 0, structured output, tighter rubric, prompt versioning |
| LLM cost surprise | Low | Low | Dry-run estimate (gate H3) | Small model, idempotent scoring, hard cap in section 12 |
| Backtest overfitting or p-hacking | Medium | High | Metrics fixed in 8.2 before any run | No new metrics after seeing results; subperiods reported regardless |
| Off-by-one day errors in event alignment | Medium | High | Unit tests with known dates and holidays | Use DGS2's own date index for trading days |
| FRED revisions change history | Medium | Low | `fetched_at` stamps | 60-day lookback on incremental fetch; note vintage in METHODOLOGY |
| FRED rate limit or outage | Low | Medium | Retry logs | Backoff, 2 requests per second cap, cached last good data still served |
| Alert spam from a bad backfill | Medium | Medium | Cap test | Max 3 emails per run, notified_at tracking, dry-run flag |
| Secrets committed | Low | High | `.gitignore`, a pre-commit secret scan (detect-secrets or gitleaks) | `.env` only, key redaction in logs |
| Docker not installed | Medium | Low | Gate H2 | Homebrew Postgres fallback |
| Scope creep (trading signals, more data) | Medium | Medium | Phase acceptance | Non-goals in section 3; extras go to `docs/IDEAS.md`, not code |
| False positives from running many tests | Medium | High | Fixed test families in 8.2.1 and 8.5 | Holm correction; only adjusted p-values are called significant |
| Estimated Taylor rule biased by near-zero rates | High | Medium | Compare `full` with `ex_zlb` | `ex_zlb` is primary; both reported; limitation in METHODOLOGY |
| Too few months to estimate some chairs' rules | High | Low | n reported per sample | Label samples under 36 months; rolling windows need 60 months |
| PCA loadings use future data | Low | Low | 2000 to 2014 cosine similarity check | Used to describe, not forecast; written up in METHODOLOGY |

---

## 12. Cost controls

- FRED: free.
- LLM scoring: roughly 250 statements at 1,000 to 3,000 tokens each, plus 75 stability rescorings. With a small model this should cost well under $5. Hard cap: stop and ask if the estimate exceeds $10.
- Email: free tiers only.
- No paid hosting.
- The quant extensions (section 2.1) cost nothing: free FRED data and no LLM calls.

---

## 13. Security and privacy

- `.env` holds all keys; `.env.example` has names only.
- Pre-commit hook with a secret scanner; CI runs it too.
- Logs never print keys or full email credentials.
- The scraper identifies itself with a User-Agent and rate limits itself.
- The app binds to localhost only.

---

## 14. README requirements

1. One-paragraph summary in plain English, including that it is for my personal investing.
2. Screenshot of each page.
3. Setup in numbered steps for a Mac (Docker, keys, `make dev`, `make update`).
4. How each feature works, with the Taylor rule formula and the backtest definitions.
5. Backtest results table and a two to three sentence interpretation.
6. Results of the quant extensions (Q1 to Q4), a sentence or two each, stating that they were pre-registered.
7. Limitations: look-ahead bias, daily data only, LLM judgment is not ground truth, revised data and the zero lower bound in the estimated Taylor rule.
8. Project structure and how to run tests.

---

## 15. Final verification checklist

- [ ] Fresh clone plus README steps rebuild everything without help
- [ ] Dashboard shows current FRED data (R1)
- [ ] Every statement from 2000 to today has a tone score with a reason; tone chart renders (R2)
- [ ] Backtest report shows n of at least 200 and all metrics from 8.2 (R3)
- [ ] Taylor rule chart renders with the expected historical shape (R4)
- [ ] A real alert email has been received; the alerts page lists historical alerts (R5)
- [ ] Q1 to Q4 results appear on their pages and in `reports/`, computed exactly as pre-registered in 8.2.1 and 8.5 to 8.7 (or with post-registration changes logged in DECISIONS)
- [ ] CI is green; coverage targets met
- [ ] No secrets in git history (`gitleaks detect` clean)
- [ ] No commit mentions Claude or carries a Co-Authored-By line
- [ ] `docs/METHODOLOGY.md` explains every number in plain English

---

## 16. Interview prep (write answers into docs/INTERVIEW_NOTES.md at the end)

Claude Code should draft short answers I can study:
1. Why does the backtest use the next day instead of the same day, and what did each show?
2. What is look-ahead bias here and how did you limit it?
3. Walk through the Taylor rule. Why was it so far above the actual rate in 2022?
4. Why does a 2s10s inversion matter to investors?
5. How do you know the tone scores are reliable?
6. What is a Newey-West standard error, and why does this backtest need one?
7. Why correct for multiple testing, and how does the Holm method work?
8. What do the first three principal components of the yield curve mean, and which one did Fed tone move?
9. Did the LLM beat simple word counting? How do you know?
10. What does the estimated Taylor rule say about how the Fed's response changed across chairs, and why is it hard to estimate when rates are near zero?
11. What does "pre-registered" mean, and why does it matter here?
12. What would you change with more time?
