#!/usr/bin/env python3
"""Web links to a commit and its history, from a repository's remote URL.

A SciTeX Hub project's remote is a Gitea repository; GitHub and GitLab
remotes are understood too. Each forge spells the history page differently:

* Gitea / Forgejo (the default): ``/commit/<sha>`` and ``/commits/commit/<sha>``
* GitHub: ``/commit/<sha>`` and ``/commits/<sha>``
* GitLab: ``/-/commit/<sha>`` and ``/-/commits/<sha>``

A remote that is a local path, or a URL clew cannot read as a web host,
gives no links (None), never a guessed one. A host name without a dot
(``http://gitea:3000/...``) is an address inside one network: it gives no link
either, unless the setting ``git.public_url`` in ``.scitex/clew/config.yaml``
names the address under which that Git service is open to readers.

Links also require a project-level ``git.public: true`` declaration and a local
origin tracking branch that contains the commit.
"""

from __future__ import annotations

import re
from pathlib import Path

__all__ = ["web_links", "web_url"]

_SCP_LIKE = re.compile(r"^(?:[^@/]+@)?(?P<host>[^:/]+):(?P<path>[^/].*)$")


def _is_local_name(host: str) -> bool:
    """A host name (or ``name:port``) with no dot: no site a reader can open."""
    return "." not in host.split(":", 1)[0]


def _public_address(start: str | Path | None) -> str | None:
    """``git.public_url`` of the layered clew config, without a final slash."""
    from .._core import load_config

    address = (load_config(start=start).get("git") or {}).get("public_url")
    if not address:
        return None
    if not re.match(r"https?://[^/\s]+", str(address)):
        raise ValueError(
            f"git.public_url must be a web address (https://...): {address!r}"
        )
    return str(address).rstrip("/")


def web_url(remote_url: str | None, *, start: str | Path | None = None) -> str | None:
    """The https URL of the repository's web page, or None.

    ``git@host:owner/repo.git``, ``ssh://git@host:2222/owner/repo.git`` and
    ``https://user@host/owner/repo.git`` all give ``https://host/owner/repo``.
    A host without a dot gives ``<git.public_url>/owner/repo``, or None when
    that is not set (``start``: where to look for the project's config).
    """
    from ._probe import _sanitize_url

    url = _sanitize_url(remote_url)  # never a credential in a shown link
    if not url:
        return None
    if "://" in url:
        scheme, rest = url.split("://", 1)
        if scheme not in ("http", "https", "ssh", "git"):
            return None
        host, _, path = rest.partition("/")
        host = host.rsplit("@", 1)[-1]
        if scheme != "http" and scheme != "https":
            host = host.split(":", 1)[0]  # an ssh port is not the web port
        web_scheme = "http" if scheme == "http" else "https"
    else:
        match = _SCP_LIKE.match(url)
        if not match:
            return None
        host, path, web_scheme = match["host"], match["path"], "https"
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")]
    if not host or not path:
        return None
    if _is_local_name(host):
        if "://" not in url:
            return None  # an ~/.ssh/config alias (``gh-work:org/repo``): any host
        public = _public_address(start)
        return f"{public}/{path}" if public else None
    return f"{web_scheme}://{host}/{path}"


def web_links(
    remote_url: str | None,
    commit: str | None,
    *,
    start: str | Path | None = None,
    repository_url: str | None = None,
) -> dict:
    """Repository, commit and history links for a locally known public commit."""
    from .._core._config import _load_scope
    from ._probe import origin_tracks_commit, repo_root, run_git

    no_links = {"repository_url": None, "commit_url": None, "history_url": None}
    if not remote_url or not commit:
        return no_links
    root = repo_root(start)
    if root is None:
        return no_links
    settings = _load_scope(root / ".scitex" / "clew").get("git")
    if not isinstance(settings, dict) or settings.get("public") is not True:
        return no_links
    base = web_url(remote_url, start=root)
    if base is None or base != web_url(
        run_git(root, "remote", "get-url", "origin"), start=root
    ):
        return no_links
    if repository_url and web_url(repository_url, start=root) != base:
        return no_links
    if not origin_tracks_commit(root, commit):
        return no_links
    host = base.split("://", 1)[1].split("/", 1)[0].lower()
    if host == "github.com" or host.endswith(".github.com"):
        commit_url, history_url = f"{base}/commit/{commit}", f"{base}/commits/{commit}"
    elif "gitlab" in host:
        commit_url = f"{base}/-/commit/{commit}"
        history_url = f"{base}/-/commits/{commit}"
    else:
        commit_url = f"{base}/commit/{commit}"
        history_url = f"{base}/commits/commit/{commit}"
    return {
        "repository_url": base,
        "commit_url": commit_url,
        "history_url": history_url,
    }


# EOF
