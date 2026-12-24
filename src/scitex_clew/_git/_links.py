#!/usr/bin/env python3
"""Web links to a commit and its history, from a repository's remote URL.

A SciTeX Hub project's remote is a Gitea repository; GitHub and GitLab
remotes are understood too. Each forge spells the history page differently:

* Gitea / Forgejo (the default): ``/commit/<sha>`` and ``/commits/commit/<sha>``
* GitHub: ``/commit/<sha>`` and ``/commits/<sha>``
* GitLab: ``/-/commit/<sha>`` and ``/-/commits/<sha>``

A remote that is a local path, or a URL clew cannot read as a web host,
gives no links (None), never a guessed one.
"""

from __future__ import annotations

import re

__all__ = ["web_links", "web_url"]

_SCP_LIKE = re.compile(r"^(?:[^@/]+@)?(?P<host>[^:/]+):(?P<path>[^/].*)$")


def _is_ssh_alias(host: str) -> bool:
    """A host name with no dot (and not localhost): an ssh alias, not a site."""
    return "." not in host and host.lower() != "localhost"


def web_url(remote_url: str | None) -> str | None:
    """The https URL of the repository's web page, or None.

    ``git@host:owner/repo.git``, ``ssh://git@host:2222/owner/repo.git`` and
    ``https://user@host/owner/repo.git`` all give ``https://host/owner/repo``.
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
    if web_scheme == "https" and _is_ssh_alias(host):
        return None  # an ~/.ssh/config alias (``gh-work:org/repo``) is no web host
    return f"{web_scheme}://{host}/{path}"


def web_links(remote_url: str | None, commit: str | None) -> dict:
    """``{"repository_url", "commit_url", "history_url"}`` (each may be None)."""
    base = web_url(remote_url)
    if base is None or not commit:
        return {"repository_url": base, "commit_url": None, "history_url": None}
    host = base.split("://", 1)[1].split("/", 1)[0].lower()
    if host == "github.com" or host.endswith(".github.com"):
        commit_url, history_url = f"{base}/commit/{commit}", f"{base}/commits/{commit}"
    elif "gitlab" in host:
        commit_url = f"{base}/-/commit/{commit}"
        history_url = f"{base}/-/commits/{commit}"
    else:
        commit_url = f"{base}/commit/{commit}"
        history_url = f"{base}/commits/commit/{commit}"
    return {"repository_url": base, "commit_url": commit_url, "history_url": history_url}


# EOF
