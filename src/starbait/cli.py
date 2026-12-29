"""Command line entry point.

Exit codes: 0 completed, 1 could not complete, 2 flagged (only with --strict), 64 bad usage.
"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__

EXIT_ERROR = 1
EXIT_FLAGGED = 2
EXIT_USAGE = 64
CAVEAT = "Signals, not proof. A flag does not mean malware, and OK does not mean safe."


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # argparse uses 2, which --strict needs for "flagged"
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="starbait", description=__doc__.splitlines()[0])
    parser.description = "Check a GitHub repository for fake-star and lure signals."
    parser.add_argument("--version", action="version", version=f"starbait {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    check = commands.add_parser("check", help="check one repository")
    check.add_argument("repo", help="owner/repo or a GitHub URL")
    check.add_argument("--json", action="store_true", help="machine-readable output")
    check.add_argument("--strict", action="store_true", help="exit 2 unless the tier is OK")

    scan = commands.add_parser("scan-trending", help="scan newly popular repositories")
    scan.add_argument("--days", type=int, default=30)
    scan.add_argument("--min-stars", type=int, default=500)
    scan.add_argument("--from-csv", metavar="FILE", help="analyse a saved snapshot offline")
    scan.add_argument("--json", action="store_true", help="machine-readable output")
    scan.add_argument("--strict", action="store_true", help="exit 2 if a burst is found")

    hook = commands.add_parser("hook-check", help="Claude Code PreToolUse hook (JSON on stdin)")
    hook.add_argument(
        "--mode",
        choices=["auto", "deny", "ask", "warn"],
        default="auto",
        help="for HIGH_RISK_INFLATION: auto denies on a lure page and asks on statistics alone",
    )
    return parser


def parse_repo(value: str) -> str | None:
    from .commands import _from_urls, _short

    value = value.strip().rstrip("/")
    names = _from_urls([value]) or _short(value)
    return names[0] if names else None


def _print_json(data: dict) -> None:
    import json

    print(json.dumps(data, indent=2, ensure_ascii=False))


def _check(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from .classify import OK
    from .github import Client, GitHubError
    from .inspect import inspect

    repo = parse_repo(args.repo)
    if not repo:
        print("starbait: expected owner/repo or a GitHub URL", file=sys.stderr)
        return EXIT_USAGE
    try:
        result = inspect(repo, Client.from_env())
    except GitHubError as error:
        if args.json:
            _print_json(
                {
                    "schema": 1,
                    "repo": repo,
                    "tier": None,
                    "error": error.code,
                    "message": str(error),
                }
            )
        else:
            print(f"starbait: {repo} was not checked: {error}", file=sys.stderr)
        return EXIT_ERROR

    facts = result.facts
    flagged = result.tier != OK
    if args.json:
        _print_json(
            {
                "schema": 1,
                "repo": facts.repo,
                "tier": result.tier,
                "flagged": flagged,
                "signals": [
                    {"id": s.id, "detail": s.detail, "decisive": s.decisive} for s in result.signals
                ],
                "facts": {
                    "stars": facts.stars,
                    "forks": facts.forks,
                    "watchers": facts.watchers,
                    "created_at": facts.created_at.isoformat(),
                    "owner_created_at": facts.owner_created_at
                    and facts.owner_created_at.isoformat(),
                    "owner_followers": facts.owner_followers,
                    "commits": facts.commits,
                    "contributors": facts.contributors,
                    "releases": facts.releases,
                    "archived": facts.archived,
                    "language": facts.language,
                },
                "incomplete": result.incomplete,
                "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "caveat": CAVEAT,
            }
        )
    else:
        shown = {
            "stars": facts.stars,
            "forks": facts.forks,
            "watchers": facts.watchers,
            "commits": facts.commits,
            "contributors": facts.contributors,
            "releases": facts.releases,
        }
        print(f"{result.tier}  {facts.repo}")
        print("  " + "  ".join(f"{k} {v:,}" for k, v in shown.items() if v is not None))
        for signal in result.signals:
            print(f"  {'!!' if signal.decisive else ' -'} {signal.detail}")
        for item in result.incomplete:
            print(f"   ? not checked: {item}")
        print(f"  {CAVEAT}")
    return EXIT_FLAGGED if args.strict and flagged else 0


def _scan(args: argparse.Namespace) -> int:
    from . import scan
    from .classify import ANOMALY
    from .github import Client, GitHubError

    if args.days < 1 or args.min_stars < 1:
        print("starbait: --days and --min-stars must be positive", file=sys.stderr)
        return EXIT_USAGE
    try:
        if args.from_csv:
            rows = scan.from_csv(args.from_csv)
        else:
            rows = scan.from_github(Client.from_env(timeout=20), args.days, args.min_stars)
    except (GitHubError, OSError, KeyError, ValueError) as error:
        print(f"starbait: scan failed: {error}", file=sys.stderr)
        return EXIT_ERROR
    report = scan.summarize(rows)
    if args.json:
        _print_json(report)
    else:
        print(f"{report['total']:,} repositories, {report['total_stars']:,} stars")
        for burst in report["bursts"]:
            print(
                f"BURST  {burst['size']:,} near-zero-fork {burst['language'] or 'unlabelled'} "
                f"repositories, {burst['stars']:,} stars, created "
                f"{burst['first_created_at']} to {burst['last_created_at']}"
            )
        print(
            f"{report['in_bursts']:,} of {report['total']:,} in bursts "
            f"({report['burst_share']:.1%})"
        )
        odd = [r for r in report["repos"] if r["tier"] == ANOMALY]
        print(f"\n{len(odd)} other repositories with near-zero forks (anomaly only):")
        for row in odd:
            print(f"  {row['stars']:>7,} stars {row['forks']:>3} forks  {row['repo']}")
        clean = [r for r in report["repos"] if r["tier"] == "OK"]
        print(f"\nTop {min(20, len(clean))} of {len(clean)} with normal fork counts:")
        for row in clean[:20]:
            print(f"  {row['stars']:>7,} stars {row['forks']:>6,} forks  {row['repo']}")
        print(f"\n{CAVEAT}")
    return EXIT_FLAGGED if args.strict and report["in_bursts"] else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return _check(args)
    if args.command == "scan-trending":
        return _scan(args)
    from .hook import run

    output = run(sys.stdin.read(), args.mode)
    if output:
        print(output)
    return 0


def entrypoint() -> None:
    try:
        code = main()
    except KeyboardInterrupt:
        code = 130
    except BrokenPipeError:
        code = 0
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except BrokenPipeError:
        pass
    # Skip interpreter shutdown: it would wait for a request the hook has already given up on.
    os._exit(code)


if __name__ == "__main__":
    entrypoint()
