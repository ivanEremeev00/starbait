# Data

Collected from GitHub's API on December 29, 2026, 00:24 to 00:52 UTC. Licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): reuse it with credit to "starbait, TG Harbor".

These repositories are listed so that people and tools can avoid them. Do not visit them or run anything
they offer. Suspicious hosts are defanged. A row in the first or third file is **not** an accusation.

## `github-500plus-2026-12-29.csv` (1,284 rows)

Every repository created since November 29 with 500 or more stars. Query: `created:>2026-11-28 stars:>=500`.

| Column | Meaning |
|---|---|
| `repo` | Owner and name |
| `stars`, `forks`, `open_issues` | Counts at collection |
| `created_at`, `pushed_at` | UTC |
| `language` | GitHub's label; empty if none |
| `fork_star_ratio` | Forks divided by stars |
| `in_cluster` | `1` if created December 13 or 14, labelled Rust, and the ratio is under 0.005 |

## `lure-repos-2026-12-29.csv` (1,538 rows)

Repositories whose published page contains the hidden link, the obfuscated command or a campaign host.

| Column | Meaning |
|---|---|
| `wave` | `2026-12-13` or `2026-12-22`, by creation date |
| `stars`, `forks`, `watchers`, `commits`, `releases`, `owner_followers` | Counts at collection |
| `repo_created_at`, `owner_created_at` | UTC |
| `owner_age_days` | Age of the account when it created the repository |
| `obfuscated_command` | `1` if the page builds a PowerShell command with `iex` split up |
| `link_in` | `meta` if the address is in the `install-link` tag, `script` if the page's script holds it |
| `current_host` | Host the command used at collection, defanged |
| `earlier_host` | A different host in one of the previous three versions, if any |
| `on_upstar_blocklist` | `1` if in Upstar's public list generated at 2026-12-29 00:31 UTC |
| `observed_at` | When we read the page |

## `controls-2026-12-29.csv` (1,214 rows)

Repositories without the lure page, used to measure false positives. `stratum` is `new_500plus` for the rest
of the first file, or the name of one of eight searches in [`scripts/collect.py`](../scripts/collect.py).

`python scripts/verify_report.py` recomputes the published numbers from these files.
