"""Command line: `python -m marketpulse <command>` (run from the backend/ folder).

ingest fred | fomc      download data into Postgres
score --dry-run         count tokens and estimate LLM cost (gate H3), spends nothing
score --yes             score every unscored statement (after you approve the estimate)
score --stability       rescore 25 statements 3 times and report the run-to-run spread
score --report          sign agreement and sanity anchors
backtest                run the tone-vs-yield backtest and write reports/backtest.md
taylor                  rebuild the monthly Taylor rule table
taylor-estimate         estimate the Fed's actual rule, writes reports/taylor_estimate.md
curve                   yield-curve PCA and its tone tests, writes reports/curve_pca.md
baseline                word-count tone scores vs the LLM, writes reports/tone_baseline.md
alerts [--dry-run] [--test-email]
update [--dry-run]      everything above that is safe to run daily
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys

from sqlalchemy import func, select

from marketpulse.config import get_settings
from marketpulse.db import get_engine, session_scope

log = logging.getLogger("marketpulse")


def cmd_ingest_fred() -> None:
    from marketpulse.ingest.fred import FredClient, ingest_all

    key = get_settings().fred_api_key
    client = FredClient(key.get_secret_value() if key else "")
    with session_scope() as s:
        counts = ingest_all(s, client)
    for sid, n in counts.items():
        print(f"{sid:10s} {n:6d} observations upserted")


def cmd_ingest_fomc() -> None:
    from marketpulse.ingest import fomc

    fetcher = fomc.FedFetcher(contact_email=get_settings().contact_email)
    statements = fomc.scrape(fetcher, dt.date.today())
    report = fomc.validate(statements, dt.date.today())
    print(report.table())
    print(f"Downloaded {fetcher.network_requests} new pages (the rest came from the cache).")
    if report.total < 200:
        sys.exit(
            "Fewer than 200 statements found; stopping before storing. " + str(report.problems)
        )
    if report.problems:
        print("Validation problems:\n  " + "\n  ".join(report.problems))
    with session_scope() as s:
        fomc.store(s, statements)
    print(f"Stored {report.total} statements.")


def cmd_score(args: argparse.Namespace) -> None:
    from marketpulse.analysis import tone
    from marketpulse.analysis.llm import make_llm

    settings = get_settings()
    if args.report:
        with session_scope() as s:
            print(json.dumps(tone.quality_report(s), indent=2))
        return
    llm = make_llm(settings)
    if args.stability:
        with session_scope() as s:
            print(json.dumps(tone.stability_check(s, llm), indent=2))
        return
    with session_scope() as s:
        estimate = tone.dry_run(s, llm.model)
    print(json.dumps(estimate, indent=2))
    if estimate["over_cap"]:
        sys.exit(f"Estimate exceeds the ${tone.COST_CAP_USD} cap in SPEC 12. Not scoring.")
    if args.dry_run or not args.yes:
        print("Dry run only. Re-run with --yes to score after approving this estimate.")
        return
    with session_scope() as s:
        print(tone.score_statements(s, llm))


def cmd_backtest() -> None:
    from marketpulse.analysis.backtest import run_backtest
    from marketpulse.analysis.report import write_report

    with session_scope() as s:
        result = run_backtest(s)
        path = write_report(result)
        nd = result.metrics["next_day"]
    print(f"n = {nd['n']}, Pearson r = {nd['pearson_r']}, report written to {path}")


def cmd_taylor() -> None:
    from marketpulse.analysis.taylor import run_taylor

    with session_scope() as s:
        rows = run_taylor(s)
    if rows:
        last = rows[-1]
        print(
            f"{len(rows)} months. Latest {last.month}: rule {last.taylor_rate:.2f}%, "
            f"actual {last.actual_rate}, carried u*: {last.u_star_carried}"
        )


def cmd_taylor_estimate() -> None:
    from marketpulse.analysis.taylor_estimate import run_taylor_estimate, write_taylor_report

    with session_scope() as s:
        result = run_taylor_estimate(s)
    path = write_taylor_report(result)
    lr = result["samples"]["ex_zlb"]["long_run"]
    beta = f"{lr['beta']['estimate']:.2f}" if lr else "undefined"
    print(f"Estimated beta (response to inflation) without near-zero months: {beta}.")
    print(f"{len(result['rolling'])} rolling windows. Report written to {path}")


def cmd_curve(stop_on_failure: bool = True) -> None:
    from marketpulse.analysis.curve_pca import run_curve, write_curve_report

    with session_scope() as s:
        run = run_curve(s)
        path = write_curve_report(run)
        m = run.metrics
    print(f"{m['n_days']} curve days; first three factors explain {m['top3_share']:.1%}.")
    if m["note"]:
        print(m["note"])
    print(f"Report written to {path}")
    if not m["sanity_ok"] and stop_on_failure:
        sys.exit("Stopping: the explained-variance sanity check failed (SPEC 8.5).")


def cmd_baseline() -> None:
    from marketpulse.analysis.dictionary import run_baseline, write_baseline_report

    with session_scope() as s:
        run = run_baseline(s)
        path = write_baseline_report(run)
        m = run.metrics
    print(
        f"{m['statements']} statements scored with the word lists; "
        f"{m['coverage']['matched']} matched at least one phrase. Report written to {path}"
    )


def cmd_alerts(args: argparse.Namespace) -> None:
    from marketpulse.alerts.curve import format_email, run_alerts
    from marketpulse.alerts.notify import make_notifier
    from marketpulse.models import CurveAlert

    settings = get_settings()
    notifier = make_notifier(settings, dry_run=args.dry_run)
    with session_scope() as s:
        if args.test_email:
            latest = s.scalar(select(CurveAlert).order_by(CurveAlert.date.desc()).limit(1))
            if latest is None:
                sys.exit("No alerts stored yet; run `alerts` once first.")
            subject, body = format_email(latest, None, None, settings.dashboard_url)
            notifier.send("[TEST] " + subject, body)
            print(f"Test alert sent through {notifier.channel}.")
            return
        print(run_alerts(s, notifier, settings.dashboard_url))


def cmd_update(args: argparse.Namespace) -> None:
    from marketpulse.models import ToneScore

    cmd_ingest_fred()
    cmd_ingest_fomc()
    with session_scope() as s:
        has_scores = (s.scalar(select(func.count()).select_from(ToneScore)) or 0) > 0
    if has_scores:
        # The full run was approved earlier (gate H3); new statements cost a fraction of a cent.
        cmd_score(argparse.Namespace(report=False, stability=False, dry_run=False, yes=True))
        cmd_backtest()
    else:
        print("No tone scores yet: run `python -m marketpulse score --dry-run` first (gate H3).")
    cmd_taylor()
    cmd_taylor_estimate()
    cmd_curve(stop_on_failure=False)  # a failed check is printed, but alerts still run
    cmd_baseline()
    cmd_alerts(argparse.Namespace(dry_run=args.dry_run, test_email=False))


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its URLs would include the FRED key
    parser = argparse.ArgumentParser(prog="marketpulse")
    sub = parser.add_subparsers(dest="command", required=True)
    ing = sub.add_parser("ingest")
    ing.add_argument("source", choices=["fred", "fomc"])
    sc = sub.add_parser("score")
    sc.add_argument("--dry-run", action="store_true")
    sc.add_argument("--yes", action="store_true", help="approve the estimate and score")
    sc.add_argument("--stability", action="store_true")
    sc.add_argument("--report", action="store_true")
    sub.add_parser("backtest")
    sub.add_parser("taylor")
    sub.add_parser("taylor-estimate")
    sub.add_parser("curve")
    sub.add_parser("baseline")
    al = sub.add_parser("alerts")
    al.add_argument("--dry-run", action="store_true")
    al.add_argument("--test-email", action="store_true")
    up = sub.add_parser("update")
    up.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    get_engine()  # fail early with a clear message if DATABASE_URL is wrong
    if args.command == "ingest":
        cmd_ingest_fred() if args.source == "fred" else cmd_ingest_fomc()
    elif args.command == "score":
        cmd_score(args)
    elif args.command == "backtest":
        cmd_backtest()
    elif args.command == "taylor":
        cmd_taylor()
    elif args.command == "taylor-estimate":
        cmd_taylor_estimate()
    elif args.command == "curve":
        cmd_curve()
    elif args.command == "baseline":
        cmd_baseline()
    elif args.command == "alerts":
        cmd_alerts(args)
    elif args.command == "update":
        cmd_update(args)


if __name__ == "__main__":
    main()
