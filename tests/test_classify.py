import csv
import time
from pathlib import Path

import pytest
from conftest import LURE, LURE_PAGE, LURE_SCRIPT, NOW, FakeClient, encode, repo_routes, stamp

from starbait import classify, lure
from starbait.classify import ANOMALY, HIGH, OK
from starbait.github import MAX_TEXT_BYTES, GitHubError
from starbait.inspect import inspect, is_known_lure

ROOT = Path(__file__).resolve().parent.parent
LURES = ROOT / "data" / "lure-repos-2026-12-29.csv"
CONTROLS = ROOT / "data" / "controls-2026-12-29.csv"
CLUSTER = dict(stars=661, forks=0, watchers=0, created=16, owner_created=20.6)


def run(**kwargs):
    deep = kwargs.pop("deep", True)
    client = FakeClient(repo_routes(**kwargs))
    return inspect(kwargs.get("name", "acme/tool"), client, deep=deep, now=NOW), client


def ids(result):
    return {s.id for s in result.signals}


def test_popular_young_project_is_ok():
    result, _ = run(stars=9484, forks=1426, watchers=40, created=14, owner_created=900)
    assert result.tier == OK


def test_cluster_shape_is_high_without_the_known_list():
    result, _ = run(**CLUSTER)
    assert result.tier == HIGH
    assert ids(result) == {"near_zero_forks", "no_watchers", "fast_stars", "fresh_owner"}


@pytest.mark.parametrize("stars,forks", [(5200, 9), (1100, 0), (40000, 150)])
def test_low_fork_awesome_list_is_never_high(stars, forks):
    """An established list with few forks is unusual, but that alone proves nothing."""
    result, _ = run(stars=stars, forks=forks, watchers=60, created=1500, owner_created=3000)
    assert result.tier == ANOMALY
    assert ids(result) == {"near_zero_forks"}


def test_old_owner_keeps_new_low_fork_repo_out_of_high():
    result, _ = run(stars=900, forks=0, watchers=0, created=10, owner_created=2500)
    assert result.tier == ANOMALY


def test_old_project_whose_owner_was_once_new_raises_nothing():
    result, _ = run(stars=17000, forks=2600, watchers=180, created=4000, owner_created=4000)
    assert result.tier == OK and not result.signals


def test_small_repository_is_ok():
    assert run(stars=40, forks=0, watchers=0, created=3, owner_created=3)[0].tier == OK


def test_lure_page_is_decisive_even_with_healthy_numbers():
    result, _ = run(**LURE)
    assert result.tier == HIGH
    decisive = {s.id for s in result.signals if s.decisive}
    assert decisive == {"hidden_install_link", "obfuscated_command"}
    detail = next(s.detail for s in result.signals if s.id == "hidden_install_link")
    assert "lure[.]example[.]test" in detail
    assert "https://" not in detail


def live(host):
    return host.replace("[.]", ".")


HOST = live(lure.CAMPAIGN_HOSTS[0])


def test_lure_with_host_and_command_in_its_script():
    script = f"const u = 'https://{HOST}/v1/x'; {LURE_SCRIPT}"
    result, _ = run(pages=True, page="<html></html>", scripts={"app.1.js": script})
    assert ids(result) >= {"campaign_host", "obfuscated_command"}
    assert result.tier == HIGH


@pytest.mark.parametrize(
    "page",
    [
        f"<p>The campaign used {HOST} to serve its script.</p>",
        "<li>" + "</li><li>".join(live(h) for h in lure.CAMPAIGN_HOSTS) + "</li>",
        "<p>Search page sources for <code>'i'+'e'+'x'</code>.</p>",
        LURE_PAGE,
    ],
    ids=["names a host", "blocklist", "quotes the command", "hidden link"],
)
def test_one_page_finding_is_an_anomaly_and_never_decisive(page):
    """A write-up or a blocklist may contain any one of these."""
    result, _ = run(pages=True, page=page, scripts={"site.js": page})
    assert result.tier == ANOMALY
    assert len(ids(result) & classify.PAGE_FINDINGS) == 1
    assert not any(s.decisive for s in result.signals)


def test_scripts_are_read_until_two_findings_agree():
    scripts = {"a.js": "1", "b.js": LURE_SCRIPT, "c.js": "2"}
    result, client = run(pages=True, page=LURE_PAGE, scripts=scripts)
    assert result.tier == HIGH
    assert [c[-4:] for c in client.calls if c.endswith(".js")] == ["a.js", "b.js"]


def test_number_of_scripts_read_is_limited():
    result, client = run(pages=True, page="", scripts={f"{i}.js": "1" for i in range(50)})
    assert result.tier == OK
    assert sum(c.endswith(".js") for c in client.calls) == 8


def test_page_finding_survives_a_failed_script_lookup():
    failed = {"/repos/acme/tool/contents/docs/assets": GitHubError("boom")}
    result, _ = run(pages=True, page=LURE_PAGE, **failed)
    assert "hidden_install_link" in ids(result) and result.tier == ANOMALY
    assert result.incomplete == ["page: boom"]


