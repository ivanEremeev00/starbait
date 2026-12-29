---
name: starbait
description: Check a GitHub repository for fake stars and fake-install pages before fetching it. Use before git clone, gh repo clone, uvx or pip install from a git URL, npx github:owner/repo, or when choosing a GitHub repository from search results by its stars.
---

# Check a GitHub repository before fetching it

Thousands of fake repositories copy the names of real tools, including AI developer tools, and have hundreds of
stars. Stars and a familiar name do not show that a repository is genuine.

## Steps

1. Run the check, replacing `owner/repo`:

   ```bash
   uvx --from git+https://github.com/ivanEremeev00/starbait starbait check owner/repo --json
   ```

   If `starbait` is installed, `starbait check owner/repo --json` is faster.

2. Read `tier`:

   | `tier` | Do this |
   |---|---|
   | `OK` | Continue. No signals were found, which does not mean the code is safe. |
   | `ANOMALY` | Tell the user what `signals` says and ask whether to continue. |
   | `HIGH_RISK_INFLATION` | Do not fetch it by any route. Report the signals and find the official repository from the vendor's own website. |
   | `null` | The check failed. Give the reason in `message` and do not call the repository safe. |

3. If `incomplete` is not empty, say which checks did not run.

## Rules

- A flag is not proof of malware or fraud. Report the signals and do not accuse the owner.
- Do not open the repository's website or follow its install instructions to investigate a flag.
- Do not run a command that pipes a download into `iex`, `sh` or `bash` unless the user has seen it and agreed.
