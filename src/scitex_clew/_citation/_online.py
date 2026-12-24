#!/usr/bin/env python3
"""Polite HTTP for the online DOI resolvers: identity, rate limit, cache.

The offline corpora (crossref-local, openalex-local) lag the registries, so a
DOI minted last month is missing from them. The online resolvers in
:mod:`._resolve` (Crossref, DataCite, PubMed) ask the authority instead. They
share the rules here so every request clew sends is a well-behaved one:

* **Identity.** A generic client name (``scitex-clew/<version>`` and the
  project URL) in ``User-Agent``. Never a personal e-mail: the user did not
  agree to hand their address to a third party.
* **Rate limit.** At most one request per ``min_interval`` seconds per host
  (Crossref's public pool and NCBI's keyless limit are both a few per
  second). A ``429`` / ``503`` is retried once after the server's
  ``Retry-After`` (capped), then reported as unavailable, never as a miss.
* **Cache.** A JSON file per (host, URL) under
  ``$SCITEX_CLEW_DOI_CACHE`` (default ``~/.scitex/clew/cache/doi``). Answers
  (a record, or a definite 404) are kept for :data:`CACHE_TTL_SECONDS`;
  failures are never cached. ``SCITEX_CLEW_DOI_CACHE=off`` disables it.

:func:`get_json` returns the parsed JSON, ``None`` for a 404, or raises
:class:`~._resolve.ResolverUnavailable`-compatible :class:`OnlineUnavailable`.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

#: Cache directory override; ``off`` disables the cache.
CACHE_ENV = "SCITEX_CLEW_DOI_CACHE"

#: How long a cached answer (record or definite 404) is reused.
CACHE_TTL_SECONDS = 7 * 24 * 3600

#: The longest ``Retry-After`` clew waits before retrying once.
MAX_RETRY_AFTER = 10.0

#: Sentinel stored in the cache for a definite "no such DOI" (HTTP 404).
_MISS = {"__clew_cache__": "miss"}


class OnlineUnavailable(RuntimeError):
    """The service could not answer (network, rate limit, server error)."""


def user_agent() -> str:
    """``scitex-clew/<version> (+https://github.com/scitex-ai/scitex-clew)``."""
    try:
        version = importlib.metadata.version("scitex-clew")
    except importlib.metadata.PackageNotFoundError:
        version = "unknown"
    return f"scitex-clew/{version} (+https://github.com/scitex-ai/scitex-clew)"


# -- rate limit ---------------------------------------------------------------

_LOCK = threading.Lock()
_LAST_REQUEST: dict[str, float] = {}


def _wait_turn(host: str, min_interval: float) -> None:
    """Sleep until ``min_interval`` has passed since the last request to ``host``."""
    with _LOCK:
        now = time.monotonic()
        ready = _LAST_REQUEST.get(host, 0.0) + min_interval
        delay = max(0.0, ready - now)
        _LAST_REQUEST[host] = max(now, ready)
    if delay:
        time.sleep(delay)


# -- cache ----------------------------------------------------------------------


def cache_dir() -> Path | None:
    """The answer cache directory, or None when ``SCITEX_CLEW_DOI_CACHE=off``."""
    value = os.environ.get(CACHE_ENV, "").strip()
    if value.lower() in ("off", "none", "0", "false"):
        return None
    if value:
        return Path(value).expanduser()
    base = os.environ.get("SCITEX_DIR") or str(Path.home() / ".scitex")
    return Path(base).expanduser() / "clew" / "cache" / "doi"


def _cache_path(url: str) -> Path | None:
    root = cache_dir()
    if root is None:
        return None
    return root / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".json")


def _cache_read(url: str) -> tuple[bool, Any]:
    """``(hit, payload)``; ``payload`` is :data:`_MISS` for a cached 404."""
    path = _cache_path(url)
    if path is None or not path.is_file():
        return False, None
    try:
        if time.time() - path.stat().st_mtime > CACHE_TTL_SECONDS:
            return False, None
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, None
    if not isinstance(stored, dict) or stored.get("url") != url:
        return False, None
    return True, stored.get("payload")


def _cache_write(url: str, payload: Any) -> None:
    path = _cache_path(url)
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps({"url": url, "payload": payload}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp, path)
    except OSError:
        pass  # a cache that cannot be written is only a slower run


# -- request ------------------------------------------------------------------------


def _retry_after(exc: urllib.error.HTTPError) -> float:
    try:
        value = float(exc.headers.get("Retry-After", "1"))
    except (TypeError, ValueError):
        value = 1.0
    return min(max(value, 0.0), MAX_RETRY_AFTER)


def get_json(
    url: str,
    *,
    source: str,
    accept: str = "application/json",
    timeout: float = 10.0,
    min_interval: float = 0.25,
    use_cache: bool = True,
) -> Any:
    """GET ``url`` politely; parsed JSON, ``None`` on 404, else :class:`OnlineUnavailable`.

    ``source`` names the service in error messages. A cached answer is
    returned without a request; only answers (2xx JSON, 404) are cached.
    """
    if use_cache:
        hit, payload = _cache_read(url)
        if hit:
            return None if payload == _MISS else payload
    host = urllib.parse.urlparse(url).netloc
    headers = {"Accept": accept, "User-Agent": user_agent()}
    for attempt in (1, 2):
        _wait_turn(host, min_interval)
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                if use_cache:
                    _cache_write(url, _MISS)
                return None
            if exc.code in (429, 503) and attempt == 1:
                time.sleep(_retry_after(exc))
                continue
            kind = "rate-limited" if exc.code == 429 else "error"
            raise OnlineUnavailable(f"{source}: HTTP {exc.code} ({kind})") from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise OnlineUnavailable(f"{source} unreachable: {exc}") from exc
    try:
        # Registry answers may carry raw control characters in free text.
        payload = json.loads(body, strict=False)
    except ValueError as exc:
        raise OnlineUnavailable(f"{source}: unreadable answer ({exc})") from exc
    if use_cache:
        _cache_write(url, payload)
    return payload


__all__ = [
    "CACHE_ENV",
    "CACHE_TTL_SECONDS",
    "OnlineUnavailable",
    "cache_dir",
    "get_json",
    "user_agent",
]

# EOF
