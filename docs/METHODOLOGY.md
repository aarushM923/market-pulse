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
| DGS3MO, DGS6MO, DGS1, DGS3, DGS5, DGS7, DGS20 | More Treasury maturities, for the curve PCA (section 6) | percent |
| DFEDTAR | Fed funds target rate before ranges began (until Dec 15 2008), for the actual decisions in section 7 | percent |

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

**Results (live run 2026-12-07, Claude Haiku `claude-haiku-5-5`, prompt v1):** all 227
statements scored on the first pass, none failed; 263,376 input and 23,997 output tokens,
about $0.04 (plus under a cent for the stability check).
- Stability: mean absolute difference between runs **0.04** (target under 0.1), over 25
  statements scored three times each.
- Sign agreement with the model's own hike/cut labels: **98.6%** of 74. Against the actual
  rate change from FRED (the word-count section below): 98.7% (74 of 75).
- Anchors: all three pass. Dec 16 2008 scored -0.95, Jun 15 2022 +0.85, Aug 9 2011 -0.80.
- Known label error: the model called Dec 16 2008 a "hold" although the Fed cut from 1% to
  0-0.25% (the statement says it "decided ... to establish a target range"). The score is
  right; the label is not. This is why the word-count section judges both scores against
  rate changes from FRED, not against the model's labels.
- The one hike whose score is negative is Dec 16 2015 (-0.30), the first hike after seven
  years at zero: the statement stressed that policy stayed accommodative and that further
  increases would be gradual, a "dovish hike".
- Spot check (gate H5), five statements read against their text and FRED's actual rate
  change: Sep 17 2001 (-0.90, 50 bp cut), Jul 31 2019 (-0.60, 25 bp cut with a strong job
  market), Mar 15 2020 (-0.95, emergency cut to zero) and Sep 20 2023 (+0.60, hold with
  "additional policy firming" guidance) look right. Dec 16 2015 (-0.30) is probably the
  wrong sign: the Fed raised rates and signaled more "gradual adjustments", which the
  prompt says should count toward raising; a fair score is about +0.2 to +0.4. The prompt
  was not changed to fix it: it was fixed before scoring, and tuning it on one result
  would undo that.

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

**Results (2026-12-07):** n = 224 meetings (227 statements, minus the first, which has no
previous tone, and the two Sunday releases).
- Next day: Pearson r = 0.043 (p = 0.517), Spearman 0.040 (p = 0.547), hit rate 51.6%
  (64 of 124, binomial p = 0.788), slope 0.95 bps per unit of tone shift, 95% interval
  -2.61 to 3.77.
- Same day: r = 0.049 (p = 0.464), hit rate 50.7% (71 of 140), slope 1.40 [-4.00, 6.51].
- Subperiods: no p-value below 0.05; the closest is 2020-today same day (r = 0.245,
  p = 0.069).
- Reading: neither window shows a link. A change in the LLM's tone score does not line up
  with the 2-year yield's move on the statement day or the day after. One likely reason is
  that markets move on how a statement compares with what they expected, which a tone score
  on its own does not measure.

### 3.1 Robustness tests (Q1, pre-registered 2026-12-05)

`backend/marketpulse/analysis/stats.py`, used by `backtest.py`. Written into SPEC 8.2.1
before any real-data run, so none of them could be picked to flatter the result.

- **Newey-West standard error.** The ordinary p-value for the slope assumes each meeting is
  independent. Fed tone is sticky (a hawkish meeting tends to follow a hawkish meeting), so
  errors can be correlated, which makes ordinary standard errors too small. Newey-West adds
  the cross-products of residuals up to L meetings apart, with weights that shrink with
  distance (1 - l/(L+1), the Bartlett kernel). L = floor(4 (n/100)^(2/9)), which is 4 for
  200 to 272 meetings. Worked example from the tests: residuals (-2, 0, -1, 3) around a mean
  give variance 14/16 = 0.875 with no lags and 11/16 = 0.6875 with one lag.
- **Permutation test.** Shuffle the tone shifts 10,000 times (seed 42), keeping the yield
  moves where they are. Any link between the two is destroyed, so the shuffled correlations
  show what chance alone produces. p = (1 + shuffles at least as extreme) / 10,001. It makes
  no assumption about the shape of the data. Its limitation: shuffling also breaks the
  ordering in time, so it assumes meetings are exchangeable.
- **Holm correction.** We run 8 Pearson tests (2 windows x 4 samples). With 8 tries, one can
  look significant by luck. Holm sorts the p-values, multiplies the smallest by 8, the next
  by 7, and so on, never letting a later one drop below an earlier one. Example from the
  tests: (0.01, 0.04, 0.03) becomes (0.03, 0.06, 0.06). Only adjusted values below 0.05 are
  called significant.
