"""Claude Code PreToolUse hook: check repositories before a command fetches them.

Contract:
  * no GitHub fetch in the command, or every repository is fine: print nothing, exit 0, so
    Claude Code's normal permission flow applies. We never return "allow", which would skip it.
  * HIGH_RISK_INFLATION with direct evidence (a lure page, or the known list): deny.
  * HIGH_RISK_INFLATION on statistics alone: ask, because a real project can look like this.
    --mode deny, ask or warn overrides both.
  * One page finding on its own: ask, because an article about the campaign can contain it.
    --mode deny still only asks; --mode warn lets it through with a note.
  * Any other ANOMALY, or the check could not run: let the command through and say so.

Headless `claude -p` has nobody to ask, so Claude Code treats "ask" as a denial there.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from typing import Any

from .classify import ANOMALY, HIGH, PAGE_FINDINGS

DEADLINE_SECONDS = 3.0
MAX_REPOS = 5
SHELL_TOOLS = {"Bash", "PowerShell"}

Checker = Callable[[str], dict]


def check_repo(repo: str) -> dict:
    """Known list first, then cache, then a short live check."""
    from . import cache
    from .inspect import inspect, is_known_lure

    if is_known_lure(repo):
        return {
            "tier": HIGH,
            "decisive": True,
            "signals": ["listed in the starbait dataset of repositories with a lure page"],
        }
    cached = cache.load(repo)
    if cached:
        return cached
    from .github import Client, NotFound

    try:
        result = inspect(repo, Client.from_env(timeout=2.0), deep=False)
    except NotFound:
        return {"tier": "OK", "signals": []}  # private or missing: git will report it
    verdict = {
        "tier": result.tier,
        "decisive": any(s.decisive for s in result.signals),
        "page": any(s.id in PAGE_FINDINGS for s in result.signals),
        "signals": [s.detail for s in result.signals],
    }
    if not result.incomplete:
        cache.save(repo, verdict)
    elif result.tier == "OK":
        return {"error": result.incomplete[0]}
    return verdict


def _allowed() -> set[str]:
    raw = os.environ.get("STARBAIT_ALLOW", "")
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def evaluate(
    payload: Any,
    mode: str = "auto",
    checker: Checker = check_repo,
    deadline: float = DEADLINE_SECONDS,
) -> dict | None:
    """Return the hook's JSON output, or None to stay silent."""
    if not isinstance(payload, dict) or payload.get("tool_name", "Bash") not in SHELL_TOOLS:
        return None
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or "/" not in command:
        return None

    from .commands import scan

    allowed = _allowed()
    names, too_long = scan(command)
    repos = [r for r in names if r.lower() not in allowed]
    if not repos and not too_long:
        return None
    skipped = repos[MAX_REPOS:]
    repos = repos[:MAX_REPOS]

    verdicts: dict[str, dict] = {}

    def work(repo: str) -> None:
        try:
            verdicts[repo] = checker(repo)
        except Exception as error:  # fail open: a hook bug must never block the developer
            verdicts[repo] = {"error": str(error) or type(error).__name__}

    threads = [threading.Thread(target=work, args=(r,), daemon=True) for r in repos]
    for thread in threads:
        thread.start()
    import time

    end = time.monotonic() + deadline
    for thread in threads:
        thread.join(max(0.0, end - time.monotonic()))

    results = {r: verdicts.get(r, {"error": f"no answer within {deadline:g}s"}) for r in repos}
    high = {r: v for r, v in results.items() if v.get("tier") == HIGH}
    single = {r: v for r, v in results.items() if v.get("tier") == ANOMALY and v.get("page")}
    notes = [
        f"{r} looks unusual ({'; '.join(v['signals'])}). An anomaly is not proof of fraud."
        for r, v in results.items()
        if v.get("tier") == ANOMALY and not v.get("page")
    ]
    notes += [f"{r} was NOT checked: {v['error']}." for r, v in results.items() if "error" in v]
    notes += [f"{r} was NOT checked: too many repositories in one command." for r in skipped]
    if too_long:
        notes.append("The end of this very long command was NOT checked.")

    output: dict[str, Any] = {}
    if high or single:
        decisive = any(v.get("decisive") for v in high.values())
        if mode == "auto":
            mode = "deny" if decisive else "ask"
        elif mode == "deny" and not high:
            mode = "ask"
        parts = [f"{r} is {HIGH}: {'; '.join(v['signals'])}." for r, v in high.items()]
        if high and not decisive:
            parts.append("These are statistical signals, not proof of fraud.")
        parts += [
            f"{r} has one sign of a lure page ({'; '.join(v['signals'])}). An article about the"
            " campaign can contain the same text, so this is not proof."
            for r, v in single.items()
        ]
        if high:
            parts.append(
                "Do not fetch it another way. Tell the user what was found and look for the"
                " project's official repository."
            )
        parts.append(
            "If the user trusts it, they can add it to STARBAIT_ALLOW in their own settings."
        )
        reason = " ".join(parts)
        if mode == "warn":
            notes.insert(0, reason)
        else:
            output["hookSpecificOutput"] = {
                "hookEventName": "PreToolUse",
                "permissionDecision": mode,
                "permissionDecisionReason": f"starbait: {reason}",
            }
    if notes:
        output["systemMessage"] = "starbait: " + " ".join(notes)
        if "hookSpecificOutput" not in output:
            output["hookSpecificOutput"] = {
                "hookEventName": "PreToolUse",
                "additionalContext": output["systemMessage"],
            }
    return output or None


def run(raw: str, mode: str = "auto") -> str:
    try:
        output = evaluate(json.loads(raw), mode)
    except Exception as error:  # unreadable input also fails open
        output = {"systemMessage": f"starbait: hook error, nothing checked ({error})"}
    return json.dumps(output) if output else ""
