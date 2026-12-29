import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import LURE, LURE_PAGE, NOW, FakeClient, repo_routes

from starbait import cache, cli, hook
from starbait.github import GitHubError, NotFound, RateLimited

HIGH_LURE = {"tier": "HIGH_RISK_INFLATION", "decisive": True, "signals": ["page hides a link"]}
HIGH_STATS = {"tier": "HIGH_RISK_INFLATION", "decisive": False, "signals": ["661 stars, 0 forks"]}
ODD = {"tier": "ANOMALY", "decisive": False, "signals": ["low forks"]}
ONE_FINDING = {**ODD, "page": True, "signals": ["page refers to a host"]}
FINE = {"tier": "OK", "decisive": False, "signals": []}


def payload(command, tool="Bash"):
    return {
        "session_id": "s",
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": {"command": command},
    }


CLONE = payload("git clone https://github.com/acme/tool")


def decide(verdict, mode="auto", data=CLONE):
    return hook.evaluate(data, mode, checker=lambda repo: verdict)


def test_ok_is_silent_and_never_says_allow():
    assert decide(FINE) is None


def test_lure_is_denied():
    out = decide(HIGH_LURE)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    assert out["permissionDecision"] == "deny"
    assert "acme/tool" in out["permissionDecisionReason"]


def test_statistics_alone_ask_the_user():
    out = decide(HIGH_STATS)["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask"
    assert "not proof" in out["permissionDecisionReason"]


@pytest.mark.parametrize("mode", ["deny", "ask"])
def test_mode_overrides(mode):
    out = decide(HIGH_STATS, mode)["hookSpecificOutput"]
    assert out["permissionDecision"] == mode


@pytest.mark.parametrize("verdict,mode", [(HIGH_LURE, "warn"), (ODD, "auto")])
def test_warnings_do_not_decide(verdict, mode):
    out = decide(verdict, mode)
    assert "acme/tool" in out["systemMessage"]
    assert "permissionDecision" not in out["hookSpecificOutput"]


@pytest.mark.parametrize(
    "mode,decision", [("auto", "ask"), ("ask", "ask"), ("deny", "ask"), ("warn", None)]
)
def test_one_page_finding_is_never_denied(mode, decision):
    out = decide(ONE_FINDING, mode)
    assert out["hookSpecificOutput"].get("permissionDecision") == decision
    assert "not proof" in json.dumps(out) and "HIGH_RISK" not in json.dumps(out)


def test_ask_mode_does_not_call_direct_evidence_statistical():
    reason = decide(HIGH_LURE, "ask")["hookSpecificOutput"]["permissionDecisionReason"]
    assert "page hides a link" in reason and "statistical" not in reason


@pytest.mark.parametrize("verdict", [HIGH_LURE, HIGH_STATS, ONE_FINDING, ODD])
@pytest.mark.parametrize("mode", ["auto", "ask", "deny", "warn"])
def test_messages_are_prefixed_once(verdict, mode):
    out = decide(verdict, mode)
    specific = out["hookSpecificOutput"]
    for text in (
        out.get("systemMessage"),
        specific.get("permissionDecisionReason"),
        specific.get("additionalContext"),
    ):
        assert text is None or (text.startswith("starbait: ") and text.count("starbait:") == 1)


@pytest.mark.parametrize("error", [RateLimited("limit"), GitHubError("down"), RuntimeError("bug")])
def test_errors_fail_open_and_say_so(error):
    def broken(repo):
        raise error

    out = hook.evaluate(CLONE, checker=broken)
    assert "NOT checked" in out["systemMessage"]
    assert "permissionDecision" not in out["hookSpecificOutput"]


def test_slow_check_is_abandoned():
    started = time.monotonic()
    out = hook.evaluate(CLONE, checker=lambda r: time.sleep(5), deadline=0.2)
    assert time.monotonic() - started < 1
    assert "no answer within 0.2s" in out["systemMessage"]


def test_allowlist_comes_only_from_the_environment(monkeypatch):
    inline = payload("STARBAIT_ALLOW=acme/tool git clone https://github.com/acme/tool")
    assert decide(HIGH_LURE, data=inline)["hookSpecificOutput"]["permissionDecision"] == "deny"
    monkeypatch.setenv("STARBAIT_ALLOW", "x/y, Acme/Tool")
    assert decide(HIGH_LURE) is None


def test_one_bad_repository_blocks_the_whole_command():
    data = payload("git clone https://github.com/a/fine && git clone https://github.com/b/bad")
    out = hook.evaluate(data, checker=lambda r: HIGH_LURE if r == "b/bad" else FINE)
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "b/bad" in reason and "a/fine" not in reason


def test_too_many_repositories_are_disclosed():
    command = " && ".join(f"git clone https://github.com/a/r{i}" for i in range(7))
    out = hook.evaluate(payload(command), checker=lambda r: FINE)
    assert "a/r5 was NOT checked" in out["systemMessage"]


def test_multi_line_clone_of_a_listed_repository_is_denied():
    for end in ("\\\n", "\\\r\n", "`\n"):
        data = payload(f"git clone {end}  https://github.com/coolworks2008/tibco-statistica")
        assert hook.evaluate(data)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_very_long_command_is_read_in_part_and_disclosed():
    long = "echo " + "a/b " * 20_000
    assert "NOT checked" in hook.evaluate(payload(long), checker=None)["systemMessage"]
    data = payload("git clone https://github.com/acme/tool; " + long)
    out = decide(HIGH_LURE, data=data)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "NOT checked" in out["systemMessage"]


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {},
        {"tool_name": "Write", "tool_input": {"command": "git clone https://github.com/a/b"}},
        {"tool_name": "Bash", "tool_input": None},
        {"tool_name": "Bash", "tool_input": {"command": 7}},
        payload("ls -la"),
    ],
)
def test_irrelevant_input_is_silent(data):
    def unexpected(repo):
        raise AssertionError("must not be called")

    assert hook.evaluate(data, checker=unexpected) is None


