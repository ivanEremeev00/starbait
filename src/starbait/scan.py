"""Reproduce the scan of newly popular repositories from GitHub search alone."""

from __future__ import annotations

import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from . import classify
from .classify import ANOMALY, HIGH, OK, Facts
from .github import Client, GitHubError, RateLimited

STAMP = "%Y-%m-%dT%H:%M:%SZ"
SEARCH_CAP = 1000  # GitHub returns at most 1,000 results per query


def _search(client: Client, query: str, page: int) -> dict:
    """One search page, waiting out the per-minute search limit when it is short."""
    for attempt in range(4):
        try:
            return client.search(query, page)
        except RateLimited as error:
            wait = (error.reset or time.time() + 60) - time.time() + 1
            if attempt == 3 or wait > 90:
                raise
            print(f"search limit reached, waiting {max(wait, 1):.0f}s", file=sys.stderr)
            time.sleep(max(wait, 1))
    raise AssertionError("unreachable")


def _from_item(item: dict) -> Facts:
    return Facts(
        repo=item["full_name"],
        stars=item["stargazers_count"],
        forks=item["forks_count"],
        created_at=classify.parse_time(item["created_at"]),
        language=item.get("language"),
    )


def _collect(
    client: Client, start: datetime, end: datetime, min_stars: int, into: dict[str, Facts]
) -> None:
    query = f"created:{start:{STAMP}}..{end:{STAMP}} stars:>={min_stars}"
    first = _search(client, query, 1)
    total = first["total_count"]
    if total > SEARCH_CAP:
        if end - start < timedelta(minutes=2):
            raise GitHubError("too many results in one two-minute window")
        middle = (start + (end - start) / 2).replace(microsecond=0)
        _collect(client, start, middle, min_stars, into)
        _collect(client, middle + timedelta(seconds=1), end, min_stars, into)
        return
    with ThreadPoolExecutor(4) as pool:
        rest = pool.map(lambda p: _search(client, query, p), range(2, -(-total // 100) + 1))
        pages = [first, *rest]
    for page in pages:
        if page.get("incomplete_results"):
            print("warning: GitHub returned incomplete search results", file=sys.stderr)
        for item in page["items"]:
            into[item["full_name"]] = _from_item(item)


def from_github(client: Client, days: int, min_stars: int) -> list[Facts]:
    end = datetime.now(UTC).replace(microsecond=0)
    start = (end - timedelta(days=days)).replace(hour=0, minute=0, second=0)
    found: dict[str, Facts] = {}
    _collect(client, start, end, min_stars, found)
    return list(found.values())


def from_csv(path: str) -> list[Facts]:
    with open(path, newline="", encoding="utf-8") as handle:
        return [
            Facts(
                repo=row["repo"],
                stars=int(row["stars"]),
                forks=int(row["forks"]),
                created_at=classify.parse_time(row["created_at"]),
                language=row["language"] or None,
            )
            for row in csv.DictReader(handle)
        ]


def summarize(rows: list[Facts]) -> dict:
    """Tier every row. Burst members are HIGH; other near-zero-fork rows are only ANOMALY."""
    bursts = classify.find_bursts(rows)
    in_burst = {row.repo for burst in bursts for row in burst}
    out = []
    for row in sorted(rows, key=lambda r: (-r.stars, r.repo)):
        if row.repo in in_burst:
            tier = HIGH
        elif classify.near_zero_forks(row.stars, row.forks):
            tier = ANOMALY
        else:
            tier = OK
        out.append(
            {
                "repo": row.repo,
                "tier": tier,
                "stars": row.stars,
                "forks": row.forks,
                "language": row.language,
                "created_at": f"{row.created_at:{STAMP}}",
            }
        )
    total = len(rows)
    burst_stars = sum(row.stars for burst in bursts for row in burst)
    return {
        "schema": 1,
        "total": total,
        "total_stars": sum(r.stars for r in rows),
        "in_bursts": len(in_burst),
        "burst_share": round(len(in_burst) / total, 4) if total else 0.0,
        "burst_stars": burst_stars,
        "bursts": [
            {
                "size": len(burst),
                "stars": sum(r.stars for r in burst),
                "language": burst[0].language,
                "first_created_at": f"{burst[0].created_at:{STAMP}}",
                "last_created_at": f"{burst[-1].created_at:{STAMP}}",
            }
            for burst in bursts
        ],
        "repos": out,
    }
