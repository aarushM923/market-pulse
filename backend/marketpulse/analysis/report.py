"""Writes reports/backtest.md and a dependency-free SVG scatter plot from a backtest run."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from marketpulse.config import REPORTS_DIR
from marketpulse.models import BacktestResult


def _f(value: Any, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _p(value: Any) -> str:
    if value is None:
        return "n/a"
    return "<0.001" if value < 0.001 else f"{value:.3f}"


def metrics_table(rows: list[tuple[str, dict[str, Any]]]) -> str:
    head = (
        "| Sample | n | Pearson r | p | Spearman rho | p | Hit rate | Binomial p "
        "| OLS slope (bps per unit tone shift) | 95% bootstrap CI |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"
    )
    lines = [head]
    for label, m in rows:
        hit = (
            f"{m['hit_rate']:.1%} ({m['hits']}/{m['hit_n']})"
            if m.get("hit_rate") is not None
            else "n/a"
        )
        ci = (
            f"[{_f(m.get('slope_ci_low'), 2)}, {_f(m.get('slope_ci_high'), 2)}]"
            if m.get("slope_ci_low") is not None
            else "n/a"
        )
        lines.append(
            f"| {label} | {m['n']} | {_f(m.get('pearson_r'))} | {_p(m.get('pearson_p'))} "
            f"| {_f(m.get('spearman_rho'))} | {_p(m.get('spearman_p'))} | {hit} "
            f"| {_p(m.get('hit_rate_p'))} | {_f(m.get('slope_bps_per_unit'), 2)} | {ci} |"
        )
    return "\n".join(lines)


def robustness_section(m: dict[str, Any]) -> str:
    """Tables for the pre-registered robustness tests (SPEC 8.2.1)."""
    samples: list[tuple[str, dict[str, Any]]] = [
        ("All meetings, next day", m["next_day"]),
        ("All meetings, same day", m["same_day"]),
    ]
    for name, parts in m["subperiods"].items():
        samples += [
            (f"{name}, next day", parts["next_day"]),
            (f"{name}, same day", parts["same_day"]),
        ]
    rows = [
        "| Sample | n | Slope | Newey-West SE | Newey-West p | Permutation p |",
        "| --- | --- | --- | --- | --- | --- |",
    ] + [
        f"| {label} | {s['n']} | {_f(s.get('nw_slope'), 2)} | {_f(s.get('nw_se'), 2)} "
        f"| {_p(s.get('nw_p'))} | {_p(s.get('permutation_p'))} |"
        for label, s in samples
    ]
    holm = [
        "| Sample | Window | Pearson p | Holm-adjusted p | Significant at 5% after Holm |",
        "| --- | --- | --- | --- | --- |",
    ] + [
        f"| {h['sample']} | {h['window'].replace('_', ' ')} | {_p(h['pearson_p'])} "
        f"| {_p(h['holm_p'])} | {'yes' if h['significant'] else 'no'} |"
        for h in m.get("holm", [])
    ]
    o = m.get("out_of_sample", {})
    if o.get("r2_oos") is None:
        oos = "Not enough meetings on both sides of the split to run it."
    else:
        verdict = "beat" if o["r2_oos"] > 0 else "did not beat"
        hit = (
            f"{o['hit_rate']:.1%} ({o['hits']}/{o['hit_n']})"
            if o["hit_rate"] is not None
            else "n/a"
        )
        oos = (
            f"Fitted on {o['n_train']} meetings up to {o['train_end']} (intercept "
            f"{o['intercept']:.2f} bps, slope {o['slope']:.2f} bps per unit), then tested on "
            f"{o['n_test']} later meetings with those fixed values.\n\n"
            f"- Out-of-sample R squared: {o['r2_oos']:.4f}. The tone-shift model {verdict} "
            "simply guessing the average move from the training period.\n"
            f"- Out-of-sample hit rate: {hit}, binomial p = {_p(o['hit_rate_p'])}."
        )
    return f"""## Robustness tests (pre-registered, SPEC 8.2.1)

These were written into the spec on 2026-12-05, before any real-data run.

### Newey-West and permutation tests

