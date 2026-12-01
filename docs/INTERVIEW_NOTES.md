# Interview notes (draft)

Short answers to study (SPEC 16). Parts marked **[after live run]** need the real numbers,
which do not exist yet; do not quote numbers until they are filled in.

## 1. Why does the backtest use the next day instead of the same day, and what did each show?

The Fed releases its statement in the afternoon, before the 2-year Treasury close, so the
close on the statement day already contains the market's reaction. The same-day move is
therefore a measure of how the market *reacted* to the tone, not whether the tone
*predicts* anything. The next-day move asks a harder question: once the statement is public,
is there still drift the next day that tone could have told you about? If markets are
efficient, the answer should be close to no.

**[after live run]** Same-day result: r = __, p = __. Next-day result: r = __, p = __,
hit rate __%. One-sentence reading: ...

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
rule it was. **[after live run]** Peak gap: __ points in __.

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
**[after live run]** Stability __, agreement __%, anchors pass/fail.

## 6. What would you change with more time?

- Use intraday Treasury futures data to measure the reaction in the 30 minutes after release.
- Compare against market-implied expectations (fed funds futures) so the backtest measures
  the surprise, not the level.
- Score with two different LLMs and a dictionary method, and report agreement.
- Use real-time data vintages (ALFRED) for the Taylor rule.
- Add press conferences and minutes, which carry much of the guidance since 2011.
