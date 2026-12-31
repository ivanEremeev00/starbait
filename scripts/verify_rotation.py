"""Audit the Dec 31 rotation using only api.github.com. Needs a signed-in GitHub CLI.

    python scripts/verify_rotation.py /path/to/verification.json

The summary links to local JSONL receipts with immutable commit IDs. Neither output contains
page text or install paths. Only repository-level NOT_FOUND errors count as unavailable.
"""

from __future__ import annotations

import csv
import hashlib
import http.client
import json
import re
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from starbait.lure import decode_link, defang  # noqa: E402

SNAPSHOT = ROOT / "data/lure-repos-2026-12-29.csv"
REGISTERED = "2026-12-31T15:59:36Z"
NEW_HOST = "filecenter[.]cc"
META = """
pushedAt defaultBranchRef {target {... on Commit {oid history(first:40,
since:"2026-12-31T00:00:00Z",until:"2026-12-31T23:59:59Z") {
pageInfo {hasNextPage} nodes {oid committedDate messageHeadline parents(first:1) {nodes {oid}}}
}}}}
"""
SCRIPT_URL = re.compile(r"""\binstallUrl\s*:\s*["']https?://([a-z0-9.-]+)(?::\d+)?/""", re.I)


def query(fields, token):
    parts = []
    for i, (name, selection) in enumerate(fields):
        owner, repo = map(json.dumps, name.split("/"))
        parts.append(f"r{i}:repository(owner:{owner},name:{repo}){{{selection}}}")
    payload = json.dumps({"query": "{" + "\n".join(parts) + "}"})
    for attempt in range(4):
        conn = http.client.HTTPSConnection("api.github.com", timeout=60)
        try:
            conn.request(
                "POST",
                "/graphql",
                payload,
                {
                    "Authorization": "Bearer " + token,
                    "User-Agent": "starbait-rotation-audit",
                    "Content-Type": "application/json",
                },
            )
            response = conn.getresponse()
            body = response.read()
            if response.status != 200:
                raise RuntimeError(f"GitHub HTTP {response.status}")
            result = json.loads(body)
            absent = set()
            for error in result.get("errors", []):
                path = error.get("path", [])
                if error.get("type") != "NOT_FOUND" or len(path) != 1:
                    raise RuntimeError(f"GraphQL {error.get('type')} at {path}")
                absent.add(path[0])
            rows = []
            for i, (name, _) in enumerate(fields):
                alias = f"r{i}"
                value = result["data"][alias]
                if (value is None) != (alias in absent):
                    raise RuntimeError(f"Ambiguous repository status for {name}")
                rows.append((name, value))
            return rows
        except (OSError, http.client.HTTPException, RuntimeError):
            if attempt == 3:
                raise
            time.sleep(2**attempt)
        finally:
            conn.close()


def fetch(fields, token, size):
    chunks = [fields[i : i + size] for i in range(0, len(fields), size)]
    with ThreadPoolExecutor(4) as pool:
        return dict(pair for rows in pool.map(lambda c: query(c, token), chunks) for pair in rows)


def blob(rev, path):
    return f"object(expression:{json.dumps(rev + ':' + path)})"


class InstallMeta(HTMLParser):
    """Read only the install-link field. Pages also carry social and configuration URLs."""

    link: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "meta" and dict(attrs).get("name") == "install-link":
            link = decode_link(self.get_starttag_text())
            if not link or self.link is not None:
                raise ValueError("Malformed or repeated install-link metadata")
            self.link = link


def hosts_for(revisions, token):
    fields = [
        (
            name,
            " ".join(
                f"c{rev}:{blob(rev, 'docs/index.html')}{{... on Blob{{text}}}}" for rev in revs
            ),
        )
        for name, revs in revisions.items()
    ]
    hosts = {}
    fallback = []
    for name, pages in fetch(fields, token, 12).items():
        missing = []
        for rev in revisions[name]:
            page = pages["c" + rev]["text"]
            meta = InstallMeta()
            meta.feed(page)
            meta.close()
            if meta.link:
                host = urlsplit(meta.link).hostname
                if not host or not re.fullmatch(r"[a-z0-9.-]+", host):
                    raise ValueError(f"Invalid install hostname for {name} at {rev}")
                hosts[name, rev] = defang(host)
            else:
                missing.append(
                    f"c{rev}:{blob(rev, 'docs/assets')}"
                    "{... on Tree{entries{name object{... on Blob{text}}}}}"
                )
        if missing:
            fallback.append((name, " ".join(missing)))

    # Older templates name a separate config service. Count only the built-in installUrl.
    for name, trees in fetch(fallback, token, 8).items():
        for alias, tree in trees.items():
            candidates = {
                defang(host.lower())
                for entry in tree["entries"]
                if entry["name"].endswith(".js")
                for host in SCRIPT_URL.findall(entry["object"]["text"])
            }
            if len(candidates) != 1:
                raise ValueError(f"Expected one script install host for {name} at {alias[1:]}")
            hosts[name, alias[1:]] = candidates.pop()
    return hosts


def commits_with_parent(history):
    """A root commit has no earlier version to compare."""
    for commit in history["nodes"]:
        parents = commit["parents"]["nodes"]
        if parents:
            yield commit, parents[0]["oid"]


