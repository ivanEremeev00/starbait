"""A small read-only GitHub REST client built on urllib."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from . import __version__

API = "https://api.github.com"
MAX_BYTES = 2_000_000
MAX_TEXT_BYTES = 512_000  # file contents are searched for patterns, so keep them small


class GitHubError(Exception):
    code = "unavailable"


class NotFound(GitHubError):
    code = "not_found"


class RateLimited(GitHubError):
    code = "rate_limited"

    def __init__(self, message: str, reset: int | None = None):
        super().__init__(message)
        self.reset = reset


class _SameHostRedirects(urllib.request.HTTPRedirectHandler):
    """Follow API redirects for renamed repositories, but never carry the token elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: PLR0913
        target = urlsplit(newurl)
        if (target.scheme, target.netloc) != ("https", "api.github.com"):
            raise GitHubError("refused a redirect away from api.github.com")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def last_page(link_header: str | None) -> int | None:
    match = re.search(r'[?&]page=(\d+)[^>]*>;\s*rel="last"', link_header or "")
    return int(match[1]) if match else None


class Client:
    def __init__(self, token: str | None = None, timeout: float = 5.0):
        self.token = token
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_SameHostRedirects)

    @classmethod
    def from_env(cls, timeout: float = 5.0) -> Client:
        return cls(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"), timeout)

    def _get(self, path: str, accept: str, limit: int = MAX_BYTES) -> tuple[bytes, Any]:
        headers = {
            "Accept": accept,
            "User-Agent": f"starbait/{__version__}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(API + path, headers=headers)
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                return response.read(limit), response.headers
        except urllib.error.HTTPError as error:
            error.close()
            if error.code in (404, 451):
                raise NotFound("not found, private, or removed by GitHub") from None
            if error.code == 429 or (
                error.code == 403
                and (
                    error.headers.get("x-ratelimit-remaining") == "0"
                    or error.headers.get("retry-after")
                )
            ):
                reset = error.headers.get("x-ratelimit-reset") or ""
                raise RateLimited(
                    "GitHub API rate limit reached; set GITHUB_TOKEN to raise it",
                    int(reset) if reset.isdigit() else None,
                ) from None
            if error.code == 401:
                raise GitHubError("GitHub rejected the token in GITHUB_TOKEN/GH_TOKEN") from None
            raise GitHubError(f"GitHub API returned HTTP {error.code}") from None
        except (urllib.error.URLError, OSError) as error:
            raise GitHubError(f"could not reach the GitHub API ({type(error).__name__})") from None

    def json(self, path: str) -> Any:
        return self._json(path)[0]

    def _json(self, path: str) -> tuple[Any, Any]:
        body, headers = self._get(path, "application/vnd.github+json")
        try:
            return json.loads(body), headers
        except ValueError:
            raise GitHubError("GitHub API returned an unreadable response") from None

    def count(self, path: str) -> int:
        """Count a collection with one request, using the last page number."""
        sep = "&" if "?" in path else "?"
        data, headers = self._json(f"{path}{sep}per_page=1")
        return last_page(headers.get("Link")) or len(data)

    def text(self, repo: str, path: str) -> str | None:
        try:
            body, _ = self._get(
                f"/repos/{repo}/contents/{quote(path)}",
                "application/vnd.github.raw+json",
                MAX_TEXT_BYTES,
            )
        except NotFound:
            return None
        return body.decode("utf-8", "replace")

    def readme(self, repo: str) -> str | None:
        try:
            body, _ = self._get(
                f"/repos/{repo}/readme", "application/vnd.github.raw+json", MAX_TEXT_BYTES
            )
        except NotFound:
            return None
        return body.decode("utf-8", "replace")

    def listing(self, repo: str, path: str) -> list[dict]:
        try:
            data = self.json(f"/repos/{repo}/contents/{quote(path)}")
        except NotFound:
            return []
        return data if isinstance(data, list) else []

    def search(self, query: str, page: int = 1) -> dict:
        params = urlencode({"q": query, "per_page": 100, "page": page})
        return self.json(f"/search/repositories?{params}")
