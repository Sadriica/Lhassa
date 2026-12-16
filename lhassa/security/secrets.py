# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lhassa's own secret store: the one place a token for another service lives.

A secret (a Council access token, say) is never written into a config file such
as ``mcp.json`` or ``settings.env``, and never into the repo. It lives in one of
two places, looked up in this order:

1. The environment variable ``LHASSA_SECRET_<NAME>`` (upper case). This is the
   route for a ``.env`` file or a systemd credential: read only, never written
   by Lhassa.
2. A file ``<secrets dir>/<name>``, mode ``0600`` in a ``0700`` directory. The
   default directory is ``~/.lhassa/secrets`` (override: ``LHASSA_SECRETS_DIR``).
   It sits under ``~/.lhassa``, which the never-keep policy withholds from every
   history log, the same place the signing key and the Microsoft token cache
   already live.

Names are lower-case ``[a-z0-9_]``, 1 to 64 characters, so a name can never be a
path. Writes are atomic (temp file plus rename). Nothing here logs a value, and
nothing raises on a read: a missing or unreadable secret is ``None``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

ENV_PREFIX = "LHASSA_SECRET_"
_NAME = re.compile(r"^[a-z0-9_]{1,64}$")


class SecretError(ValueError):
    """A bad secret name or an unwritable store."""


def secrets_dir() -> Path:
    """The directory holding file-backed secrets (not created by this call)."""
    override = os.environ.get("LHASSA_SECRETS_DIR", "").strip()
    return Path(override).expanduser() if override else Path.home() / ".lhassa" / "secrets"


def _check(name: str) -> str:
    if not isinstance(name, str) or not _NAME.match(name):
        raise SecretError("a secret name is 1 to 64 characters of a-z, 0-9 and _")
    return name


def env_var(name: str) -> str:
    """The environment variable that overrides secret ``name``."""
    return ENV_PREFIX + _check(name).upper()


def get_secret(name: str) -> Optional[str]:
    """The value of secret ``name``, or ``None`` when unset or unreadable."""
    try:
        _check(name)
    except SecretError:
        return None
    value = os.environ.get(env_var(name), "").strip()
    if value:
        return value
    try:
        text = (secrets_dir() / name).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return text or None


def source_of(name: str) -> str:
    """Where secret ``name`` comes from: ``env``, ``file`` or ``none``."""
    try:
        _check(name)
    except SecretError:
        return "none"
    if os.environ.get(env_var(name), "").strip():
        return "env"
    return "file" if get_secret(name) else "none"


def has_secret(name: str) -> bool:
    return get_secret(name) is not None


def set_secret(name: str, value: str) -> Path:
    """Store ``value`` under ``name`` (0600, atomic). Returns the file path."""
    _check(name)
    value = (value or "").strip()
    if not value or "\n" in value or "\r" in value:
        raise SecretError("a secret must be one non-empty line")
    directory = secrets_dir()
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(directory, 0o700)
        target = directory / name
        tmp = directory / f".{name}.{os.getpid()}.tmp"
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(value + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, target)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return target
    except OSError as exc:
        raise SecretError(f"cannot write the secret store: {exc.strerror or exc}") from exc


def delete_secret(name: str) -> bool:
    """Remove the file-backed secret ``name``. ``True`` when a file was removed.

    An environment override is not Lhassa's to delete; it stays and is reported
    by :func:`source_of`.
    """
    try:
        _check(name)
        (secrets_dir() / name).unlink()
        return True
    except (SecretError, OSError):
        return False


def resolve_placeholders(text: str) -> Optional[str]:
    """Replace every ``${secret:<name>}`` in ``text`` with its value.

    Returns ``None`` when any referenced secret is missing, so a caller never
    sends a request with a half-filled credential.
    """
    missing = False

    def sub(match: "re.Match[str]") -> str:
        nonlocal missing
        value = get_secret(match.group(1))
        if value is None:
            missing = True
            return ""
        return value

    out = _PLACEHOLDER.sub(sub, text)
    return None if missing else out


_PLACEHOLDER = re.compile(r"\$\{secret:([a-z0-9_]{1,64})\}")


def has_placeholder(text: str) -> bool:
    return bool(_PLACEHOLDER.search(text or ""))
