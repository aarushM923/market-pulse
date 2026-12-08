# Interview notes

Short answers to study (SPEC 16). Numbers come from the live run on 2026-12-07 (FRED data
through early Dec 2026, tone scored by Claude Haiku).

## 1. Why does the backtest use the next day instead of the same day, and what did each show?

The Fed releases its statement in the afternoon, before the 2-year Treasury close, so the
close on the statement day already contains the market's reaction. The same-day move is
therefore a measure of how the market *reacted* to the tone, not whether the tone
*predicts* anything. The next-day move asks a harder question: once the statement is public,
is there still drift the next day that tone could have told you about? If markets are
efficient, the answer should be close to no.

**Result (224 meetings):** next day r = 0.043, p = 0.517, hit rate 51.6%; same day
r = 0.049, p = 0.464. Neither window shows a link, so the honest reading is that the LLM's
tone shift, on its own, did not explain the 2-year's move on either day. The likely reason
is that markets react to the *surprise* in a statement relative to expectations, which a
tone score does not measure. Tone did show up in the curve's shape (question 8).

## 2. What is look-ahead bias here and how did you limit it?

Look-ahead bias is using information that was not available at the time. Here the risk is
that the LLM was trained on articles written after each statement ("the Fed's dovish pivot
in 2019...") and lets that leak into its score. I limited it three ways: the date is not in
the prompt, the prompt tells the model to judge only from the text and not use later
knowledge, and the scoring is on the cleaned statement only, without headlines. I also
keep the date in the stored record for auditing. It cannot be removed completely, so it is
listed as a limitation. On the data side, the backtest only uses closes on and after the
release day, and the trading calendar comes from the yield data itself.

## 3. Walk through the Taylor rule. Why was it so far above the actual rate in 2022?

The rule says the policy rate should be the neutral real rate (2%) plus inflation, plus half
of how far inflation is above the 2% target, plus half of the output gap. I estimate the
output gap from unemployment with Okun's law: two points of output per point of unemployment
below its natural rate. So i = 2 + pi + 0.5(pi - 2) + (u* - u).

In 2022 core PCE inflation was around 5% and unemployment was below the natural rate, so the
rule asked for something like 2 + 5 + 1.5 + 0.5, roughly 9%, while the Fed was only starting
to raise from near zero. The Fed judged early inflation to be supply-driven and temporary,
and it had promised to keep rates low, so it moved late; the gap shows how far behind the
rule it was. **Peak gap:** March 2022, rule 10.08% vs actual 0.20%, a gap of 9.9 points;
that was the month the Fed made its first hike.

## 4. Why does a 2s10s inversion matter to investors?

Normally longer loans pay more, so the 10-year yield is above the 2-year. When the 2-year
goes above the 10-year, the market expects the Fed to cut rates in the future, usually
because it expects a slowdown. Inversions have come before most US recessions, though with
long and variable lags. It also squeezes banks, which borrow short and lend long. Big daily
moves in the spread mark days when the market's view of the Fed's path changed sharply,
which is why the app alerts on them.

## 5. How do you know the tone scores are reliable?

Three checks, each defined before scoring: (1) stability: 25 statements scored three times,
average difference between runs should be under 0.1; (2) sign agreement: hikes should score
positive and cuts negative at least 90% of the time; (3) anchors: Dec 2008 must be strongly
dovish, Jun 2022 strongly hawkish, and a 2011-2015 hold with calendar guidance below zero.
Plus a manual spot check of five statements. These show the scores are consistent and
sensible, not that they are "true"; tone has no ground truth.
**Results:** stability 0.04 (target under 0.1); sign agreement 98.6% with the model's
own hike/cut labels and 98.7% (74 of 75) with actual rate changes from FRED; all three
anchors pass (Dec 2008 -0.95, Jun 2022 +0.85, Aug 2011 -0.80). One honest caveat: the model
labeled Dec 2008 a "hold" although it was a cut; the score was right, the label wrong.

## 6. What is a Newey-West standard error, and why does this backtest need one?

A normal OLS standard error assumes every meeting's error is unrelated to the next one's.
Fed tone is sticky: a hawkish phase lasts several meetings, so errors from nearby meetings
can be correlated, and the ordinary standard error then looks smaller than it should, making
results look more significant than they are. Newey-West keeps the same slope but widens the
standard error by adding the covariance between each error and the errors up to L meetings
earlier, with weights that fade linearly (Bartlett kernel: weight 1 - l/(L+1)). We fixed
L = floor(4 (n/100)^(2/9)), which is 4 for our sample size, before seeing any results.
**Result:** next-day slope 0.95 bps per unit of tone shift; ordinary p = 0.517 (in a
one-variable regression this equals the Pearson p) vs Newey-West p = 0.554 (SE 1.61). So
allowing for sticky tone barely changed anything here.

## 7. Why correct for multiple testing, and how does the Holm method work?

The backtest runs 8 correlation tests (next-day and same-day, full sample and three
subperiods). At a 5% threshold, the chance that at least one comes up "significant" by luck
is far above 5%. Holm fixes that: sort the p-values from smallest to largest, multiply the
smallest by 8, the next by 7, and so on down to 1, and make the sequence never decrease
(each adjusted value is the largest one so far, capped at 1). Only results with an adjusted
p-value under 0.05 count. It is less strict than plain Bonferroni (multiplying everything
by 8) but still controls the chance of any false positive. Hand example from the tests:
p = (0.01, 0.04, 0.03) becomes (0.03, 0.06, 0.06).
**Result:** none of the 8 survives; the smallest raw p was 0.069 (2020-today, same day),
which becomes 0.550 after Holm.

## 8. What do the first three principal components of the yield curve mean, and which one did Fed tone move?

PCA on daily changes of nine Treasury yields (3 months to 20 years) finds the few
directions that explain most of how the curve moves. The first, **level**, moves all
maturities the same way; it usually explains 70 to 85% of the variance. The second,
**slope**, moves short and long yields in opposite directions (steepening or flattening).
The third, **curvature**, moves the middle (around 5 years) against both ends. Signs are
fixed by rule so charts stay stable. The event tests ask whether a tone shift lines up with
each factor on the statement day and the next day, with Holm over those 6 tests. A check
fits the loadings on 2000 to 2014 only and compares them with the full sample (cosine
similarity), to show the factors are stable over time.
**Result:** 77.5% / 12.9% / 5.3% (95.8% together); same shapes on 2000-2014 data
(cosine 0.99 or more). Tone moved the **slope** on the statement day: r = -0.23, Holm p =
0.003, so a more hawkish statement flattens the curve (short yields up relative to long
ones), even though it did not move the 2-year alone.

## 9. Did the LLM beat simple word counting? How do you know?

The baseline counts fixed hawkish and dovish phrases (written down before any scores
existed) and scores (H - D) / (H + D). Four comparisons were pre-registered: coverage (how
many statements contain any listed phrase), Spearman correlation with the LLM score, sign
agreement with the *actual* rate change taken from FRED's target rate (not the LLM's own
label), and whether the LLM's tone shift correlates more with yield moves than the
dictionary's. For that last one, the difference in correlations gets a 95% interval from
2,000 paired bootstrap resamples; if it includes zero, the honest answer is the LLM did not
beat the dictionary.
**Result:** coverage 95.2%, Spearman 0.75; sign agreement LLM 98.7% vs dictionary 90.7%;
difference in next-day r 0.031 [-0.110, 0.168]. So the LLM is better at reading what the
Fed did, but not better at predicting yields: the interval includes zero.

