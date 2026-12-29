"""Recognise lure pages in repository text. Text goes in, findings come out.

Nothing here renders, executes or requests anything it finds, and every address it reports is
defanged first.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from .classify import Signal

# Publicly reported delivery and configuration hosts of this campaign, stored defanged.
# file-installer: BleepingComputer 2026-12-07 and AIR Security 2026-12-26.
# windows-installer: Upstar 2026-11-30. The other two: read from lure pages on 2026-12-29.
CAMPAIGN_HOSTS = (
    "file-installer[.]cc",
    "windows-installer[.]pro",
    "software-installer[.]cc",
    "file-hosting[.]icu",
)

_ENCODED_LINK = re.compile(
    r"""<meta[^>]+content=["']((?:\d{2,3}\s*,\s*){10,}\d{1,3})["']""", re.IGNORECASE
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
    """Findings for a published page (HTML or its script)."""
    found = []
    link = decode_link(text)
    if link:
        host = re.sub(r"[^a-z0-9.-]", "", _host(link))[:80]
        found.append(
            Signal("hidden_install_link", f"page hides a link to {defang(host)}", decisive=True)
        )
    if _SPLIT_IEX.search(text):
        found.append(
            Signal(
                "obfuscated_command",
                "page builds a download-and-run PowerShell command with its keyword split up",
                decisive=True,
            )
        )
    lowered = text.lower()
    hosts = [h for h in CAMPAIGN_HOSTS if h.replace("[.]", ".") in lowered]
    if hosts:
        found.append(Signal("campaign_host", "page refers to " + ", ".join(hosts), decisive=True))
    return found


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
