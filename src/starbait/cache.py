"""A tiny on-disk cache so repeated hook runs do not repeat API requests."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

TTL_SECONDS = 24 * 3600
VERSION = 1


def _path(repo: str) -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    digest = hashlib.sha256(repo.lower().encode()).hexdigest()[:32]
    return Path(base) / "starbait" / f"{digest}.json"


def load(repo: str) -> dict | None:
    try:
        entry = json.loads(_path(repo).read_text(encoding="utf-8"))
        if entry["version"] == VERSION and 0 <= time.time() - entry["saved_at"] < TTL_SECONDS:
            return entry["verdict"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def save(repo: str, verdict: dict) -> None:
    path = _path(repo)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=path.parent, delete=False, encoding="utf-8"
        ) as handle:
            json.dump({"version": VERSION, "saved_at": time.time(), "verdict": verdict}, handle)
        os.replace(handle.name, path)
    except OSError:
        pass  # a read-only home directory must not break the check
