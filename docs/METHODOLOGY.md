# Methodology

Every number in Market Pulse, in plain English, with where it comes from in the code.

## 1. Data

**FRED series** (`backend/marketpulse/ingest/fred.py`). FRED is the St. Louis Fed's free
economic database. We store each value exactly as FRED publishes it, one row per series and
date. FRED writes "." when there is no value (for example July 4th for Treasury yields);
we store that as empty (NULL), never as zero. The first download takes everything from
1999-01-01. Later downloads start 60 days before the last stored date, because FRED revises
recent values (payrolls especially); revised values overwrite the old ones and `fetched_at`
records when we last saw each row. History in this app is therefore "latest vintage", not
what was known on each date.

| Series | What it is | Units |
| --- | --- | --- |
| DGS2, DGS10 | 2-year and 10-year Treasury yields (constant maturity) | percent |
| T10Y2Y | 10-year minus 2-year yield | percent |
| DFF | Effective federal funds rate | percent |
| DFEDTARU, DFEDTARL | Fed funds target range, upper and lower (from Dec 2008) | percent |
| CPIAUCSL | Consumer price index | index |
| PCEPILFE | Core PCE price index (excludes food and energy) | index |
| UNRATE | Unemployment rate | percent |
| PAYEMS | Nonfarm payroll employment | thousands |
| NROU | CBO estimate of the natural rate of unemployment | percent, quarterly |

**Derived dashboard numbers** (`backend/marketpulse/api/routes/dashboard.py`)
- Year-over-year inflation = 100 x (index this month / index 12 months earlier - 1).
  Example: 309.7 / 300.8 gives 2.96%.
- Monthly payroll change = this month's PAYEMS minus last month's, in thousands of jobs.
- Charts thin long daily histories to about 1,500 points for speed; the latest value is
  always kept and is computed before thinning.

**FOMC statements** (`backend/marketpulse/ingest/fomc.py`). Links are discovered from the
Fed's calendar pages (one per year since 2000, plus the current page), not guessed, because
the URL format changed three times. Each page is saved, then cut down to the statement body:
the release header, voting list, implementation note and trailing link lists are removed.
`meeting_date` is the release date. Validation requires 8 scheduled statements per full
year (7 in 2020, see DECISIONS), no duplicate dates, no empty text, the words "Committee"
and "federal funds" (four named exceptions), and at least 200 statements in total.
Result: 227 statements, 2000-02-02 to 2026-10-28.

## 2. Fed tone score (R2)

`backend/marketpulse/analysis/tone.py`. An LLM reads each statement and returns:
- `score` from -1.0 (leans toward cutting or keeping policy very loose) through 0 to +1.0
  (leans toward raising or keeping policy very tight),
- `confidence` from 0 to 1, `rate_decision` (hike, cut, hold, other), and a one-sentence
  `reason`.

The prompt text is stored in code as `PROMPT_V1`; changing it requires a new version
string so old and new scores never mix. The date is **not** sent to the model, to reduce
look-ahead bias. Replies are checked with pydantic: a score outside [-1, 1], an unknown
decision or broken JSON is rejected, never clamped. A rejected reply is retried once with
the error message attached; if it fails again the statement is marked failed and scoring
continues. Every raw reply is kept in `raw_response`.

**Tone shift** for meeting k = tone(k) minus tone(k-1), where k-1 is the previous statement
in date order, scheduled or not.

**Reliability checks**
- *Stability:* 25 statements chosen at random with a fixed seed (42) are scored three
  times. For each statement we take the absolute difference between every pair of runs
  (3 pairs) and average over all statements. Example: scores 0.5, 0.6, 0.5 give pair
  differences 0.1, 0.0, 0.1. Target: average under 0.1.
- *Sign agreement:* for statements the model labels hike, the score should be positive; for
  cuts, negative. Target: at least 90%.
- *Sanity anchors:* Dec 16 2008 (cut to 0-0.25%) below -0.5; Jun 15 2022 (75 bp hike) above
  +0.5; at least one 2011-2015 hold with calendar guidance (Aug 9 2011, Jan 25 2012 or
  Sep 13 2012) below 0.

**Results:** pending the live scoring run (gate H3). This section will record the model,
the stability number, the agreement percentage and the anchor results.

## 3. Backtest (R3)

`backend/marketpulse/analysis/backtest.py`. Question: does the change in Fed tone predict
the 2-year yield's move on the next trading day?