def audit(waves, token):
    meta = fetch([(name, META) for name in waves], token, 24)
    revisions = {}
    for name, repo in meta.items():
        if repo is None:
            continue
        tip = repo["defaultBranchRef"]["target"]
        history = tip["history"]
        if history["pageInfo"]["hasNextPage"]:
            raise ValueError(f"Incomplete Dec 31 history for {name}")
        revisions[name] = {tip["oid"]}
        for commit, parent in commits_with_parent(history):
            revisions[name].update((commit["oid"], parent))
    hosts = hosts_for(revisions, token)
    receipts = []
    for name, repo in meta.items():
        row = {"repo": name, "wave": waves[name]}
        if repo is None:
            row["status"] = "NOT_FOUND"
        else:
            tip = repo["defaultBranchRef"]["target"]
            row.update(
                status="available",
                head=tip["oid"],
                host=hosts[name, tip["oid"]],
                pushed_at=repo["pushedAt"],
            )
            changes = []
            for commit, parent in commits_with_parent(tip["history"]):
                rev = commit["oid"]
                before = hosts[name, parent]
                if before != NEW_HOST and hosts[name, rev] == NEW_HOST:
                    changes.append(
                        {
                            "at": commit["committedDate"],
                            "commit": rev,
                            "parent": parent,
                            "from": before,
                            "headline": commit["messageHeadline"],
                        }
                    )
            row["switches"] = changes
        receipts.append(row)
    return receipts


def summarize(rows):
    live = [r for r in rows if r["status"] == "available"]
    events = sorted((s["at"], r["repo"], s["commit"]) for r in live for s in r["switches"])
    if not events:
        raise ValueError("No verifiable December 31 switch commits remain in the available cohort")
    first, last = events[0], events[-1]
    # pushedAt applies to the repository. Attribute it only when the observed tip is the switch.
    push_times = [
        r["pushed_at"] for r in live if any(s["commit"] == r["head"] for s in r["switches"])
    ]
    by_wave = {}
    for wave in sorted({r["wave"] for r in rows}):
        subset = [r for r in rows if r["wave"] == wave]
        found = [r for r in subset if r["status"] == "available"]
        by_wave[wave] = {
            "total": len(subset),
            "not_found": len(subset) - len(found),
            "available": len(found),
            "install_hosts": dict(Counter(r["host"] for r in found)),
            "switched_repos": sum(bool(r["switches"]) for r in found),
        }
    return {
        "total": len(rows),
        "available": len(live),
        "not_found": len(rows) - len(live),
        "install_hosts": dict(Counter(r["host"] for r in live)),
        "waves": by_wave,
        "switched_repos": sum(bool(r["switches"]) for r in live),
        "switch_commits": len(events),
        "previous_hosts": dict(Counter(s["from"] for r in live for s in r["switches"])),
        "commit_headlines": dict(Counter(s["headline"] for r in live for s in r["switches"])),
        "first_switch": dict(zip(("committed_at", "repo", "commit"), first, strict=True)),
        "last_switch": dict(zip(("committed_at", "repo", "commit"), last, strict=True)),
        "switches_at_observed_head": len(push_times),
        "first_switch_head_push_utc": min(push_times, default=None),
        "last_switch_head_push_utc": max(push_times, default=None),
        "registration_to_first_push_seconds": (
            int(
                (
                    datetime.fromisoformat(min(push_times)) - datetime.fromisoformat(REGISTERED)
                ).total_seconds()
            )
            if push_times
            else None
        ),
        "registration_to_first_commit_seconds": int(
            (datetime.fromisoformat(first[0]) - datetime.fromisoformat(REGISTERED)).total_seconds()
        ),
    }


def main(output):
    with SNAPSHOT.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    waves = {r["repo"]: r["wave"] for r in rows}
    if len(waves) != len(rows):
        raise ValueError("Duplicate repository in snapshot")
    token = subprocess.check_output(
        ["gh", "auth", "token", "--hostname", "github.com"], text=True
    ).strip()
    start = datetime.now(UTC).isoformat(timespec="seconds")
    receipts = audit(waves, token)
    evidence = output.with_suffix(".jsonl")
    if evidence == output:
        raise ValueError("Use a .json filename for the summary")
    summary = {
        "started_utc": start,
        "completed_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "snapshot": SNAPSHOT.name,
        "snapshot_sha256": hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest(),
        "method": (
            "GitHub GraphQL repository availability. Install hosts are from pinned default-branch "
            "HTML or built-in JS install URLs. Compare Dec 31 commits with their first parents. "
            "Push times use repository pushedAt where the switch commit is the observed HEAD."
        ),
        "rdap_registration_utc_supplied": REGISTERED,
        "rdap_nameservers_supplied": ["JASPER.NS.CLOUDFLARE.COM", "KARSYN.NS.CLOUDFLARE.COM"],
        **summarize(receipts),
    }
    evidence.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in receipts))
    summary.update(
        receipts=evidence.name, receipts_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest()
    )
    output.write_text(json.dumps(summary, indent=2) + "\n")
    print(output.read_text(), end="")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
