"""Collect facts about one repository with as few API requests as possible."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from importlib.resources import files

from . import classify, lure
from .classify import Facts, Signal
from .github import Client, GitHubError, NotFound

RECENT_DAYS = 180
MAX_SCRIPTS = 8
MAX_SCRIPT_BYTES = 300_000


@dataclass
class Result:
    facts: Facts
    signals: list[Signal]
    tier: str
    incomplete: list[str]  # lookups that failed, so a clean result is not oversold


@cache
def known_lures() -> frozenset[str]:
    text = (files("starbait") / "data" / "known_lures.txt").read_text(encoding="utf-8")
    return frozenset(s for s in text.splitlines() if s and not s.startswith("#"))


def is_known_lure(repo: str) -> bool:
    return repo.lower() in known_lures()


def _page_findings(client: Client, repo: str) -> tuple[list[Signal], str | None]:
    """Read the source of the repository's GitHub Pages site, as text, through the API.

    Stops as soon as two different findings agree. If a later file cannot be read, the findings
    so far are kept and the reason is returned with them.
    """
    folder = "docs/"
    html = client.text(repo, "docs/index.html")
    if html is None:
        folder = ""
        html = client.text(repo, "index.html")
    if html is None:
        return [], None
    found = lure.corroborate(lure.page_findings(html))
    try:
        scripts = [
            entry["name"]
            for entry in client.listing(repo, f"{folder}assets")
            if str(entry.get("name", "")).endswith(".js")
            and entry.get("size", 0) <= MAX_SCRIPT_BYTES
        ]
        for name in scripts[:MAX_SCRIPTS]:
            if len(found) >= 2:
                break
            script = client.text(repo, f"{folder}assets/{name}") or ""
            found = lure.corroborate(found + lure.page_findings(script))
    except GitHubError as error:
        return found, str(error)
    return found, None


def inspect(repo: str, client: Client, *, deep: bool = True, now: datetime | None = None) -> Result:
    """Inspect a repository.

    Repositories with a healthy fork count cost one request when deep is False. Everything
    else is only fetched when the first response looks unusual, or when deep is True.
    """
    now = now or datetime.now(UTC)
    data = client.json(f"/repos/{repo}")
    name = data["full_name"]
    facts = Facts(
        repo=name,
        stars=data["stargazers_count"],
        forks=data["forks_count"],
        watchers=data.get("subscribers_count"),
        created_at=classify.parse_time(data["created_at"]),
        archived=bool(data.get("archived")),
        language=data.get("language"),
        known_lure=is_known_lure(name) or is_known_lure(repo),
    )
    recent = (now - facts.created_at).days <= RECENT_DAYS
    first = {s.id for s in classify.signals(facts, now)}
    unusual = "near_zero_forks" in first or {"no_watchers", "fast_stars"} <= first

    jobs: dict[str, object] = {}
    if deep or unusual:
        jobs["owner"] = lambda: client.json(f"/users/{data['owner']['login']}")
    if data.get("has_pages") and recent:
        jobs["page"] = lambda: _page_findings(client, name)
    if deep:
        jobs["readme"] = lambda: lure.readme_findings(client.readme(name) or "")
        jobs["commits"] = lambda: client.count(f"/repos/{name}/commits")
        jobs["contributors"] = lambda: client.count(f"/repos/{name}/contributors?anon=1")
        jobs["releases"] = lambda: client.count(f"/repos/{name}/releases")

    incomplete: list[str] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {key: pool.submit(job) for key, job in jobs.items()}
        for key, future in futures.items():
            try:
                value = future.result()
            except NotFound:
                continue
            except GitHubError as error:
                incomplete.append(f"{key}: {error}")
                continue
            if key == "owner":
                facts.owner_created_at = classify.parse_time(value["created_at"])
                facts.owner_followers = value.get("followers")
            elif key == "page":
                facts.page_findings, problem = value
                if problem:
                    incomplete.append(f"page: {problem}")
            elif key == "readme":
                facts.readme_findings = value
            else:
                setattr(facts, key, value)

    found = classify.signals(facts, now)
    return Result(facts, found, classify.tier(found), incomplete)
