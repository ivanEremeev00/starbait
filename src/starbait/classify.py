"""Turn public repository facts into a risk tier. Pure functions, no I/O.

Every threshold lives here, and scripts/verify_report.py runs these same functions over the
published dataset, so the numbers in REPORT.md and the tool cannot drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

OK = "OK"
ANOMALY = "ANOMALY"
HIGH = "HIGH_RISK_INFLATION"

MIN_STARS = 200  # below this, star ratios are noise
NEAR_ZERO_FORK_RATIO = 0.005  # fewer than 1 fork per 200 stars
MAX_WATCHERS = 2
FRESH_OWNER_DAYS = 30  # owner account age when the repository was created
FAST_REPO_DAYS = 180
FAST_STARS_PER_DAY = 5.0
PAGE_FINDINGS = {"hidden_install_link", "obfuscated_command", "campaign_host"}


@dataclass(frozen=True)
class Signal:
    id: str
    detail: str
    decisive: bool = False


@dataclass
class Facts:
    """What we know about a repository. None means "not collected", never "zero"."""

    repo: str
    stars: int
    forks: int
    created_at: datetime
    watchers: int | None = None
    owner_created_at: datetime | None = None
    owner_followers: int | None = None
    commits: int | None = None
    contributors: int | None = None
    releases: int | None = None
    archived: bool = False
    language: str | None = None
    known_lure: bool = False
    page_findings: list[Signal] = field(default_factory=list)
    readme_findings: list[Signal] = field(default_factory=list)


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def near_zero_forks(stars: int, forks: int) -> bool:
    return stars >= MIN_STARS and forks / stars < NEAR_ZERO_FORK_RATIO


def _plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def _days(delta: timedelta) -> float:
    return delta.total_seconds() / 86400


def signals(facts: Facts, now: datetime) -> list[Signal]:
    found: list[Signal] = []
    if facts.known_lure:
        found.append(
            Signal(
                "known_lure",
                "listed in the 2026-12-29 starbait dataset of repositories with a lure page",
                decisive=True,
            )
        )
    found += facts.page_findings
    if near_zero_forks(facts.stars, facts.forks):
        found.append(
            Signal("near_zero_forks", f"{facts.stars:,} stars, {_plural(facts.forks, 'fork')}")
        )
    if facts.watchers is not None and facts.stars >= MIN_STARS and facts.watchers <= MAX_WATCHERS:
        found.append(
            Signal("no_watchers", f"{facts.stars:,} stars, {_plural(facts.watchers, 'watcher')}")
        )
    age = max(_days(now - facts.created_at), 1.0)
    if (
        facts.stars >= MIN_STARS
        and age <= FAST_REPO_DAYS
        and facts.stars / age >= FAST_STARS_PER_DAY
    ):
        found.append(
            Signal(
                "fast_stars",
                f"{facts.stars:,} stars in {_plural(round(age), 'day')}, "
                f"about {facts.stars / age:.0f} a day",
            )
        )
    if facts.owner_created_at is not None and age <= FAST_REPO_DAYS:
        owner_age = _days(facts.created_at - facts.owner_created_at)
        if owner_age <= FRESH_OWNER_DAYS:
            found.append(
                Signal(
                    "fresh_owner",
                    f"owner account was {max(owner_age, 0):.1f} days old "
                    "when it created this repository",
                )
            )
    found += facts.readme_findings
    return found


def tier(found: list[Signal]) -> str:
    """HIGH needs a lure page, or all four popularity and identity signals at once.

    A lure page means two different page findings. One is ANOMALY: an article about the campaign
    can contain it.

    A low fork count alone is never more than ANOMALY: awesome-lists, mirrors, datasets and
    book repositories legitimately collect stars without forks.
    """
    ids = {s.id for s in found}
    if any(s.decisive for s in found):
        return HIGH
    if {"near_zero_forks", "no_watchers", "fast_stars", "fresh_owner"} <= ids:
        return HIGH
    if ids & PAGE_FINDINGS:
        return ANOMALY
    if "near_zero_forks" in ids:
        return ANOMALY
    if {"no_watchers", "fast_stars", "fresh_owner"} <= ids:
        return ANOMALY
    if {"offsite_download", "fresh_owner"} <= ids:
        return ANOMALY
    return OK


def find_bursts(
    rows: list[Facts], window: timedelta = timedelta(hours=24), min_size: int = 20
) -> list[list[Facts]]:
    """Group near-zero-fork repositories created close together in the same language.

    This works on search results alone, with no stargazer list and no per-repository request.
    """
    by_language: dict[str | None, list[Facts]] = {}
    for row in rows:
        if near_zero_forks(row.stars, row.forks):
            by_language.setdefault(row.language, []).append(row)
    bursts = []
    for group in by_language.values():
        group.sort(key=lambda r: r.created_at)
        start = 0
        while start < len(group):
            end = start
            while end < len(group) and group[end].created_at - group[start].created_at <= window:
                end += 1
            if end - start >= min_size:
                bursts.append(group[start:end])
                start = end
            else:
                start += 1
    return sorted(bursts, key=len, reverse=True)
