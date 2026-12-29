"""Turn the raw API captures into the published CSV files.

The raw captures contain attacker-written pages, so they stay out of the repository. Run
scripts/collect.py first to make a fresh set in raw/, then:

    python scripts/build_data.py raw/ data/

Addresses are written defanged and without their path.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from starbait import classify, lure  # noqa: E402

DAY = "2026-12-29"
INSTALLER = re.compile(r"https?://((?:software|file|windows)-installer\.[a-z]+)/v1/", re.I)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def text(blob: dict | None) -> str:
    return (blob or {}).get("text") or ""


def scripts(repo: dict) -> str:
    entries = (repo.get("a") or {}).get("entries") or []
    return "\n".join(text(e.get("object")) for e in entries if e["name"].endswith(".js"))


def host_of(html: str, js: str = "") -> str:
    """Host the page currently builds its command from, defanged."""
    link = lure.decode_link(html)
    if link:
        return lure.defang(link.split("/")[2])
    match = INSTALLER.search(js)
    return lure.defang(match[1]) if match else ""


def write(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(path, len(rows))


def main(raw: Path, out: Path) -> None:
    snapshot = list(csv.DictReader((raw / "snapshot.csv").open(encoding="utf-8")))
    meta = {r["q"]: r["d"] for r in load(raw / "all.json")["rows"]}
    pages = load(raw / "pages.json")
    band = load(raw / "w2.json")
    base = load(raw / "base.json")
    blocked = {r["name"].lower() for r in load(raw / "blocklist.json")["repos"]}

    write(out / f"github-500plus-{DAY}.csv", list(snapshot[0]), snapshot)

    lures = []
    for wave, observed, items in (
        ("2026-12-13", pages["fetched_at"], pages["rows"]),
        ("2026-12-22", band["fetched_at"], band["rows"]),
    ):
        for item in items:
            page, js = item["d"], scripts(item["d"])
            html = text(page.get("h0"))
            findings = {s.id for s in lure.page_findings(html) + lure.page_findings(js)}
            if not findings:
                continue
            info = meta.get(item["q"]) or page
            history = info["defaultBranchRef"]["target"]["history"]
            older = [host_of(text(page.get(k))) for k in ("h1", "h2", "h3")]
            current = host_of(html, js)
            created = classify.parse_time(info["createdAt"])
            owner = classify.parse_time(info["owner"]["createdAt"])
            lures.append(
                {
                    "repo": item["q"],
                    "wave": wave,
                    "stars": info["stargazerCount"],
                    "forks": info["forkCount"],
                    "watchers": info["watchers"]["totalCount"],
                    "language": (info["primaryLanguage"] or {}).get("name", ""),
                    "repo_created_at": info["createdAt"],
                    "owner_created_at": info["owner"]["createdAt"],
                    "owner_age_days": f"{(created - owner).total_seconds() / 86400:.2f}",
                    "owner_followers": info["owner"]["followers"]["totalCount"],
                    "commits": history["totalCount"],
                    "releases": info["releases"]["totalCount"],
                    "archived": int(info["isArchived"]),
                    "obfuscated_command": int("obfuscated_command" in findings),
                    "link_in": "meta" if lure.decode_link(html) else "script",
                    "current_host": current,
                    "earlier_host": next((h for h in older if h and h != current), ""),
                    "on_upstar_blocklist": int(item["q"].lower() in blocked),
                    "observed_at": observed[:19] + "Z",
                }
            )
    write(out / f"lure-repos-{DAY}.csv", list(lures[0]), lures)

    flagged = {r["repo"] for r in lures}
    controls = []
    groups = [("new_500plus", r["repo"], meta[r["repo"]]) for r in snapshot]
    groups += [(base["strata"][r["q"]], r["q"], r["d"]) for r in base["rows"] if r["d"]]
    seen = set()
    for stratum, name, info in groups:
        if name in flagged or name in seen or not info:
            continue
        seen.add(name)
        controls.append(
            {
                "repo": name,
                "stratum": stratum,
                "stars": info["stargazerCount"],
                "forks": info["forkCount"],
                "watchers": info["watchers"]["totalCount"],
                "repo_created_at": info["createdAt"],
                "owner_created_at": info["owner"]["createdAt"],
            }
        )
    write(out / f"controls-{DAY}.csv", list(controls[0]), controls)

    names = sorted({r["repo"].lower() for r in lures})
    listing = out.parent / "src" / "starbait" / "data" / "known_lures.txt"
    listing.write_text(
        f"# Repositories that carried the lure page on {DAY}. Source: data/lure-repos-{DAY}.csv\n"
        + "\n".join(names)
        + "\n",
        encoding="utf-8",
    )
    print(listing, len(names))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