@pytest.mark.parametrize(
    "page",
    [
        "<meta " * 50_000,
        "<meta content=" * 22_000,
        "<meta content='" + "11," * 100_000,
        "<meta content='11" + " " * 300_000,
        ("<meta " + "content='11," * 25) * 1_000,
        "'i'" + " " * 300_000,
        "'i' + " * 50_000,
    ],
)
def test_hostile_page_is_searched_quickly(page):
    """The hook's deadline cannot interrupt a running regular expression."""
    assert len(page) >= 290_000
    started = time.perf_counter()
    assert lure.page_findings(page) == []
    assert time.perf_counter() - started < 0.5


def test_only_the_start_of_a_huge_page_is_read():
    client = FakeClient(repo_routes(pages=True, page="x" * 3_000_000))
    assert len(client.text("acme/tool", "docs/index.html")) == MAX_TEXT_BYTES < 600_000


def test_ordinary_pages_site_is_ok():
    page = '<meta name="viewport" content="width=device-width"><a href="https://example.com/a.zip">'
    assert run(pages=True, page=page)[0].tier == OK


def test_healthy_repository_costs_one_request_in_hook_mode():
    result, client = run(deep=False)
    assert result.tier == OK
    assert client.calls == ["/repos/acme/tool"]


def test_offsite_archive_from_fresh_owner_is_anomaly():
    readme = "[Download](https://www.mediafire.com/file/x/setup.zip)"
    result, _ = run(readme=readme, owner_created=21)
    assert result.tier == ANOMALY
    assert run(readme=readme)[0].tier == OK  # established owner: context only


def test_counts_use_the_link_header():
    facts = run()[0].facts
    assert (facts.commits, facts.contributors, facts.releases) == (42, 1, 0)


def test_failed_lookup_is_reported_not_hidden():
    result, _ = run(**{"/users/acme": GitHubError("boom")}, stars=661, forks=0, watchers=0)
    assert result.incomplete == ["owner: boom"]
    assert result.tier == ANOMALY


def test_renamed_repository_uses_its_current_name():
    routes = repo_routes(name="acme/new")
    routes["/repos/acme/old"] = routes["/repos/acme/new"]
    assert inspect("acme/old", FakeClient(routes), now=NOW).facts.repo == "acme/new"


def test_decode_link_rejects_ordinary_number_lists():
    assert lure.decode_link(f'<meta content="{encode("https://a.test/b")}">') == "https://a.test/b"
    assert lure.decode_link('<meta content="1,2,3,4,5,6,7,8,9,10,11,12">') is None
    assert lure.decode_link(f'<meta content="{encode("just a sentence here")}">') is None


def test_campaign_hosts_are_stored_defanged_and_still_match():
    for host in lure.CAMPAIGN_HOSTS:
        assert "[.]" in host
        assert lure.page_findings("x " + host.replace("[.]", ".") + " y")[0].id == "campaign_host"


def test_the_domain_of_december_29_is_known():
    assert "download-center[.]cc" in lure.CAMPAIGN_HOSTS


def test_december_31_host_is_reported_defanged():
    host = "filecenter[.]cc"
    url = f"https://{live(host)}/example"
    result, _ = run(pages=True, page=f'<a href="{url}">Download</a>')
    finding = next(s for s in result.signals if s.id == "campaign_host")
    assert finding.detail == f"page refers to {host}"
    assert not finding.decisive


def _facts(row):
    return classify.Facts(
        repo=row["repo"],
        stars=int(row["stars"]),
        forks=int(row["forks"]),
        watchers=int(row["watchers"]),
        created_at=classify.parse_time(row["repo_created_at"]),
        owner_created_at=classify.parse_time(row["owner_created_at"]),
    )


def _tiers(path):
    with path.open(encoding="utf-8") as handle:
        return [
            (row, classify.tier(classify.signals(_facts(row), NOW)))
            for row in csv.DictReader(handle)
        ]


def test_every_lure_repository_is_high_on_statistics_alone():
    tiers = _tiers(LURES)
    assert len(tiers) == 1538
    assert {t for _, t in tiers} == {HIGH}


def test_false_positive_rate_on_controls():
    tiers = _tiers(CONTROLS)
    established = [t for row, t in tiers if row["stratum"] != "new_500plus"]
    assert len(established) == 798 and HIGH not in established
    assert sum(t == HIGH for _, t in tiers) == 4
    assert sum(t == ANOMALY for _, t in tiers) == 32


def test_known_list_matches_the_dataset():
    with LURES.open(encoding="utf-8") as handle:
        names = [row["repo"] for row in csv.DictReader(handle)]
    assert all(is_known_lure(n) and is_known_lure(n.upper()) for n in names)
    assert not is_known_lure("astral-sh/uv")


def test_stamp_helper_is_utc():
    assert classify.parse_time(stamp(0)) == NOW
