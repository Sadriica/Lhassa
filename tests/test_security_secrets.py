# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lhassa's own secret store: env first, then a 0600 file in a 0700 directory."""

from __future__ import annotations

import os
import stat

import pytest

from lhassa.security import secrets


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("LHASSA_SECRETS_DIR", str(tmp_path / "secrets"))
    monkeypatch.delenv("LHASSA_SECRET_DEMO", raising=False)
    return tmp_path / "secrets"


def test_set_get_delete_round_trip(store):
    path = secrets.set_secret("demo", "s3cret-value")
    assert path == store / "demo"
    assert secrets.get_secret("demo") == "s3cret-value"
    assert secrets.source_of("demo") == "file"
    assert secrets.delete_secret("demo") is True
    assert secrets.get_secret("demo") is None
    assert secrets.source_of("demo") == "none"
    assert secrets.delete_secret("demo") is False


def test_the_file_is_private(store):
    secrets.set_secret("demo", "v")
    assert stat.S_IMODE(os.stat(store / "demo").st_mode) == 0o600
    assert stat.S_IMODE(os.stat(store).st_mode) == 0o700
    assert [p.name for p in store.iterdir()] == ["demo"]  # no temp file left behind


def test_the_environment_wins_and_is_never_deleted(store, monkeypatch):
    secrets.set_secret("demo", "from-file")
    monkeypatch.setenv("LHASSA_SECRET_DEMO", "from-env")
    assert secrets.get_secret("demo") == "from-env"
    assert secrets.source_of("demo") == "env"
    secrets.delete_secret("demo")
    assert secrets.get_secret("demo") == "from-env"  # the env var is not Lhassa's to remove


@pytest.mark.parametrize("name", ["", "Demo", "../x", "a/b", "a b", "x" * 65, "démo"])
def test_a_name_can_never_be_a_path(name):
    with pytest.raises(secrets.SecretError):
        secrets.set_secret(name, "v")
    assert secrets.get_secret(name) is None
    assert secrets.delete_secret(name) is False


@pytest.mark.parametrize("value", ["", "   ", "two\nlines", "cr\rvalue"])
def test_a_secret_is_one_non_empty_line(value):
    with pytest.raises(secrets.SecretError):
        secrets.set_secret("demo", value)


def test_overwrite_replaces_atomically(store):
    secrets.set_secret("demo", "one")
    secrets.set_secret("demo", "two")
    assert secrets.get_secret("demo") == "two"


def test_an_unwritable_store_is_a_clean_error(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("LHASSA_SECRETS_DIR", str(blocker / "inside"))
    with pytest.raises(secrets.SecretError):
        secrets.set_secret("demo", "v")


def test_placeholders_resolve_or_return_none(store):
    secrets.set_secret("demo", "tok")
    assert secrets.resolve_placeholders("Bearer ${secret:demo}") == "Bearer tok"
    assert secrets.resolve_placeholders("no placeholder") == "no placeholder"
    assert secrets.resolve_placeholders("Bearer ${secret:absent}") is None
    assert secrets.has_placeholder("x ${secret:demo}") and not secrets.has_placeholder("x")
