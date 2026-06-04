"""Simple disk-backed cache with a time-to-live (TTL).

Used to satisfy the requirement: *"Cache results to avoid repeated API calls
within a 1-hour window."* Both the Google News fetch and the Claude analysis
are cached by topic, so re-generating the same brief inside the TTL performs
zero network/API calls.

The cache is intentionally dependency-free (plain JSON files) so it works
identically on a laptop and on Streamlit Community Cloud.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Callable, Optional

from . import config


def _slug(key: str) -> str:
    """Stable, filesystem-safe filename for an arbitrary cache key."""
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return f"{digest}.json"


def _path(key: str) -> str:
    return os.path.join(config.CACHE_DIR, _slug(key))


def get(key: str, ttl: Optional[int] = None) -> Optional[Any]:
    """Return the cached value for ``key`` if present and not expired."""
    ttl = config.CACHE_TTL_SECONDS if ttl is None else ttl
    path = _path(key)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            record = json.load(fh)
    except (json.JSONDecodeError, OSError):
        return None

    if time.time() - record.get("stored_at", 0) > ttl:
        return None  # expired
    return record.get("value")


def set(key: str, value: Any) -> None:
    """Persist ``value`` under ``key`` with the current timestamp."""
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    record = {"stored_at": time.time(), "value": value}
    tmp = _path(key) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False)
    os.replace(tmp, _path(key))  # atomic on the same filesystem


def get_or_compute(
    key: str,
    compute: Callable[[], Any],
    ttl: Optional[int] = None,
) -> tuple[Any, bool]:
    """Return cached value or compute, store, and return it.

    Returns ``(value, from_cache)`` so callers can surface a "served from
    cache" indicator in the UI.
    """
    cached = get(key, ttl=ttl)
    if cached is not None:
        return cached, True
    value = compute()
    set(key, value)
    return value, False


def age_seconds(key: str) -> Optional[float]:
    """Seconds since ``key`` was stored, or None if absent."""
    path = _path(key)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            record = json.load(fh)
    except (json.JSONDecodeError, OSError):
        return None
    return time.time() - record.get("stored_at", 0)
