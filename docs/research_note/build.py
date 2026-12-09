"""Build the research note PDF from note.html and the committed reports.

The two figures are drawn here as SVG straight from reports/backtest.md (every meeting's
tone shift and yield moves) and reports/curve_pca.md (the factor loadings), so the plotted
data always matches the published reports. Chrome, run headless, prints the page to PDF.

Run from the repository root:
    backend/.venv/bin/python docs/research_note/build.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT_PDF = HERE / "market_pulse_research_note.pdf"

NAVY = "#1d3557"
RUST = "#b5562a"
GREY = "#8a8f98"
INK = "#1b1b1b"
FONT = "Charter, 'Iowan Old Style', Georgia, serif"


def minus(text: str) -> str:
    """Use a true minus sign for negative numbers, as typeset papers do."""
    return text.replace("-", "−")


def read_meetings() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Tone shift, same-day bps and next-day bps for every meeting in the backtest report."""
    # Columns: date, scheduled, tone, previous tone, tone shift, same-day bps, next-day bps.
    pattern = re.compile(
        r"\| (\d{4}-\d\d-\d\d) \| (?:yes|no) \| -?[\d.]+ \| -?[\d.]+ "
        r"\| ([+-][\d.]+) \| (-?[\d.]+) \| (-?[\d.]+) \|"
    )
    rows = [m.groups()[1:] for m in map(pattern.match, (ROOT / "reports/backtest.md").open()) if m]
    data = np.array(rows, dtype=float)
    if len(data) != 224:
        sys.exit(f"expected 224 meetings in reports/backtest.md, found {len(data)}")
    return data[:, 0], data[:, 1], data[:, 2]


def read_loadings() -> tuple[list[str], np.ndarray]:
    """Maturity labels and the level, slope and curvature loadings from the PCA report."""
    pattern = re.compile(r"\| (\d+[MY]) \| (-?[\d.]+) \| (-?[\d.]+) \| (-?[\d.]+) \|")
    rows = [m.groups() for m in map(pattern.match, (ROOT / "reports/curve_pca.md").open()) if m]
    if len(rows) != 9:
        sys.exit(f"expected 9 maturities in reports/curve_pca.md, found {len(rows)}")
    return [r[0] for r in rows], np.array([r[1:] for r in rows], dtype=float)


def text(x: float, y: float, s: str, size: float = 10, anchor: str = "middle", **extra: str) -> str:
    attrs = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in extra.items())
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" '
        f'fill="{INK}" {attrs}>{s}</text>'
    )


def el(tag: str, **attrs: object) -> str:
    """One self-closing SVG element. Floats get one decimal; underscores become hyphens."""
    parts = []
    for key, value in attrs.items():
        shown = f"{value:.1f}" if isinstance(value, float) else str(value)
        parts.append(f'{key.rstrip("_").replace("_", "-")}="{shown}"')
    return f"<{tag} {' '.join(parts)}/>"


def frame(left: float, top: float, w: float, h: float) -> str:
    """The thin grey box around a plot area."""
    return el(
        "rect", x=left, y=top, width=w, height=h, fill="none", stroke="#9aa0a8", stroke_width="0.8"
    )


def rotated_label(x: float, y: float, s: str) -> str:
    """A y-axis title, turned to read bottom to top."""
    return (
        f'<text transform="translate({x:.1f},{y:.1f}) rotate(-90)" font-size="9.5" '
        f'text-anchor="middle" fill="{INK}">{s}</text>'
    )


def svg(width: int, height: float, body: list[str]) -> str:
    head = (
        f'<svg viewBox="0 0 {width} {height:.0f}" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="{FONT}">'
    )
    return head + "\n".join(body) + "</svg>"