Newey-West allows tone and yield moves to be correlated from one meeting to the next
(Bartlett kernel, lag {m["next_day"].get("nw_lag", "n/a")} for the full sample). The
permutation p-value comes from 10,000 shuffles of the tone shifts with seed 42.

{chr(10).join(rows)}

### Correction for running 8 tests (Holm)

{chr(10).join(holm)}

### Out of sample

{oos}
"""


def interpretation(metrics: dict[str, Any]) -> str:
    """Plain-English reading of the headline numbers, whatever they turn out to be."""
    nd, sd = metrics["next_day"], metrics["same_day"]

    def verdict(m: dict[str, Any]) -> str:
        if m.get("pearson_p") is None:
            return "could not be measured"
        sig = m["pearson_p"] < 0.05
        direction = "positive" if m["pearson_r"] > 0 else "negative"
        if sig:
            return (
                f"is {direction} (r = {m['pearson_r']:.2f}) and statistically "
                f"significant at the 5% level (p = {_p(m['pearson_p'])})"
            )
        return (
            f"is {m['pearson_r']:.2f}, which is not statistically distinguishable "
            f"from zero (p = {_p(m['pearson_p'])})"
        )

    hit = nd.get("hit_rate")
    hit_text = (
        f"The tone shift called the direction of the next-day move {hit:.0%} of the time "
        f"(binomial p = {_p(nd.get('hit_rate_p'))} against a coin flip)."
        if hit is not None
        else ""
    )
    headline = next(
        (h for h in metrics.get("holm", []) if h["sample"] == "all" and h["window"] == "next_day"),
        None,
    )
    holm_text = (
        f"After correcting for the 8 tests run (Holm), its p-value is {_p(headline['holm_p'])}, "
        f"so it {'is' if headline['significant'] else 'is not'} significant at the 5% level."
        if headline and headline["holm_p"] is not None
        else ""
    )
    return (
        f"Across {nd['n']} meetings, the correlation between the change in Fed tone and the "
        f"2-year yield's move on the next trading day {verdict(nd)}. {holm_text} {hit_text} "
        f"For comparison, the correlation with the same-day reaction {verdict(sd)}. "
        f"{_reading(nd, sd)} This is a research result, not a trading signal."
    )


def _significant(m: dict[str, Any]) -> bool:
    return m.get("pearson_p") is not None and m["pearson_p"] < 0.05


def _reading(nd: dict[str, Any], sd: dict[str, Any]) -> str:
    """What the pair of results means together. Written for every case, so the report
    never claims more than the numbers show."""
    if _significant(nd):
        return (
            "A next-day link would mean yields keep adjusting after the statement day; with "
            "many tests run, check the Holm-adjusted p-value before trusting it."
        )
    if _significant(sd):
        return (
            "Statements are released before the 2-year close, so the same-day move already "
            "contains the market's reaction; a next-day correlation near zero with a "
            "same-day link means the market prices the statement's tone on the day itself "
            "rather than drifting afterwards."
        )
    return (
        "Neither window shows a link: a change in the LLM's tone score does not line up with "
        "the 2-year yield's move on the statement day or the day after. One likely reason is "
        "that markets react to how a statement compares with what they already expected, "
        "which a tone score on its own does not measure."
    )


def scatter_svg(
    points: list[tuple[float, float]], slope: float | None, width: int = 640, height: int = 420
) -> str:
    """Tone shift on x, next-day move (bps) on y, with the OLS fitted line."""
    pad = 50
    if not points:
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"/>'
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x_lo, x_hi = min(xs + [-0.1]), max(xs + [0.1])
    y_lo, y_hi = min(ys + [-1.0]), max(ys + [1.0])

    def sx(v: float) -> float:
        return pad + (v - x_lo) / (x_hi - x_lo) * (width - 2 * pad)

    def sy(v: float) -> float:
        return height - pad - (v - y_lo) / (y_hi - y_lo) * (height - 2 * pad)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        'font-family="sans-serif" font-size="12">',
        f'<rect width="{width}" height="{height}" fill="white"/>',
        f'<line x1="{sx(0)}" y1="{pad}" x2="{sx(0)}" y2="{height - pad}" stroke="#bbb"/>',
        f'<line x1="{pad}" y1="{sy(0)}" x2="{width - pad}" y2="{sy(0)}" stroke="#bbb"/>',
    ]
    for x, y in points:
        parts.append(
            f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3" fill="#2563eb" fill-opacity="0.6"/>'
        )
    if slope is not None:
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        a, b = x_lo, x_hi
        parts.append(
            f'<line x1="{sx(a):.1f}" y1="{sy(my + slope * (a - mx)):.1f}" x2="{sx(b):.1f}" '
            f'y2="{sy(my + slope * (b - mx)):.1f}" stroke="#dc2626" stroke-width="2"/>'
        )
    parts += [
        f'<text x="{width / 2}" y="{height - 12}" text-anchor="middle">'
        "Tone shift (this statement minus previous)</text>",
        f'<text x="14" y="{height / 2}" text-anchor="middle" '
        f'transform="rotate(-90 14 {height / 2})">Next-day 2-year yield move (bps)</text>',
        f'<text x="{pad}" y="{pad - 8}">x: {x_lo:.2f} to {x_hi:.2f}   '
        f"y: {y_lo:.1f} to {y_hi:.1f} bps</text>",
        "</svg>",
    ]
    return "\n".join(parts)


def write_report(result: BacktestResult, out_dir: Path = REPORTS_DIR) -> Path:
    m = result.metrics
    rows: list[dict[str, Any]] = result.rows
    out_dir.mkdir(parents=True, exist_ok=True)
    svg = scatter_svg(
        [(r["tone_shift"], r["next_day_bps"]) for r in rows],
        m["next_day"].get("slope_bps_per_unit"),
    )
    (out_dir / "backtest_scatter.svg").write_text(svg, encoding="utf-8")

    sub_rows: list[tuple[str, dict[str, Any]]] = []
    for name, parts in m["subperiods"].items():
        sub_rows.append((f"{name}, next day", parts["next_day"]))
        sub_rows.append((f"{name}, same day", parts["same_day"]))
    meeting_lines = [
        "| Date | Scheduled | Tone | Previous tone | Tone shift | Same-day bps | Next-day bps |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ] + [
        f"| {r['meeting_date']} | {'yes' if r['is_scheduled'] else 'no'} | {r['tone']:.2f} "
        f"| {r['prev_tone']:.2f} | {r['tone_shift']:+.2f} | {_f(r['same_day_bps'], 1)} "
        f"| {_f(r['next_day_bps'], 1)} |"
        for r in rows
    ]
    skipped = m.get("skipped", [])
    p = result.params
    main_table = metrics_table(
        [("All meetings, next day", m["next_day"]), ("All meetings, same day", m["same_day"])]
    )
    text = f"""# Backtest: does Fed tone predict the next-day move in the 2-year yield?