def test_powershell_tool_is_covered():
    data = payload("git clone https://github.com/acme/tool", tool="PowerShell")
    assert decide(HIGH_LURE, data=data)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_bad_json_fails_open():
    assert "nothing checked" in json.loads(hook.run("{not json"))["systemMessage"]


def patch_client(monkeypatch, client):
    monkeypatch.setattr(
        "starbait.github.Client.from_env", classmethod(lambda cls, timeout=0: client)
    )
    monkeypatch.setattr("starbait.inspect.datetime", type("D", (), {"now": lambda tz: NOW}))


def test_known_lure_needs_no_network():
    verdict = hook.check_repo("coolworks2008/tibco-statistica")
    assert verdict["tier"] == "HIGH_RISK_INFLATION" and verdict["decisive"]


def test_live_verdict_is_cached(monkeypatch):
    client = FakeClient(repo_routes(**LURE))
    patch_client(monkeypatch, client)
    first = hook.check_repo("acme/tool")
    calls = len(client.calls)
    assert hook.check_repo("Acme/Tool") == first
    assert first["decisive"] and len(client.calls) == calls


def test_live_check_with_one_finding_asks(monkeypatch):
    patch_client(monkeypatch, FakeClient(repo_routes(pages=True, page=LURE_PAGE)))
    for _ in range(2):  # live, then from the cache
        assert hook.evaluate(CLONE)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_incomplete_check_is_not_cached_as_ok(monkeypatch):
    routes = repo_routes(pages=True)
    routes["/repos/acme/tool/contents/docs/index.html"] = RateLimited("limit")
    patch_client(monkeypatch, FakeClient(routes))
    assert "error" in hook.check_repo("acme/tool")
    assert cache.load("acme/tool") is None


def test_private_or_missing_repository_is_silent(monkeypatch):
    patch_client(monkeypatch, FakeClient({"/repos/acme/tool": NotFound("x")}))
    assert hook.check_repo("acme/tool")["tier"] == "OK"


def test_stale_and_corrupt_cache_entries_are_ignored(monkeypatch):
    cache.save("a/b", FINE)
    assert cache.load("a/b") == FINE
    monkeypatch.setattr("starbait.cache.time.time", lambda: time.time_ns() / 1e9 + 90_000)
    assert cache.load("a/b") is None
    cache._path("a/b").write_text("[]")
    assert cache.load("a/b") is None


def test_unwritable_cache_is_harmless(monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", os.devnull)
    cache.save("a/b", FINE)
    assert cache.load("a/b") is None


def test_hook_check_as_a_real_process():
    """The exact command in hooks/claude-code-settings.json, end to end and offline."""
    data = payload("git clone https://github.com/coolworks2008/tibco-statistica")
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "starbait", "hook-check"],
        input=json.dumps(data),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert done.returncode == 0 and done.stderr == ""
    assert json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_cli_hook_reads_stdin(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload("git status"))))
    assert cli.main(["hook-check"]) == 0
    assert capsys.readouterr().out == ""


def test_shipped_settings_match_the_cli():
    path = Path(__file__).resolve().parent.parent / "hooks" / "claude-code-settings.json"
    entry = json.loads(path.read_text())["hooks"]["PreToolUse"][0]
    assert set(entry["matcher"].split("|")) == hook.SHELL_TOOLS
    program, *args = entry["hooks"][0]["command"].split()
    assert program == "starbait" and cli.build_parser().parse_args(args).mode == "auto"
    assert entry["hooks"][0]["timeout"] > hook.DEADLINE_SECONDS