def scatter_panel(x: np.ndarray, y: np.ndarray, left: float, title: str) -> str:
    """One scatter panel: tone shift on x, yield move in bps on y, with the OLS line."""
    top, w, h = 30.0, 270.0, 200.0
    xlo, xhi, ylo, yhi = -1.3, 1.3, -30.0, 30.0

    def px(v: float) -> float:
        return left + (v - xlo) / (xhi - xlo) * w

    def py(v: float) -> float:
        return top + (yhi - v) / (yhi - ylo) * h

    out = [text(left + w / 2, top - 12, title, 10.5, font_weight="bold")]
    # Gridlines and tick labels.
    for v in (-30, -20, -10, 0, 10, 20, 30):
        colour = "#c9ccd1" if v == 0 else "#ececec"
        out.append(
            el("line", x1=left, x2=left + w, y1=py(v), y2=py(v), stroke=colour, stroke_width="0.8")
        )
        out.append(text(left - 6, py(v) + 3.5, minus(str(v)), 9, "end", fill_opacity="0.75"))
    for v in (-1.0, -0.5, 0.0, 0.5, 1.0):
        colour = "#c9ccd1" if v == 0 else "#ececec"
        out.append(
            el("line", x1=px(v), x2=px(v), y1=top, y2=top + h, stroke=colour, stroke_width="0.8")
        )
        label = minus(f"{v:g}")
        out.append(text(px(v), top + h + 14, label, 9))
    out.append(frame(left, top, w, h))
    # Points: translucent, so the many meetings with no tone change show as a dark column at 0.
    for xi, yi in zip(x, y, strict=True):
        out.append(el("circle", cx=px(xi), cy=py(yi), r="2.6", fill=NAVY, fill_opacity="0.32"))
    slope, intercept = np.polyfit(x, y, 1)
    out.append(
        f'<line x1="{px(xlo):.1f}" y1="{py(intercept + slope * xlo):.1f}" x2="{px(xhi):.1f}" '
        f'y2="{py(intercept + slope * xhi):.1f}" stroke="{RUST}" stroke-width="1.6"/>'
    )
    r = float(np.corrcoef(x, y)[0, 1])
    out.append(
        text(
            left + 8,
            top + 15,
            f"r = {r:.2f},  slope = {slope:.2f} bp per unit",
            9,
            "start",
            font_style="italic",
        )
    )
    out.append(
        text(
            left + w / 2,
            top + h + 30,
            "Tone shift (this statement minus the previous one)",
            9.5,
        )
    )
    return "\n".join(out)


def figure_scatter() -> str:
    shift, same, nxt = read_meetings()
    body = [
        scatter_panel(shift, same, 60, "Same day"),
        scatter_panel(shift, nxt, 390, "Next day"),
        rotated_label(18, 130, "Move in the 2-year yield (bps)"),
    ]
    return svg(680, 270, body)


def figure_loadings() -> str:
    labels, load = read_loadings()
    left, top, w, h = 44.0, 10.0, 340.0, 150.0
    ylo, yhi = -0.7, 0.5
    step = w / (len(labels) - 1)

    def py(v: float) -> float:
        return top + (yhi - v) / (yhi - ylo) * h

    out: list[str] = []
    # Shade the 2-year, the maturity the backtest uses, to show it sits near the slope pivot.
    i2 = labels.index("2Y")
    out.append(
        el(
            "rect",
            x=left + i2 * step - 11,
            y=top,
            width="22",
            height=h,
            fill=NAVY,
            fill_opacity="0.07",
        )
    )
    for v in (-0.6, -0.4, -0.2, 0.0, 0.2, 0.4):
        colour = "#c9ccd1" if abs(v) < 1e-9 else "#ececec"
        out.append(
            el("line", x1=left, x2=left + w, y1=py(v), y2=py(v), stroke=colour, stroke_width="0.8")
        )
        out.append(text(left - 6, py(v) + 3.5, minus(f"{v:.1f}"), 9, "end", fill_opacity="0.75"))
    for i, lab in enumerate(labels):
        out.append(text(left + i * step, top + h + 14, lab, 9))
    out.append(frame(left, top, w, h))
    styles = [
        ("Level, 77.5%", NAVY, ""),
        ("Slope, 12.9%", RUST, ""),
        ("Curvature, 5.3%", GREY, "4 3"),
    ]
    for j, (name, colour, dash) in enumerate(styles):
        pts = " ".join(f"{left + i * step:.1f},{py(v):.1f}" for i, v in enumerate(load[:, j]))
        line = {"stroke": colour, "stroke_width": "1.7", "stroke_dasharray": dash or "none"}
        out.append(el("polyline", points=pts, fill="none", **line))
        for i, v in enumerate(load[:, j]):
            out.append(el("circle", cx=left + i * step, cy=py(v), r="2.2", fill=colour))
        # Legend in one row under the axis, with the share of daily variance each explains.
        lx = left + 8 + j * 112
        ly = top + h + 34
        out.append(el("line", x1=lx, x2=lx + 20, y1=ly, y2=ly, **line))
        out.append(text(lx + 25, ly + 3.5, name, 9, "start"))
    out.append(rotated_label(12, top + h / 2, "Loading"))
    return svg(392, top + h + 44, out)


def main() -> None:
    html = (HERE / "note.html").read_text()
    html = html.replace("{{FIGURE_SCATTER}}", figure_scatter()).replace(
        "{{FIGURE_LOADINGS}}", figure_loadings()
    )
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "note.html"
        page.write_text(html)
        # A throwaway profile keeps headless Chrome apart from any Chrome already open.
        subprocess.run(
            [
                CHROME,
                "--headless=new",
                "--disable-gpu",
                f"--user-data-dir={tmp}/profile",
                "--no-pdf-header-footer",
                f"--print-to-pdf={OUT_PDF}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
    print(f"wrote {OUT_PDF.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