- **Out-of-sample test.** Fit the intercept and slope on meetings up to 2014, then predict
  2015 onward with those fixed numbers. Out-of-sample R squared compares the squared errors
  with those of always guessing the 2000-2014 average move: above 0 means tone helped.
  Example from the tests: errors of 2 against 10 give 1 - 2/10 = 0.8. The 2014/2015 split
  was fixed in advance.

Each formula is checked against statsmodels in the tests.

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

**Results on real data (FRED, loaded 2026-12-07):** 321 months, Jan 2000 to Oct 2026. The
rule went below zero in 2009 (lowest -2.67% in Jan 2009) and in spring 2020 (-7.85% in
Apr 2020, when unemployment hit 14.8%), while the actual rate sat near 0.1%. In 2021-2022
it was far above the actual rate: 9.17% vs 0.08% in Dec 2021 and 10.40% vs 2.56% in Sep 2022,
with core PCE inflation above 5% and unemployment below its natural rate. Oct 2026: rule
6.18%, actual 3.88%.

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

## 6. Yield-curve factors (Q2, pre-registered 2026-12-05)

`backend/marketpulse/analysis/curve_pca.py`. Nine Treasury yields (3 months to 20 years)
mostly move together. Principal component analysis (PCA) finds the few patterns behind
their daily moves:

1. Keep days where all nine yields exist; take each day's change in bps.
2. Build the 9 x 9 covariance matrix of those changes. Its eigenvectors are the patterns
   ("loadings"); each eigenvalue divided by their total is the share of movement explained.
   Worked example: the matrix [[4, 2], [2, 4]] has eigenvalues 6 and 2, so the first pattern
   explains 75%.
3. Fix each pattern's sign so charts are stable: level has positive loadings, slope is
   higher at 20 years than at 3 months, curvature is higher at 5 years than at the ends.
4. A day's score on a pattern = loadings . (that day's changes - average changes).

Typically the first three are **level** (the whole curve shifts), **slope** (short and long
rates move apart) and **curvature** (the middle moves against the ends). If together they
explain less than 90%, the run stops and asks for a data check.

The loadings use the whole sample, so they are built partly from later data. That is fine
for describing how the curve moves (we do not forecast with them); as a check, the PCA is
refitted on 2000-2014 alone and the cosine similarity with the full-sample loadings is
reported (1 means identical).

**Tone test:** the tone shift against each pattern's score on the statement day and the next
curve day: 6 tests, with Pearson r, a Newey-West slope test and a Holm correction over the 6.

The history chart is the running total of each pattern's raw daily moves (score plus its
average), so it shows where each pattern has taken the curve. See DECISIONS for why.

**Results on real data:** 6,733 curve days (2000-01-04 to 2026-12-04). Level explains
77.5% of daily movement, slope 12.9% and curvature 5.3%: 95.8% together, so the 90% check
passes and level sits inside the expected 70 to 85%. Loadings fitted on 2000-2014 alone
match the full sample closely (cosine similarity: level 1.000, slope 0.993, curvature
0.992; expected above 0.9), so the full-sample patterns are not driven by later data. The
6 tone tests: only **slope on the statement day** survives the Holm correction (r = -0.231,
Newey-West p = 0.003, Holm p = 0.003): a more hawkish statement goes with a flatter curve,
short yields rising relative to long ones. Level and curvature show no link on either
day; slope the next day is not significant after Holm (0.295).

## 7. Dictionary baseline for tone (Q3, pre-registered 2026-12-05)

`backend/marketpulse/analysis/dictionary.py`. Does the LLM add anything beyond counting
words? 15 hawkish phrases (for example "tighten*", "inflation pressures") and 17 dovish ones
(for example "downside risks", "weak*") were fixed in the spec before any score existed.

- Matching is case-insensitive and whole-word: "ease" does not match "release" or "eased";
  "weak*" matches weak, weaker, weakness.
- Score = (hawkish - dovish) / (hawkish + dovish), 0 if nothing matched. Example: 3 hawkish
  and 1 dovish give 0.5.
- **Actual decision**, independent of the LLM: the fed funds target on FRED (DFEDTAR until
  2008-12-15, then the top of the range, DFEDTARU) on the last date before the statement
  against the first date after it. Up is a hike, down is a cut.

