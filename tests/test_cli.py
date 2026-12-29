import email.message
import io
import json
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import NOW, FakeClient, repo_routes

from starbait import cli, scan
from starbait.classify import Facts, find_bursts
from starbait.github import Client, GitHubError, NotFound, RateLimited, _SameHostRedirects

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = str(ROOT / "data" / "github-500plus-2026-12-29.csv")


@pytest.fixture
def use(monkeypatch):
    def install(routes):
        client = FakeClient(routes)
        monkeypatch.setattr(
            "starbait.github.Client.from_env", classmethod(lambda cls, timeout=0: client)
        )
        monkeypatch.setattr("starbait.inspect.datetime", type("D", (), {"now": lambda tz: NOW}))
        return client

    return install


BAD = dict(stars=661, forks=0, watchers=0, created=16, owner_created=20)


@pytest.mark.parametrize(
    "routes,strict,code",
    [({}, False, 0), ({}, True, 0), (BAD, False, 0), (BAD, True, 2)],
)
def test_check_exit_codes(use, capsys, routes, strict, code):
    use(repo_routes(**routes))
    assert cli.main(["check", "acme/tool"] + ["--strict"] * strict) == code
    assert ("HIGH_RISK_INFLATION" if routes else "OK") in capsys.readouterr().out


def test_check_json(use, capsys):
    use(repo_routes(**BAD))
    cli.main(["check", "https://github.com/acme/tool/", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["repo"] == "acme/tool" and data["flagged"] is True
    assert data["tier"] == "HIGH_RISK_INFLATION"
    assert {s["id"] for s in data["signals"]} >= {"near_zero_forks", "fresh_owner"}
    assert data["facts"]["commits"] == 42 and data["incomplete"] == []


@pytest.mark.parametrize(
    "error,code", [(NotFound("gone"), "not_found"), (RateLimited("slow down"), "rate_limited")]
)
def test_check_errors_exit_1_even_when_strict(use, capsys, error, code):
    use({"/repos/acme/tool": error})
    assert cli.main(["check", "acme/tool", "--json", "--strict"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["error"] == code and data["tier"] is None
    assert cli.main(["check", "acme/tool"]) == 1
    assert "was not checked" in capsys.readouterr().err


def test_usage_errors_do_not_look_like_flags(capsys):
    assert cli.main(["check", "nonsense"]) == 64
    assert cli.main(["scan-trending", "--days", "0"]) == 64
    with pytest.raises(SystemExit) as error:
        cli.main(["check"])
    assert error.value.code == 64


@pytest.mark.parametrize(
    "value",
    ["acme/tool", "github.com/acme/tool", "https://github.com/acme/tool/tree/main/x",
     "git@github.com:acme/tool.git", "https://www.github.com/acme/tool"],
)  # fmt: skip
def test_parse_repo(value):
    assert cli.parse_repo(value) == "acme/tool"


@pytest.mark.parametrize("value", ["", "acme", "a/b/c", "https://gitlab.com/a/b", "../x", "a/.."])
def test_parse_repo_rejects(value):
    assert cli.parse_repo(value) is None


def test_scan_reproduces_the_headline(capsys):
    assert cli.main(["scan-trending", "--from-csv", SNAPSHOT, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["total"], data["total_stars"]) == (1284, 1395806)
    assert (data["in_bursts"], data["burst_stars"]) == (868, 573666)
    assert len(data["bursts"]) == 1 and data["burst_share"] == 0.676
    assert data["bursts"][0]["first_created_at"] == "2026-12-13T00:52:37Z"
    assert sum(r["tier"] == "ANOMALY" for r in data["repos"]) == 21
    assert cli.main(["scan-trending", "--from-csv", SNAPSHOT, "--strict"]) == 2
    assert "868 of 1,284 in bursts (67.6%)" in capsys.readouterr().out


def test_scan_missing_file(capsys):
    assert cli.main(["scan-trending", "--from-csv", "/nope.csv"]) == 1


def _facts(i, minutes, language="Rust", forks=0):
    return Facts(f"o{i}/r", 600, forks, NOW + timedelta(minutes=minutes), language=language)


def test_bursts_need_size_window_language_and_low_forks():
    assert len(find_bursts([_facts(i, i) for i in range(20)])) == 1
    assert not find_bursts([_facts(i, i) for i in range(19)])
    assert not find_bursts([_facts(i, i * 90) for i in range(20)])
    assert not find_bursts([_facts(i, i, language=f"L{i % 2}") for i in range(38)])
    assert not find_bursts([_facts(i, i, forks=30) for i in range(40)])


class SearchClient(Client):
    """Pretends one day holds 1,600 repositories, more than one query may return."""

    def __init__(self):
        super().__init__()
        base = datetime.fromisoformat("2026-12-20T00:00:00+00:00")
        self.items = [
            {
                "full_name": f"o{i}/r",
                "stargazers_count": 600,
                "forks_count": 60,
                "created_at": (base + timedelta(seconds=50 * i)).strftime(scan.STAMP),
                "language": "Go",
            }
            for i in range(1600)
        ]
        self.limited = 1

    def search(self, query, page=1):
        if self.limited:
            self.limited -= 1
            raise RateLimited("wait", reset=1)
        start, end = query.split()[0].removeprefix("created:").split("..")
        hits = [i for i in self.items if start <= i["created_at"] <= end]
        return {"total_count": len(hits), "items": hits[(page - 1) * 100 : page * 100]}


def test_scan_splits_large_ranges_and_waits_for_the_limit(monkeypatch, capsys):
    naps = []
    monkeypatch.setattr("starbait.scan.time.sleep", naps.append)
    found: dict = {}
    start = datetime.fromisoformat("2026-12-19T00:00:00+00:00")
    scan._collect(SearchClient(), start, start + timedelta(days=3), 500, found)
    assert len(found) == 1600 and naps == [1]


def http_error(code, **headers):
    message = email.message.Message()
    for key, value in headers.items():
        message[key.replace("_", "-")] = value
    return urllib.error.HTTPError("https://api.github.com/x", code, "x", message, io.BytesIO())


@pytest.mark.parametrize(
    "raised,expected",
    [
        (http_error(404), NotFound),
        (http_error(451), NotFound),
        (http_error(429), RateLimited),
        (http_error(403, x_ratelimit_remaining="0", x_ratelimit_reset="5"), RateLimited),
        (http_error(403), GitHubError),
        (http_error(500), GitHubError),
        (urllib.error.URLError("dns"), GitHubError),
        (TimeoutError(), GitHubError),
    ],
)
def test_http_errors_are_translated(monkeypatch, raised, expected):
    client = Client("t")

    def fail(*args, **kwargs):
        raise raised

    monkeypatch.setattr(client._opener, "open", fail)
    with pytest.raises(GitHubError) as caught:
        client.json("/x")
    assert type(caught.value) is expected


def test_token_never_follows_a_redirect_off_the_api():
    with pytest.raises(GitHubError):
        _SameHostRedirects().redirect_request(None, None, 302, "", {}, "https://evil.test/x")
