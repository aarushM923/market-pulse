# Decisions

Choices the spec did not settle, with one line of reasoning each (SPEC section 0, step 4).

| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-01 | Wrote the code for every phase against fixtures and fakes before the keys and Postgres arrived (gates H1, H2); live acceptance checks stay pending until then. | You asked for the whole build in one go; nothing in the code needs a key, only the live runs do. |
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
| 2026-12-05 | Added four pre-registered quant extensions to SPEC (section 2.1, 8.2.1, 8.5 to 8.8) as Phases 7 to 10; polish and proof moved to Phase 11. | You asked for a more quantitative project; writing every test down before any real-data run (`reports/` was empty) keeps the results honest. |