Four comparisons: how many statements contain any listed phrase; the rank correlation
between the two scores; how often each score's sign matches actual hikes and cuts; and
which tone shift correlates better with the 2-year yield, with a 95% interval for the
difference from 2,000 paired bootstrap resamples. If that interval contains 0, the LLM did
not beat word counting.

**Results (2026-12-07):** 216 of 227 statements (95.2%) contain at least one listed
phrase. Spearman correlation with the LLM score: 0.750 (p < 0.001). Sign agreement with the
actual decision from FRED (41 hikes, 34 cuts): LLM 98.7% (74/75), word count 90.7% (68/75).
Correlation of the tone shift with the 2-year move: next day LLM 0.043 vs word count 0.012,
difference 0.031 with 95% interval -0.110 to 0.168; same day 0.049 vs 0.027, difference
0.022 [-0.149, 0.187]. Both intervals contain 0, so **the LLM did not beat the word count**
at predicting yields, though it classifies hikes and cuts better.

## 8. Estimated Taylor rule (Q4, pre-registered 2026-12-05)

`backend/marketpulse/analysis/taylor_estimate.py`. Instead of the 1993 weights, estimate how
the Fed actually behaved, allowing for the fact that it moves rates gradually:

    i_t = rho i_(t-1) + (1 - rho)(alpha + beta pi_t + gamma x_t) + e_t

rho (smoothing) is how much of last month's rate carries over. alpha + beta pi + gamma x is
the rate the Fed is moving toward. Multiplying out gives an ordinary regression,
i_t = c + rho i_(t-1) + b_pi pi_t + b_x x_t, so beta = b_pi / (1 - rho) and likewise for
alpha and gamma. Example: rho = 0.8 and b_pi = 0.3 give beta = 1.5, the 1993 value.
**beta above 1** is the Taylor principle: real rates rise when inflation rises.

- **Standard errors:** Newey-West for the regression (monthly errors are correlated); the
  delta method for alpha, beta and gamma, because they are ratios and inherit rho's
  uncertainty. Worked example in the tests: with Var(rho) = 0.01 and Var(b_pi) = 0.0004, the
  standard error of beta is sqrt(7.5^2 x 0.01 + 5^2 x 0.0004) = 0.757.
- **Zero lower bound:** months with the rate below 0.25% are dropped from the primary
  sample. The rate could not go lower, so including them would understate how much the Fed
  wanted to cut. The "all months" estimate is reported too.
- **Samples:** all months; without near-zero months (primary); each chair; and rolling
  10-year windows with at least 60 usable months. Chair samples under 36 months are labelled
  "too few months to trust" (likely Bernanke and Yellen, whose terms were mostly near zero).
- If rho comes out at 1 or more, the rate never settles and the long-run rule is reported as
  undefined rather than as a number.

The code is checked on 2,000 months of data generated with known values (rho 0.85,
alpha 1, beta 1.5, gamma 0.5); it recovers each within 0.1.

**Results on real data:** in the primary sample (210 months, near-zero months left out)
rho = 0.954, beta = 2.02 (SE 0.54) and gamma = 1.08 (SE 0.46). Beta above 1 means the Fed
raised real rates when inflation rose (the Taylor principle); it responded more strongly than
the 1993 rule's 1.5 and 0.5. Rho is inside the expected 0.8 to 1. By chair: Greenspan
beta 1.17 (72 months); Powell beta 2.99 (79 months, wide SE 1.71); Bernanke has rho 1.034,
so his long-run rule is undefined, and both Bernanke (34 months) and Yellen (25 months) are
too few months to trust, as expected because most of their terms were near zero. 152
rolling 10-year windows were estimated. Full table: `reports/taylor_estimate.md`.

## 9. Limitations
- **Look-ahead bias:** the LLM was trained on text written after most of these statements
  and may "know" what followed. The date is withheld and the prompt forbids hindsight, but
  this cannot be fully removed.
- **LLM judgment is not ground truth:** scores are one model's reading. The stability, sign
  and anchor checks show they are consistent, not that they are right.
- **Daily data only:** the 2-year close is a daily snapshot, so intraday reactions within
  the afternoon of the statement are invisible.
- **Revised data:** FRED history is the latest vintage, not what investors saw at the time.
- **Taylor rule parameters** (r* = 2, weights 0.5) are one standard choice among many.
- **Estimated Taylor rule** uses revised data, not what the Fed saw at the time (Orphanides,
  2001); dropping near-zero months leaves gaps; rolling windows overlap, so neighbouring
  estimates are not independent.
- **Word lists** are short and fixed; they miss context ("removal of accommodation" contains
  no listed dovish word, for instance). That is the point of a baseline, not a flaw to fix
  after seeing results.
