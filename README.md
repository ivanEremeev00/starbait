# starbait

**68% of the new GitHub repos that reached 500 stars this month belong to one fake-install campaign.**

That is 868 of 1,284 repositories. They were created within the same 24 hours, hold 573,666 stars and
3 forks between them, and every one carries a page with a button that copies an obfuscated download-and-run
command to your clipboard. A second wave of 670 is waiting at 455 to 490 stars, and 192 of those are named after AI
and developer tools: `claude-code-cli`, `gemini-cli`, `mcp-inspector`, `litellm`.

![Column chart: about 13 new repositories a day reach 500 stars, except December 13 and 14, when one cluster adds 868](charts/dec13-14-spike.png)

Check a repository before you, or your coding agent, clone it:

```bash
uvx --from git+https://github.com/ivanEremeev00/starbait starbait check owner/repo
```

No account, no dependencies, about a second per check. [Read the investigation](REPORT.md) or
[open the data](data/). The report is also on the web, [in English](https://tgharbor.fyi/research/github-fake-star-clickfix-2026-12/)
and [in Russian](https://tgharbor.fyi/ru/research/github-fake-star-clickfix-2026-12/).

## T+50h takedowns and third domain rotation (2026-12-31)

GitHub returned `NOT_FOUND` for **929 of the 1,538 repositories (60.4%)** at both 16:58 and 17:20 UTC.
The [host audit](scripts/verify_rotation.py) finished at 17:20 UTC. It read the install links in the
default-branch files of all 609 survivors through GitHub’s API and found three hosts.

| Install host on Dec 31 | Dec 13 wave | Dec 22 wave | All survivors |
|---|---:|---:|---:|
| `filecenter[.]cc` | 238 | 355 | 593 |
| `download-center[.]cc` | 2 | 12 | 14 |
| `file-installer[.]cc` | 2 | 0 | 2 |
| **Total** | **242** | **367** | **609** |

Verisign RDAP dates the registration of `filecenter[.]cc` to **2026-12-31T15:59:36Z**.
It lists the same two Cloudflare nameservers as `download-center[.]cc`, `jasper.ns.cloudflare.com`
and `karsyn.ns.cloudflare.com`. Comparing each switch commit with its parent confirmed that all
593 changed from `download-center[.]cc` to `filecenter[.]cc`. The first commit was timestamped
16:18:42 UTC. GitHub recorded the pushes from **16:18:43 to 16:26:04 UTC**, starting **19m 07s**
after registration. The last switch commit was also timestamped 16:26:04 UTC.

We reported the list to GitHub on December 29 at about 14:30 UTC.

| Check (UTC) | Online | Gone | Dec 13 wave, gone | Dec 22 wave, gone |
|---|---:|---:|---:|---:|
| Dec 29, 00:48 (baseline) | 1,538 | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) |
| Dec 29, 15:04 | 1,480 | 58 (3.8%) | 25 (2.9%) | 33 (4.9%) |
| Dec 29, 19:34 | 1,057 | 481 (31.3%) | 205 (23.6%) | 276 (41.2%) |
| Dec 30, 08:02 | 914 | 624 (40.6%) | 348 (40.1%) | 276 (41.2%) |
| Dec 30, 15:02 | 611 | 927 (60.3%) | 625 (72.0%) | 302 (45.1%) |
| **Dec 31, 17:20** | **609** | **929 (60.4%)** | **626/868 (72.1%)** | **303/670 (45.2%)** |

"Gone" means that GitHub's API no longer returns the repository. It does not say who removed it or why.

### T+24h Takedown & Domain Rotation Log (2026-12-30 15:02 UTC)

`download-center[.]cc` was registered at 2026-12-29T12:08:09Z (RDAP). The first commits that
switch to it came 18 minutes later, at 12:26 UTC. Of the 599 surviving repositories whose switch we could date from the
history of `docs/index.html`, 414 moved between 12:26 and 12:35 UTC, before our report, and 185 between 15:53 and
16:41 UTC. A push from 22:11 to 22:19 UTC then changed the path of the link on the same domain. We read the pages of
all 611 survivors on December 30. Of those, 609 had addresses of the form `hxxps://download-center[.]cc/v1/…`, and 2 still had
`file-installer[.]cc`. Do not open them. A search for a third wave found no new repositories.

The files in [`data/`](data/) stay as they were on December 29. The
[full write-up](https://tgharbor.fyi/research/github-fake-star-clickfix-2026-12/) has the same update.

## Block these repos in Claude Code

Install the command:

```bash
uv tool install git+https://github.com/ivanEremeev00/starbait
```

Add this to `~/.claude/settings.json`. If you already have a `PreToolUse` list, add the inner object to it.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|PowerShell",
        "hooks": [{ "type": "command", "command": "starbait hook-check", "timeout": 10 }]
      }
    ]
  }
}
```

Before Claude Code runs `git clone`, `gh repo clone`, `uvx --from git+…`, `npx github:…`,
`pip install git+…` and similar commands, the hook looks up the GitHub repository:

| Result | What happens |
|---|---|
| Nothing unusual | Silent. Your normal permission rules apply. |
| Statistical anomaly | The command runs, with a note to you and to Claude. |
| Strong inflation signals, no other evidence | Claude Code asks you first. |
| One sign of a lure page | Claude Code asks you first. An article about the campaign can contain the same text. |
| Two different signs of a lure page, or a repo in the published list | Blocked, with the reason. |
| GitHub is slow, down, or rate limiting | The command runs, with a note that nothing was checked. |
| The repository is private or does not exist | Silent. There is nothing public to check. |

The hook gives up after 3 seconds and caches answers for a day. To allow a repository you trust, set
`"env": { "STARBAIT_ALLOW": "owner/repo" }` in the same settings file.

**In CI and other headless runs, use `starbait hook-check --mode warn`.** `claude -p` has nobody to ask,
so Claude Code treats "ask" as a denial, and an honest project with unusual numbers would be blocked. With `warn`
nothing is blocked, not even a listed repository: the findings are passed on as a note.

### Cursor, Antigravity, OpenClaw and other agents

Only Claude Code gets an enforced hook. Other agents can follow an instruction instead: copy
[`skills/starbait/SKILL.md`](skills/starbait/SKILL.md) into your agent's skills folder, or paste the
block from [`AGENTS.md`](AGENTS.md#for-agents-that-use-starbait) into your project's `AGENTS.md`.

## Commands

| Command | Use |
|---|---|
| `starbait check <owner/repo or URL> [--json] [--strict]` | Check one repository. |
| `starbait scan-trending [--days 30] [--min-stars 500] [--json]` | Scan newly popular repositories for coordinated bursts. |
| `starbait scan-trending --from-csv data/github-500plus-2026-12-29.csv` | Reproduce the headline number offline. |
| `starbait hook-check [--mode auto\|deny\|ask\|warn]` | The Claude Code hook. |

Exit codes: `0` finished, `1` could not check, `2` flagged (only with `--strict`), `64` wrong usage.

Without a token, GitHub allows 60 API requests an hour. Set `GITHUB_TOKEN` to raise that; it is sent
only to `api.github.com`. starbait contacts no other host and has no telemetry.

## How it decides

GitHub [closed public stargazer lists](https://github.blog/changelog/2026-06-30-upcoming-access-restrictions-to-public-api-endpoints-and-ui-views/)
in 2026, so starbait does not look at who starred a repository. It uses what is still public:

- **Popularity shape:** stars against forks, stars against watchers, and stars per day.
- **Owner age:** how old the account was when it created the repository.
- **The repository's own GitHub Pages site,** read as text through the API and never opened: hidden
  install links, a PowerShell command with its keyword split up, or a host from this campaign.

| Tier | Meaning |
|---|---|
| `OK` | None of the combinations below. It does not mean safe. |
| `ANOMALY` | Unusual numbers, or one sign of a lure page. Often innocent. |
| `HIGH_RISK_INFLATION` | Two different signs of a lure page, a repo in the published list, or all four statistical signals together. |

## An anomaly is not proof

- **Few forks prove nothing.** Lists, mirrors, books and datasets collect stars without forks. That
  signal alone never goes above `ANOMALY`.
- **We tested the statistical rule on 1,214 other repositories.** It rated 4 as high risk and 32 as
  anomalies. We have not shown that any of those 36 did anything wrong.
- **The rule was tuned on this campaign.** It catches all 1,538 of these repositories partly because
  we had seen them. The next campaign will look different.
- **We did not download the malware.** The link between these pages and an infostealer comes from
  [BleepingComputer](https://www.bleepingcomputer.com/news/security/hackers-flood-github-with-fake-windows-apps-in-clickfix-attacks/)
  and [AIR Security](https://www.air.security/blog-posts/the-naughty-list), who analysed files from
  an earlier host of this campaign.
- **A write-up can still be blocked.** A page that contains two of the signs, such as a campaign host in
  working form and the split-up command, looks like a lure to starbait. Add it to `STARBAIT_ALLOW`.
- **A command that hides its target gets past the hook.** It reads ordinary commands. It is not a
  sandbox.

If your repository is flagged by mistake, open an issue.

## Credit

This campaign was not discovered here. [Upstar](https://dev.to/alone225/214-github-accounts-39-minutes-215-fake-windows-apps-2dl4)
exposed the network in November and already lists 1,023 of these 1,538 repositories in its public
blocklist. BleepingComputer analysed the malware, and AIR Security counted the farm at 1,438 live
projects on December 25. This repository adds a full list with evidence for each entry, a
reproducible method, and a check that runs before the clone.

## Development

```bash
uv run pytest
uv run ruff check .
uv run python scripts/verify_report.py   # recomputes the numbers that come from the data files
```

Code is MIT. The data is [CC BY 4.0](data/README.md).

---

Built by Ivan Eremeev · [TG Harbor](https://tgharbor.fyi/)
