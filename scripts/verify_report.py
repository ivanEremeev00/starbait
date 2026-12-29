"""Recompute the numbers in README.md and REPORT.md that come from the CSV files in data/.

    python scripts/verify_report.py

Needs only Python 3.11+. Exits 1 if a published number no longer matches.
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from starbait import classify  # noqa: E402
from starbait.scan import from_csv  # noqa: E402

DAY = "2026-12-29"
NOW = datetime(2026, 12, 29, tzinfo=UTC)
# Vendor prefixes used to separate audio-plugin names from everything else in the Dec 22 wave.
AUDIO = re.compile(
    r"^(2caudio|air-music-tech|arturia|audio-ease|camel-audio|cherry-audio|cytomic|dmg-audio|"
    r"eventide|exponential-audio|fabfilter|gforce|ik-multimedia|image-line|izotope|klanghelm|"
    r"knif-audio|kv331|lennardigital|lexicon|liquid-sonics|oeksound|plugin-alliance|refx|relab|"
    r"reveal-sound|softube|soundtoys|spectrasonics|synapse-audio|tokyo-dawn|tone2|u-he|"
    r"universal-audio|valhalla|vengeance|waldorf|waves|xfer)"
)
NOT_DEV_TOOLS = {"lossless-scaling"}  # a gaming utility
failures = 0


def read(name: str) -> list[dict]:
    with (ROOT / "data" / f"{name}-{DAY}.csv").open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def show(label: str, actual, expected) -> None:
    global failures
    ok = actual == expected
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {actual}" + ("" if ok else f" != {expected}"))


def total(rows: list[dict], key: str) -> int:
    return sum(int(r[key]) for r in rows)


def tier(row: dict) -> str:
    facts = classify.Facts(
        repo=row["repo"],
        stars=int(row["stars"]),
        forks=int(row["forks"]),
        watchers=int(row["watchers"]),
        created_at=classify.parse_time(row["repo_created_at"]),
        owner_created_at=classify.parse_time(row["owner_created_at"]),
    )
    return classify.tier(classify.signals(facts, NOW))


def main() -> int:
    snap = read("github-500plus")
    cluster = [r for r in snap if r["in_cluster"] == "1"]
    rest = [r for r in snap if r["in_cluster"] == "0"]
    print("# Snapshot of new repositories with 500+ stars")
    show("repositories", len(snap), 1284)
    show("cluster", len(cluster), 868)
    show("share", f"{len(cluster) / len(snap):.1%}", "67.6%")
    show("cluster stars", total(cluster, "stars"), 573666)
    stars = sorted(int(r["stars"]) for r in cluster)
    show("cluster star range and median", (stars[0], median(stars), stars[-1]), (640, 661, 684))
    show("cluster forks in total", total(cluster, "forks"), 3)
    show("cluster owners", len({r["repo"].split("/")[0] for r in cluster}), 868)
    created = sorted(r["created_at"] for r in cluster)
    show("created from", created[0], "2026-12-13T00:52:37Z")
    show("created to", created[-1], "2026-12-14T00:47:35Z")
    show("others", len(rest), 416)
    show("others with near-zero forks", sum(
        classify.near_zero_forks(int(r["stars"]), int(r["forks"])) for r in rest), 21)  # fmt: skip
    daily = Counter(r["created_at"][:10] for r in rest)
    show("others per day, median", median(daily.values()), 13)
    bursts = classify.find_bursts(from_csv(str(ROOT / "data" / f"github-500plus-{DAY}.csv")))
    show("bursts found by the tool", [len(b) for b in bursts], [868])
    show("same set", {r.repo for r in bursts[0]} == {r["repo"] for r in cluster}, True)

    lures = read("lure-repos")
    first = [r for r in lures if r["wave"] == "2026-12-13"]
    second = [r for r in lures if r["wave"] == "2026-12-22"]
    print("# Repositories with a lure page")
    show("all", len(lures), 1538)
    show("cluster repositories with the page", len(first), 868)
    show("Dec 22 wave", len(second), 670)
    show(
        "same set as the cluster", {r["repo"] for r in first} == {r["repo"] for r in cluster}, True
    )
    show("obfuscated command", total(lures, "obfuscated_command"), 1538)
    stars = sorted(int(r["stars"]) for r in second)
    show("Dec 22 star range", (stars[0], median(stars), stars[-1]), (455, 474, 490))
    show("Dec 22 stars", total(second, "stars"), 317313)
    show("snapshot plus Dec 22 stars", 573666 + total(second, "stars"), 890979)
    show("labelled Rust", sum(r["language"] == "Rust" for r in lures), 1538)
    show("different owners", len({r["repo"].split("/")[0].lower() for r in lures}), 1538)
    show("watchers", Counter(r["watchers"] for r in lures), {"0": 1536, "1": 2})
    ages = sorted(float(r["owner_age_days"]) for r in lures)
    show("owner age in days", (ages[0], ages[-1]), (0.08, 7.21))
    show("archived", total(lures, "archived"), 0)
    show("current host", Counter(r["current_host"] for r in lures),
         {"software-installer[.]cc": 1102, "file-installer[.]cc": 436})  # fmt: skip
    show("used the older host before", sum(
        r["earlier_host"] == "file-installer[.]cc" for r in lures), 1016)  # fmt: skip
    show("where the link is", Counter(r["link_in"] for r in lures), {"meta": 1452, "script": 86})
    show("on Upstar's list, both waves", total(lures, "on_upstar_blocklist"), 1023)
    show("on Upstar's list, Dec 13", total(first, "on_upstar_blocklist"), 655)
    show("on Upstar's list, Dec 22", total(second, "on_upstar_blocklist"), 368)
    names = [r["repo"].split("/")[1] for r in second]
    tools = [n for n in names if not AUDIO.match(n) and n not in NOT_DEV_TOOLS]
    show("Dec 22 names of AI and developer tools", len(tools), 192)

    controls = read("controls")
    print("# Rule check on statistics alone (no page, no known list)")
    show("lures rated HIGH", sum(tier(r) == classify.HIGH for r in lures), 1538)
    show("controls", len(controls), 1214)
    old = [r for r in controls if r["stratum"] != "new_500plus"]
    new = [r for r in controls if r["stratum"] == "new_500plus"]
    show("sampled controls rated HIGH, ANOMALY",
         (len(old), *(sum(tier(r) == t for r in old) for t in (classify.HIGH, classify.ANOMALY))),
         (798, 0, 5))  # fmt: skip
    show("other new 500+ rated HIGH, ANOMALY",
         (len(new), *(sum(tier(r) == t for r in new) for t in (classify.HIGH, classify.ANOMALY))),
         (416, 4, 27))  # fmt: skip
    print(f"\n{failures} mismatch(es)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
