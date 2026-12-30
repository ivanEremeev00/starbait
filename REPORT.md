# 68% of new GitHub repos with 500+ stars this month are one fake-install campaign

Ivan Eremeev, TG Harbor. Data collected December 29, 2026, 00:24 to 00:52 UTC. Suspicious addresses are
defanged. Do not open them.

**Update, December 30, 15:02 UTC:** 927 of the 1,538 repositories (60.3%) are gone, and 609 of the 611 still
online point to a new domain, `download-center[.]cc`. See the
[log in the README](README.md#t24h-takedown--domain-rotation-log-2026-12-30-1502-utc). Everything below describes
the snapshot of December 29.

## Summary

- **1,284** repositories created since November 29 had 500 or more stars on December 29. **868 of
  them (67.6%)** were created between 00:52 UTC on December 13 and 00:47 UTC on December 14.
- Those 868 belong to **868 different accounts**, each less than a week old at the time. They hold
  **573,666 stars** and **3 forks** in total. Every one sits between 640 and 684 stars.
- They use the names of real products, among them ZBrush, Ansys Mechanical, JetBrains Fleet, Netdata
  and many audio plugins.
- **All 868 carry the same kind of install page.** Its button copies a PowerShell command that
  downloads a script and runs it. The address is hidden as a list of character codes, or loaded by a
  script.
- **670 more repositories** with the same page were created on December 22 and 23. They sit at 455 to
  490 stars, just under our 500-star cutoff. **192** are named after AI and developer tools.
- On December 28, **1,102** of the 1,538 repositories pointed to a new domain, `software-installer[.]cc`. The
  first was switched 49 minutes after that domain was registered.
- All 1,538 were online when we checked.

## What is new here, and what is not

We did not discover this campaign.

| Date | Source | Finding |
|---|---|---|
| Nov 30 | [Upstar](https://dev.to/alone225/214-github-accounts-39-minutes-215-fake-windows-apps-2dl4) | 214 accounts and 215 fake Windows apps, with the same "Open reference page" button. Updated Dec 7 with 267 and 460 more. |
| Dec 7 | [BleepingComputer](https://www.bleepingcomputer.com/news/security/hackers-flood-github-with-fake-windows-apps-in-clickfix-attacks/) | The command fetched a script from `file-installer[.]cc`, which installed an infostealer. |
| Dec 9 | [SafeDep](https://safedep.io/blog/github-clickfix-cheat-campaign) | 171 fake cheats and cracks that use the same clipboard trick. We think this is a different campaign; SafeDep does not say so. |
| Dec 26 | [AIR Security](https://www.air.security/blog-posts/the-naughty-list) | At least 1,438 live projects in this farm on Dec 25, the hidden `install-link` tag, and the group's first malicious AI agent skills. |

Upstar's [public blocklist](https://upstar.dev/blocklist.json), generated at 00:31 UTC on December 29,
already contained 655 of the 868 repositories and 368 of the 670.

What this report adds:

1. The share of GitHub's newly popular repositories that the campaign takes up.
2. A complete list for both waves, with evidence for each repository.
3. The move to `software-installer[.]cc` on December 28. We searched and found no earlier public
   mention, but we may have missed one.
4. A method anyone can rerun without stargazer lists.

## How it was found

We searched for every repository created since November 29 with at least 500 stars, to see what was
genuinely popular. On a typical day 13 such repositories are created. On December 13 and 14, one cluster
added 868.

Three facts from a plain search result separate the cluster: creation time, language label (all 868
are labelled Rust), and fewer than one fork per 200 stars. None of the other 416 repositories shares
all three. `starbait scan-trending` finds the same 868 with a general rule: 20 or more repositories
with near-zero forks, in one language, created within 24 hours.

### Why not look at who gave the stars?

Older detectors studied the accounts behind the stars. GitHub
[restricted those lists](https://github.blog/changelog/2026-06-30-upcoming-access-restrictions-to-public-api-endpoints-and-ui-views/)
to admins and collaborators after a June 30, 2026 notice, saying they were being misused for spam.
Star, fork and watcher counts, creation dates and file contents are still public. This report uses
only those.

It also means that **we cannot show who gave these stars or whether anyone paid for them.** We infer
coordination from the pattern: 868 unrelated product names, on 868 new accounts, all within 44 stars of
each other.

## What is in the repositories

| | Dec 13 wave | Dec 22 wave |
|---|---:|---:|
| Repositories | 868 | 670 |
| Different owners | 868 | 670 |
| Stars, lowest / median / highest | 640 / 661 / 684 | 455 / 474 / 490 |
| Repositories with a watcher | 2 | 0 |
| Labelled Rust | 868 | 670 |
| Carry the install page | 868 | 670 |
| Build an obfuscated command | 868 | 670 |

The two waves share no owner. The youngest account was about two hours old when it created its
repository, and the oldest about seven days.

In the December 13 wave, 867 of the 868 READMEs follow one of two templates: badges, a cover image, one large
button with the alt text "Open reference page", and pages of plausible instructions for the real
product. The remaining README just says "WIP". Many add a disclaimer that the page is not affiliated
with the vendor. The button leads to the account's own GitHub Pages site.

### What the page does

We read the page source as text through GitHub's API. We did not open the pages in a browser, run their
scripts, or contact the hosts they name.

1. The page says "Install [product] for Windows 10/11" and shows a command with a copy button.
2. In 1,452 repositories the address sits in a `<meta name="install-link">` tag as character codes, such
   as `104,116,116,112,115…` for `https`. In the other 86 the script holds it.
3. The script builds a PowerShell command that downloads that address and passes the result to
   `iex`, which runs it. The word is written as `'i'+'e'+'x'`, which hides it from a simple text search.

This technique is known as ClickFix: the victim pastes and runs the command, so nothing arrives as a
suspicious download.

### Where it points

| Host | Repositories on Dec 29 | Public reporting |
|---|---:|---|
| `software-installer[.]cc` | 1,102 | None found. Registered Dec 28 at 11:18 UTC, according to the registry. |
| `file-installer[.]cc` | 436 | Infostealer (BleepingComputer, Dec 7); remote-control bot (AIR Security, Dec 26). |

The two hosts are connected. The page history shows that 1,016 of the 1,102 repositories used
`file-installer[.]cc` in an earlier version of the page. The new address also keeps the path
`/v1/6b9ajgy63r`, which AIR Security had published as an indicator for the old one.

**We did not download what either host serves today.** AIR Security and
[DugganUSA](https://dugganusa.com/post/github-fake-windows-apps-clickfix-file-installer-infostealer)
report that the server returns a harmless script to browsers and the real one to PowerShell, so a
clean-looking response would prove nothing.

### Timeline, UTC

| When | Event |
|---|---|
| Dec 7 to 13 | Accounts for the first wave are created, in bursts |
| Dec 13, 00:52 to Dec 14, 00:47 | 868 repositories are created |
| Dec 17 | Commits titled "Hardcode install link in landing page" appear across the first wave |
| Dec 21 | Most accounts for the second wave are created |
| Dec 22, 22:16 to Dec 23, 09:42 | 670 repositories are created |
| Dec 24 | Commits titled "Update installer command URL" |
| Dec 28, 11:18 | `software-installer[.]cc` is registered |
| Dec 28, 12:07 to 12:43 | 1,102 repositories switch to it |
| Dec 29, 00:52 | All 1,538 repositories are still online |

## Why this matters for coding agents

A person might notice a one-week-old account. An agent told to "install the Gemini CLI" may only see a
familiar name and 480 stars.

Names in the December 22 wave include `claude-code-cli`, `claude-code-hooks`, `gemini-cli`, `openai-agents-sdk`,
`mcp-inspector`, `playwright-mcp`, `litellm`, `langchain`, `vllm` and `smolagents`. The real projects have
nothing to do with these copies. AIR Security found that the group had also begun writing skills that
tell an agent to run the command itself.

Cloning one of these repositories does not start the attack by itself. The danger is the page it leads
to and the instructions around it. Stopping at the clone keeps those instructions away from the agent.

### What to do

- **Go to the vendor's site for the repository link.** Do not pick a repository from search by its stars.
- **Never paste an install command you have not read,** above all one that ends in `iex` or `| sh`.
- **Add a check before the clone.** The [Claude Code hook](README.md#block-these-repos-in-claude-code)
  does this, and other tools can call `starbait check --json`.
- **If you ran one of these commands,** treat the computer as compromised. Change passwords from another
  device and sign out all active sessions.

## Limits and false positives

**The rule was built after we saw the cluster.** It rates all 1,538 repositories as high risk from
statistics alone, but that shows it describes this campaign, not that it will catch the next one.

**Controls.** We ran the same rule, without page evidence, on 1,214 other repositories:

| Group | Repositories | High risk | Anomaly |
|---|---:|---:|---:|
| Other new repositories with 500+ stars | 416 | 4 | 27 |
| Established lists, mirrors, books, dotfiles and mid-size projects | 798 | 0 | 5 |

The second group comes from the top of eight GitHub searches, so it is not a random sample. None of the
416 has the install page. **We have no evidence of wrongdoing by the 36 flagged controls.** They are not
named in this report, but the data files and the scan output include them. A project can gain stars quickly,
from a new account, with few forks, for honest reasons.

**The counts are a snapshot.**

- We could only see repositories that were still online on December 29. Anything GitHub had already
  removed is missing.
- The December 22 wave is a minimum. We searched repositories created since December 20 with 350 to 499 stars and at
  most 2 forks.
- Star counts keep changing. The headline uses the first snapshot. The evidence file was collected about 25
  minutes later.
- Upstar's list leaves out entries it is less sure about, so a repository missing from it was not
  necessarily missed.

**Malware.** We are confident that these pages are lures, because the code that builds the
obfuscated command is in the repositories. What that command installs today is outside what we tested.

## Reproduce it

Everything below works offline except the last block.

```bash
git clone https://github.com/ivanEremeev00/starbait && cd starbait

# the headline: 868 of 1,284
uv run starbait scan-trending --from-csv data/github-500plus-2026-12-29.csv

# the numbers that come from the data files
python scripts/verify_report.py

# the chart
python scripts/make_chart.py
```

```bash
# today's numbers, from GitHub
GITHUB_TOKEN=$(gh auth token) uv run starbait scan-trending --days 30

# collect the evidence again; the captures contain hostile text, so keep them out of git
python scripts/collect.py raw/ --date 2026-12-29
python scripts/build_data.py raw/ data/
```

GitHub is likely to remove these repositories, so a later run will find fewer.

## Indicators

| Type | Value |
|---|---|
| Host | `software-installer[.]cc` |
| Host | `file-installer[.]cc` |
| Host, since December 29, 12:26 UTC | `download-center[.]cc` (not in the snapshot) |
| Host, configuration | `file-hosting[.]icu` |
| Path | `/v1/6b9ajgy63r`, `/v1/j3s1bcgabb` |
| Page marker | `<meta name="install-link" content="` followed by comma-separated numbers |
| Script marker | `'i'+'e'+'x'` |
| README marker | Button image `assets/Click-light.svg` with the alt text "Open reference page" |
| Repositories | [`data/lure-repos-2026-12-29.csv`](data/lure-repos-2026-12-29.csv) |

## Corrections

If a repository is listed by mistake, open an issue. Corrections will be recorded here with a date.