- **Event day t** = release date. Statements come out in the afternoon, before the
  2-year close, so the close on day t already includes the market's reaction.
- **Trading days** come from DGS2's own dates that have a value, so weekends and holidays
  are skipped automatically. Example: a statement on Monday July 3 2023 is matched with
  Wednesday July 5, because July 4 has no close.
- **Next-day move (primary)** = 100 x (close on the next trading day - close on t), in
  basis points (1% = 100 bps). Example: 4.94% to 4.99% is +5 bps.
- **Same-day reaction (comparison)** = 100 x (close on t - close on the previous trading
  day).
- A meeting is skipped, and logged, when either close is missing (two statements were
  released on a Sunday).

Metrics, fixed before any result was seen:
1. **n**, meetings used (must be at least 200).
2. **Pearson correlation** between tone shift and move, with a two-sided p-value: does a
   bigger hawkish shift go with a bigger rise in yields, in a straight-line sense?
3. **Spearman rank correlation** with p-value: the same question using ranks, so a few
   extreme days cannot dominate.
4. **Hit rate**: among meetings where both the tone shift and the move are nonzero, the share
   where they have the same sign. A binomial test asks how likely that share would be if
   each meeting were a coin flip (50%). Unmoved days are excluded (see DECISIONS).
5. **OLS slope**: basis points of yield move per one unit of tone shift, with a 95% interval
   from 2,000 bootstrap resamples (draw the meetings with replacement, refit, take the 2.5th
   and 97.5th percentiles; seed 42 so the interval is reproducible).
6. The same numbers for the same-day reaction.
7. The same numbers for 2000-2008, 2009-2019 and 2020 to today.

The test suite checks the code on synthetic data with a known answer (true correlation
0.707, true slope 1.0) and on pure noise (no false discovery).

**Results:** pending tone scores. They will appear on the Backtest page and in
`reports/backtest.md`, reported as they are, including a near-zero next-day correlation.

## 4. Taylor rule (R4)

`backend/marketpulse/analysis/taylor.py`. The 1993 Taylor rule gives the policy rate the
Fed "should" set:

    i = r* + pi + 0.5 (pi - 2) + 0.5 x 2 (u* - u)

- r* = 2, the neutral real rate; 2 is the inflation target.
- pi = core PCE inflation, year over year.
- u = unemployment rate; u* = CBO natural rate (quarterly, applied to each month of its
  quarter; if the latest quarter is missing, the last value is carried forward and flagged).
- 2 (u* - u) converts the unemployment gap into an output gap (Okun's law: each point of
  unemployment above normal is about 2% of lost output).
- Actual rate = average of the daily effective fed funds rate over the month.
- Gap = actual minus rule. The rule is not floored at zero.

Worked examples (from the unit tests): pi = 2 and u = u* gives 4.0%. pi = 5, u = 3.5,
u* = 4.5 gives 2 + 5 + 1.5 + 1.0 = 9.5%.

Expected shape to check once real data is loaded: far above the actual rate in 2021-2022
(inflation high, unemployment low, rates near zero) and below zero in 2009 and spring 2020.

## 5. Curve alerts (R5)

`backend/marketpulse/alerts/curve.py`. The 2s10s spread is T10Y2Y in basis points.
- Daily change = today minus the previous day that has a value.
- **big_move** when the absolute change is strictly greater than 10 bps (10.0 does not
  alert; 10.1 and -10.1 do). Values are rounded to 6 decimals first so floating-point noise
  cannot create a false alert.
- **inversion** when the spread goes from 0 or above to below 0; **uninversion** for the
  reverse. One row per date holds all flags.
- History from 2000 is backfilled and shown on the dashboard. The first run marks history as
  already notified; later runs email only new alert dates, newest first, at most 3 per run.

## 6. Limitations
- **Look-ahead bias:** the LLM was trained on text written after most of these statements
  and may "know" what followed. The date is withheld and the prompt forbids hindsight, but
  this cannot be fully removed.
- **LLM judgment is not ground truth:** scores are one model's reading. The stability, sign
  and anchor checks show they are consistent, not that they are right.
- **Daily data only:** the 2-year close is a daily snapshot, so intraday reactions within
  the afternoon of the statement are invisible.
- **Revised data:** FRED history is the latest vintage, not what investors saw at the time.
- **Taylor rule parameters** (r* = 2, weights 0.5) are one standard choice among many.