## 10. How did the Fed's response change across chairs, and why is it hard to estimate near zero?

The estimated rule lets the Fed move gradually toward a target:
i(t) = rho i(t-1) + (1 - rho)(alpha + beta pi + gamma x). It is fitted as a straight-line
regression, then the long-run coefficients are recovered by dividing by (1 - rho); for
example rho = 0.8 and a short-run inflation coefficient of 0.3 give beta = 1.5. Beta above
1 means the Fed raises real rates when inflation rises (the Taylor principle). Near zero the
rate cannot fall further, so months below 0.25% are dropped; otherwise the regression would
think the Fed did not want to cut. That removes most of the Bernanke and Yellen years, so
their samples are flagged "too few months to trust". Rolling 10-year windows show how the
coefficients drift.
**Result:** primary sample (210 months, near-zero months out) beta 2.02, gamma 1.08,
rho 0.954. Greenspan beta 1.17 (72 months); Powell beta 2.99 (79 months, but SE 1.71, so
uncertain). Bernanke's rho is above 1, so his long-run rule is undefined; Bernanke and
Yellen are flagged as too few months.

## 11. What does "pre-registered" mean, and why does it matter here?

Every test, sample split, threshold and word list for the extensions was written into the
spec on 2026-12-05, before any real data was scored or backtested. With enough choices
(which window, which subperiod, which words), you can almost always find something that
looks significant, which is p-hacking. Fixing the choices first means the results are a
fair test. Any later change is logged in DECISIONS.md as post-registration with both
versions reported; the one so far is a chart display change that does not affect any test.

## 12. What would you change with more time?

- Use intraday Treasury futures data to measure the reaction in the 30 minutes after release.
- Compare against market-implied expectations (fed funds futures) so the backtest measures
  the surprise, not the level.
- Score with a second LLM and report agreement with the first.
- Use real-time data vintages (ALFRED) for the Taylor rule.
- Add press conferences and minutes, which carry much of the guidance since 2011.
