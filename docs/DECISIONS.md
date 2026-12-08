# Decisions

Choices the spec did not settle, with one line of reasoning each (SPEC section 0, step 4).

| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-01 | Wrote the code for every phase against fixtures and fakes before the keys and Postgres arrived (gates H1, H2); live acceptance checks stay pending until then. | Nothing in the code needs a key, only the live runs do, so the build did not wait for them. |
| 2026-12-01 | `meeting_date` is the statement's release date, taken from its URL (for example 2008-01-22 for the Jan 21 conference call). | The backtest event day is the release date, and it is unique per statement. |
| 2026-12-01 | Validation allows four named statements without "federal funds" in the body: 2007-08-17, 2008-03-11, 2010-05-09, 2020-03-23. | They are real FOMC actions (liquidity facilities, swap lines, asset purchases); unknown cases still fail loudly. |
| 2026-12-01 | Validation expects 7 scheduled statements in 2020, not 8. | The Mar 17-18 2020 meeting was replaced by the unscheduled Mar 15 meeting. |
| 2026-12-01 | The statement body ends at any paragraph starting "Voting", at "Implementation Note", or at trailing link lists; short lines that do not end a sentence are dropped as headings. | Covers every voting-list phrasing across eras ("Voting for", "Voting in favor", "Voting (by notation)"). |
| 2026-12-01 | Statements released on a weekend (2010-05-09, 2020-03-15) are skipped by the backtest and logged. | SPEC 8.2 says to skip when the close on day t is missing; there is no Sunday close. |
| 2026-12-01 | Hit rate leaves out meetings where the 2-year yield did not move (0 bps). Decided on synthetic data, before any real result existed. | A 0 bps move has no sign; counting it as a miss pulls the rate below 50% even for noise and breaks the binomial test. |
| 2026-12-01 | A failed tone score is stored as a row with `status = 'failed'` and the error in `reason`; reruns retry only failed rows. | SPEC asks to "mark the statement as failed and continue"; this keeps the audit trail in one table. |
| 2026-12-01 | Added `status` to `tone_scores` and `u_star_carried` to `taylor_monthly` beyond SPEC 6. | Needed to record failures (8.1) and to flag carried-forward u* (8.3). |
| 2026-12-01 | Anthropic provider uses structured JSON output with low effort and no temperature setting. | Current Claude models reject `temperature`; the stability check measures run-to-run spread instead. OpenAI keeps temperature 0. |
| 2026-12-01 | Default models: `gpt-4o-mini` (OpenAI) or `claude-haiku-5-5` (Anthropic), whichever key is set; OpenAI wins if both are set. Override with `LLM_MODEL`. | Small, cheap models as SPEC 4 asks. |
| 2026-12-01 | On the first alerts run, the whole history is stored as already notified with channel `backfill`. | Otherwise the first run would email about 2001; the 3-email cap stays as a second guard. |
| 2026-12-01 | Alert changes are rounded to 6 decimals in bps before comparing with 10. | In floating point (0.55 - 0.45) x 100 = 10.000000000000009, which would wrongly alert. |
| 2026-12-01 | `make update` scores new statements only after the first full scoring run exists. | Gate H3 requires approval before the first spend; later statements cost a fraction of a cent. |
| 2026-12-01 | Unit and API tests run on in-memory SQLite; the integration test runs on a throwaway Postgres (in CI). | Fast tests locally without Docker, and the real database is still covered. |
| 2026-12-01 | The backtest scatter in `reports/` is a hand-written SVG instead of a matplotlib PNG. | Avoids a heavy dependency for one chart. |
| 2026-12-01 | The API allows browser requests from any localhost port, not just 3000. | Next.js moves to another port when 3000 is busy; the API only listens on 127.0.0.1 anyway. |
| 2026-12-01 | Anchor test replies in `tests/fixtures/llm/anchor_responses.json` are hand-written placeholders until the live run records real ones. | No LLM key yet; the file says so in its `_note`. |
| 2026-12-05 | Added four pre-registered quant extensions to SPEC (section 2.1, 8.2.1, 8.5 to 8.8) as Phases 7 to 10; polish and proof moved to Phase 11. | Makes the project more quantitative; writing every test down before any real-data run (`reports/` was empty) keeps the results honest. |
| 2026-12-05 | Post-registration display change (SPEC 8.5): the factor history chart adds each factor's average daily drift back to the de-meaned scores before taking the running total. | A demo on made-up data showed the spec's literal chart always ends at zero by construction, which misleads; the event tests are unchanged because adding a constant to every score changes no correlation or slope. |
| 2026-12-05 | Wrote the code for Phases 7 to 10 against fixtures and made-up data before Phases 1 to 6 pass on real data. | Same reason as on 2026-12-01: nothing in the code needs keys; acceptance stays pending until real data. |
| 2026-12-05 | Added a `baseline_runs` table beyond SPEC 6 to store the dictionary comparisons. | SPEC 8.6 lists the comparisons but no table for them; this matches how backtest and PCA runs are stored. |
| 2026-12-05 | Holm leaves out any test in a family that could not be run (too few meetings) and does not count it in m. | A missing p-value cannot be adjusted; counting it would make the others stricter for no reason. Reported as n/a. |
| 2026-12-05 | `python -m marketpulse curve` exits with an error when the 90% sanity check fails, but `update` prints the failure and carries on. | SPEC 8.5 says stop before using the factors; a daily update should still ingest data and send alerts. |
| 2026-12-05 | An estimated Taylor sample with fewer than 8 months, or with no variation in a regressor, returns no coefficients instead of failing. | Four coefficients cannot be fitted honestly from that little data; the page and report show n/a. |
| 2026-12-07 | Scored tone with Claude Haiku (`claude-haiku-5-5`) rather than gpt-4o-mini. | Only an Anthropic key was in `.env`; estimate $0.06, under the $0.08 approved at gate H3 (actual about $0.05). |
| 2026-12-07 | Post-registration wording change: the backtest summary paragraph now has three versions (next-day link, same-day link only, no link) instead of one fixed text. Changed after seeing results. | The fixed text said a near-zero next-day result "means the market prices tone on the day itself", which the data did not support (the same-day result was also near zero). No test, sample or number changed. |
| 2026-12-07 | README screenshots taken with headless Chrome from the command line. | The browser automation tool fell out of sync with the page it was showing and saved half-loaded pages. |
