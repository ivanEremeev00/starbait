"""Collect a fresh set of raw API captures for scripts/build_data.py.

    python scripts/collect.py raw/ --date 2026-12-29

Needs the GitHub CLI, signed in. Read-only: it asks api.github.com for metadata and for the text of
repository files. It never opens a repository's website, runs a file, or contacts another host,
apart from Upstar's public blocklist. The captures hold hostile text, so keep them out of git.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

BLOCKLIST = "https://upstar.dev/blocklist.json"
FACTS = """nameWithOwner createdAt pushedAt isArchived description homepageUrl stargazerCount
forkCount watchers{totalCount} primaryLanguage{name} releases{totalCount}
owner{__typename login ... on User{createdAt followers{totalCount}} ... on Organization{createdAt}}
defaultBranchRef{target{... on Commit{history(first:30){totalCount nodes{committedDate message}}}}}
"""
PAGE = " ".join(
    f'h{i}:object(expression:"HEAD{f"~{i}" if i else ""}:docs/index.html"){{... on Blob{{text}}}}'
    for i in range(4)
) + (
    ' a:object(expression:"HEAD:docs/assets"){... on Tree{entries{name object{... on Blob{text}}}}}'
)
CONTROLS = {
    "awesome": "awesome in:name stars:>=500",
    "mirror": "mirror in:description stars:>=500",
    "lists": "topic:awesome-list stars:500..2000",
    "old500": "created:2015-01-01..2022-12-31 stars:500..560",
    "new2026": "created:2026-01-01..2026-10-31 stars:500..700",
    "dotfiles": "topic:dotfiles stars:>=300",
    "books": "topic:book stars:>=500",
    "fresh_nov": "created:2026-11-01..2026-11-27 stars:>=500",
}


def api(*args: str) -> dict:
    for attempt in range(5):
        done = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
        try:
            data = json.loads(done.stdout)
            if "items" in data or "data" in data:
                return data
        except ValueError:
            pass
        time.sleep(4 * (attempt + 1))
    raise SystemExit(f"GitHub API kept failing: {done.stderr.strip()[:300]}")


def search(query: str, pages: int = 10) -> list[dict]:
    items: list[dict] = []
    for page in range(1, pages + 1):
        data = api("-X", "GET", "search/repositories", "-f", f"q={query}",
                   "-f", "per_page=100", "-f", f"page={page}")  # fmt: skip
        items += data["items"]
        if len(items) >= min(data["total_count"], 1000):
            break
    return items


def search_all(queries: list[str], pages: int = 10) -> list[list[dict]]:
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(lambda query: search(query, pages), queries))


def details(names: list[str], fields: str, batch: int) -> dict:
    def one(start: int) -> list[dict]:
        chunk = names[start : start + batch]
        parts = []
        for i, name in enumerate(chunk):
            owner, repo = map(json.dumps, name.split("/"))
            parts.append(f"r{i}:repository(owner:{owner},name:{repo}){{{fields}}}")
        data = api("graphql", "-f", f"query=query{{{' '.join(parts)}}}")["data"]
        return [{"q": name, "d": data.get(f"r{i}")} for i, name in enumerate(chunk)]

    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    with ThreadPoolExecutor(8) as pool:
        rows = [row for rows in pool.map(one, range(0, len(names), batch)) for row in rows]
    return {"fetched_at": stamp, "rows": rows}


def save(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")
    print(path, len(data.get("rows", [])), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect raw captures.")
    parser.add_argument("raw", type=Path)
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(UTC).date())
    args = parser.parse_args()
    args.raw.mkdir(parents=True, exist_ok=True)

    start = args.date - timedelta(days=30)
    found: dict[str, dict] = {}
    slices = []
    for offset in range(0, 31, 5):  # five-day slices stay under the 1,000-result limit
        a, b = start + timedelta(days=offset), start + timedelta(days=offset + 4)
        slices.append(f"created:{a}..{b} stars:>=500")
    for items in search_all(slices):
        found |= {item["full_name"]: item for item in items}
    rows = []
    for item in sorted(found.values(), key=lambda i: -i["stargazers_count"]):
        ratio = item["forks_count"] / item["stargazers_count"]
        cluster = (
            item["created_at"][:10] in ("2026-12-13", "2026-12-14")
            and item["language"] == "Rust"
            and ratio < 0.005
        )
        rows.append(
            {
                "repo": item["full_name"],
                "stars": item["stargazers_count"],
                "forks": item["forks_count"],
                "open_issues": item["open_issues_count"],
                "created_at": item["created_at"],
                "pushed_at": item["pushed_at"],
                "language": item["language"] or "",
                "fork_star_ratio": round(ratio, 4),
                "in_cluster": int(cluster),
            }
        )
    with (args.raw / "snapshot.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("snapshot", len(rows), flush=True)

    save(args.raw / "all.json", details([r["repo"] for r in rows], FACTS, 25))
    cluster_names = [r["repo"] for r in rows if r["in_cluster"]]
    save(args.raw / "pages.json", details(cluster_names, FACTS + PAGE, 12))

    bands = ("350..459", "460..469", "470..474", "475..479", "480..499")
    queries = [f"created:2026-12-20..{args.date} forks:0..2 stars:{stars}" for stars in bands]
    band = {item["full_name"] for items in search_all(queries) for item in items}
    save(args.raw / "w2.json", details(sorted(band), FACTS + PAGE, 12))

    strata: dict[str, str] = {}
    for label, items in zip(CONTROLS, search_all(list(CONTROLS.values()), pages=1), strict=True):
        for item in items:
            strata.setdefault(item["full_name"], label)
    save(args.raw / "base.json", {"strata": strata, **details(list(strata), FACTS, 25)})

    request = urllib.request.Request(BLOCKLIST, headers={"User-Agent": "starbait-research"})
    with urllib.request.urlopen(request, timeout=30) as response:
        (args.raw / "blocklist.json").write_bytes(response.read())


if __name__ == "__main__":
    main()