Generated by `python -m marketpulse backtest` at {result.run_at:%Y-%m-%d %H:%M} UTC.
Tone model: `{p["model"]}`, prompt `{p["prompt_version"]}`. Yield series: FRED `DGS2`.

## Definitions

- Tone shift for meeting k = tone(k) minus tone(k-1), the previous statement in date order.
- Next-day move (primary) = 100 x (DGS2 close on the next trading day minus close on the
  statement day), in basis points.
- Same-day reaction (comparison) = 100 x (close on the statement day minus close on the
  previous trading day).
- Hit rate = share of meetings with a nonzero tone shift whose sign matches the sign of the
  move; meetings where the yield did not move (0 bps) have no sign and are left out. Tested
  against 50% with a two-sided binomial test.
- Slope = OLS slope of the move on the tone shift; 95% interval from {p["bootstrap_resamples"]:,}
  bootstrap resamples with seed {p["bootstrap_seed"]}.

## Results

{main_table}

### Subperiods

{metrics_table(sub_rows)}

## What this means

{interpretation(m)}

![Tone shift vs next-day move](backtest_scatter.svg)

{robustness_section(m)}

## Skipped meetings ({len(skipped)})

{chr(10).join(f"- {s['meeting_date']}: {s['reason']}" for s in skipped) or "None."}

## Every meeting used ({len(rows)})

{chr(10).join(meeting_lines)}
"""
    path = out_dir / "backtest.md"
    path.write_text(text, encoding="utf-8")
    return path
