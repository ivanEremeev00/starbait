"""Draw charts/dec13-14-spike.svg from the snapshot CSV.

    python scripts/make_chart.py

With Google Chrome installed, --png also renders the 1200x630 PNG. --fonts DIR points to a folder
with newsreader and inter woff2 files for that render; without it, system fonts are used.
"""

from __future__ import annotations

import argparse
import base64
import csv
import subprocess
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAPER, INK, MUTED, RULE = "#FAF9F6", "#1A1918", "#5C5A54", "#E4E0D8"
CONTEXT, ACCENT = "#A9A59B", "#C23B4B"
SERIF = "Newsreader, Georgia, 'Times New Roman', serif"
SANS = "Inter, 'Helvetica Neue', Arial, sans-serif"
LEFT, RIGHT, TOP, BASE = 92, 1144, 216, 526
Y_MAX, BAR = 450, 22


def y(value: float) -> float:
    return BASE - value / Y_MAX * (BASE - TOP)


def column(x: float, low: float, high: float, color: str) -> str:
    """A bar segment: rounded at the data end, square at the bottom."""
    top, bottom = y(high), y(low)
    r = min(4.0, bottom - top)
    return (
        f'<path fill="{color}" d="M{x:.1f} {bottom:.1f}V{top + r:.1f}Q{x:.1f} {top:.1f} '
        f"{x + r:.1f} {top:.1f}H{x + BAR - r:.1f}Q{x + BAR:.1f} {top:.1f} {x + BAR:.1f} "
        f'{top + r:.1f}V{bottom:.1f}Z"/>'
    )


def text(x, y_, body, size=15, color=MUTED, font=SANS, anchor="start", weight=400) -> str:
    return (
        f'<text x="{x}" y="{y_}" font-family="{font}" font-size="{size}" fill="{color}" '
        f'text-anchor="{anchor}" font-weight="{weight}" stroke="{PAPER}" stroke-width="6" '
        f'paint-order="stroke">{body}</text>'
    )


def build() -> str:
    path = ROOT / "data" / "github-500plus-2026-12-29.csv"
    with path.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    cluster = [r for r in rows if r["in_cluster"] == "1"]
    lure = Counter(r["created_at"][:10] for r in cluster)
    other = Counter(r["created_at"][:10] for r in rows if r["in_cluster"] == "0")
    stars = sum(int(r["stars"]) for r in cluster)
    forks = sum(int(r["forks"]) for r in cluster)
    days = [date(2026, 11, 29) + timedelta(days=i) for i in range(30)]
    slot = (RIGHT - LEFT) / len(days)

    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" height="630" '
        'role="img" aria-labelledby="t d">',
        f'<title id="t">{len(cluster)} of {len(rows):,} new GitHub repositories with 500 or more '
        "stars were created in one 24-hour window</title>",
        '<desc id="d">Column chart by creation date, November 29 to December 28, 2026. A typical '
        f"day has about 14 repositories. December 13 has {lure['2026-12-13']} and December 14 has "
        f"{lure['2026-12-14']} from one cluster.</desc>",
        f'<rect width="1200" height="630" fill="{PAPER}"/>',
        text(56, 70, f"{len(cluster)} of {len(rows):,} new GitHub repos with 500+ stars",
             40, INK, SERIF, weight=500),
        text(56, 116, "were created in the same 24 hours", 40, INK, SERIF, weight=500),
        text(56, 152, "Repositories created since Nov 29, 2026 that had 500+ stars on Dec 29, "
             "by day of creation", 17),
        f'<rect x="56" y="174" width="12" height="12" rx="2" fill="{ACCENT}"/>',
        text(75, 185, "Carries the same fake install page"),
        f'<rect x="338" y="174" width="12" height="12" rx="2" fill="{CONTEXT}"/>',
        text(357, 185, "All other repositories"),
    ]  # fmt: skip
    for tick in range(0, 401, 100):
        out.append(
            f'<path d="M{LEFT} {y(tick):.1f}H{RIGHT}" stroke="{INK if tick == 0 else RULE}" '
            'stroke-width="1"/>'
        )
        out.append(text(LEFT - 12, round(y(tick) + 5, 1), tick, 14, anchor="end"))
    gap = 2 / (BASE - TOP) * Y_MAX
    for i, day in enumerate(days):
        x = LEFT + i * slot + (slot - BAR) / 2
        key = day.isoformat()
        n, bad = other[key], lure[key]
        if n:
            out.append(column(x, 0, n, CONTEXT))
        if bad:
            out.append(column(x, n + gap, n + bad, ACCENT))
        if i % 7 == 0 or key == "2026-12-13":
            out.append(text(round(x + BAR / 2, 1), BASE + 24, f"{day:%b} {day.day}", 14,
                            anchor="middle"))  # fmt: skip
    right = LEFT + 16 * slot + 14
    out += [
        text(right, 252, f"{len(cluster)} repos, {stars:,} stars", 27, INK, SERIF, weight=500),
        text(right, 280, f"and {forks} forks between them", 27, INK, SERIF, weight=500),
        text(right, 312, "868 different owners, each account under a week old.", 16),
        text(right, 335, "Each repo sits between 640 and 684 stars.", 16),
    ]
    x22 = LEFT + 23 * slot + slot / 2
    out += [
        text(right + 130, 420, "Not shown: 670 more with the same page,", 15, INK),
        text(right + 130, 441, "created Dec 22, waiting at 455 to 490 stars.", 15, INK),
        f'<path d="M{x22:.1f} 452V{y(20):.1f}" stroke="{MUTED}" stroke-width="1.5" '
        'stroke-dasharray="6 4"/>',
        f'<path d="M56 576H1144" stroke="{RULE}" stroke-width="1"/>',
        text(56, 603, "Source: GitHub API, Dec 29, 2026. Data and method: "
             "github.com/ivanEremeev00/starbait", 14),
        text(1144, 603, "TG Harbor", 14, anchor="end"),
        "</svg>",
    ]  # fmt: skip
    return "\n".join(out) + "\n"


def render_png(svg: str, target: Path, fonts: Path | None) -> None:
    css = ""
    for family, prefix in (("Newsreader", "newsreader-latin-opsz"), ("Inter", "inter-latin-wght")):
        for file in sorted(fonts.glob(f"{prefix}*normal.woff2")) if fonts else []:
            data = base64.b64encode(file.read_bytes()).decode()
            css += (
                f"@font-face{{font-family:{family};font-weight:100 900;"
                f"src:url(data:font/woff2;base64,{data})}}"
            )
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "chart.html"
        page.write_text(
            f"<!doctype html><meta charset=utf-8><style>{css}body{{margin:0}}svg{{display:block}}"
            f"</style>{svg}",
            encoding="utf-8",
        )
        subprocess.run(
            ["google-chrome", "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--virtual-time-budget=2000", "--window-size=1200,630",
             f"--user-data-dir={folder}/profile", f"--screenshot={target}", page.as_uri()],
            check=True, capture_output=True, timeout=60,
        )  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the launch chart.")
    parser.add_argument("--png", action="store_true")
    parser.add_argument("--fonts", type=Path)
    args = parser.parse_args()
    svg = build()
    (ROOT / "charts").mkdir(exist_ok=True)
    (ROOT / "charts" / "dec13-14-spike.svg").write_text(svg, encoding="utf-8")
    if args.png:
        render_png(svg, ROOT / "charts" / "dec13-14-spike.png", args.fonts)


if __name__ == "__main__":
    main()
