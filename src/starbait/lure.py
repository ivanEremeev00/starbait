"""Recognise lure pages in repository text. Text goes in, findings come out.

Nothing here renders, executes or requests anything it finds, and every address it reports is
defanged first.
"""

from __future__ import annotations

import re
from dataclasses import replace
from urllib.parse import urlsplit

from .classify import Signal

# Publicly reported delivery and configuration hosts of this campaign, stored defanged.
# file-installer: BleepingComputer 2026-12-07 and AIR Security 2026-12-26.
# windows-installer: Upstar 2026-11-30. software-installer and file-hosting: read from lure pages
# on 2026-12-29. download-center: registered on 2026-12-29, read from lure pages on 2026-12-30.
# On 2026-12-31, 593 repositories switched their install links from download-center to filecenter.
CAMPAIGN_HOSTS = (
    "file-installer[.]cc",
    "windows-installer[.]pro",
    "software-installer[.]cc",
    "download-center[.]cc",
    "filecenter[.]cc",
    "file-hosting[.]icu",
)

# Pages are hostile input, so every repeat is bounded or cannot overlap another. The gap excludes
# "<" as well, so a run of unclosed <meta tags cannot make each of them scan the same text.
_ENCODED_LINK = re.compile(
    r"""<meta\b[^<>]{0,300}?content=["']((?:\d{2,3}\s{0,8},\s{0,8}){10,2000}\d{1,3})["']""",
    re.IGNORECASE,
)
_SPLIT_IEX = re.compile(r"""['"]i['"]\s*\+\s*['"]e['"]\s*\+\s*['"]x['"]""", re.IGNORECASE)
_LINK = re.compile(r"https?://[^\s\"'<>)\]]+", re.IGNORECASE)
_ARCHIVE = re.compile(r"\.(?:zip|rar|7z|exe|msi|iso)(?:[?#]|$)", re.IGNORECASE)
_FILE_HOSTS = (
    "mediafire.com",
    "mega.nz",
    "gofile.io",
    "anonfiles.com",
    "dropbox.com",
    "pixeldrain.com",
)
_GITHUB_HOSTS = ("github.com", "githubusercontent.com")


def defang(value: str) -> str:
    return re.sub(r"^http", "hxxp", value, flags=re.IGNORECASE).replace(".", "[.]")


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _on(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def decode_link(text: str) -> str | None:
    """Decode a link hidden as comma-separated character codes in a <meta> tag."""
    for match in _ENCODED_LINK.finditer(text):
        codes = [int(c) for c in match[1].split(",")]
        if all(9 <= c <= 126 for c in codes):
            first_line = "".join(map(chr, codes)).split("\n")[0].strip()
            if first_line.lower().startswith(("http://", "https://")):
                return first_line
    return None


def page_findings(text: str) -> list[Signal]:
    """Findings for one file of a published page (HTML or a script), none of them decisive yet."""
    found = []
    link = decode_link(text)
    if link:
        host = re.sub(r"[^a-z0-9.-]", "", _host(link))[:80]
        found.append(Signal("hidden_install_link", f"page hides a link to {defang(host)}"))
    if _SPLIT_IEX.search(text):
        found.append(
            Signal(
                "obfuscated_command",
                "page contains a PowerShell run keyword split into pieces",
            )
        )
    lowered = text.lower()
    hosts = [h for h in CAMPAIGN_HOSTS if h.replace("[.]", ".") in lowered]
    if hosts:
        found.append(Signal("campaign_host", "page refers to " + ", ".join(hosts)))
    return found


def corroborate(found: list[Signal]) -> list[Signal]:
    """Merge findings from every file of a page. Two different kinds together are decisive.

    One kind alone is not: an article about the campaign may name a host or quote the split
    keyword. All 1,538 published lures have at least two kinds.
    """
    unique: dict[str, Signal] = {}
    for signal in found:
        unique.setdefault(signal.id, signal)
    return [replace(s, decisive=len(unique) >= 2) for s in unique.values()]


def readme_findings(text: str) -> list[Signal]:
    """Weak hint: the README sends people to an archive or installer outside GitHub."""
    for url in _LINK.findall(text):
        host = _host(url)
        if _on(host, _FILE_HOSTS) or (
            _ARCHIVE.search(url) and host and not _on(host, _GITHUB_HOSTS)
        ):
            clean = re.sub(r"[^a-z0-9.-]", "", host)[:80]
            return [Signal("offsite_download", f"README links a download on {defang(clean)}")]
    return []
