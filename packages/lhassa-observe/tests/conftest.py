"""Pack tests share core's hermetic fixtures (env pins, throwaway brain DB).

``tests/conftest.py`` only reaches files under ``tests/``; importing it here
applies its module-level isolation and re-exports its fixtures, including the
autouse ones that keep every test off ``~/.lhassa/brain.db``.
"""

import shutil
import tempfile
from pathlib import Path

import pytest

from tests.conftest import (  # noqa: F401
    _isolate_audit_log,
    _isolate_brain_db,
    _reset_seen_telegram_updates,
    clean_env,
    tmp_db,
)


@pytest.fixture(autouse=True)
def _no_real_observer_config(tmp_path, monkeypatch):
    """Never let the owner's real observer setup leak into a test.

    ``Config`` reads its environment when the class is created, so
    ``monkeypatch.setenv`` is too late: pin the live class attributes instead. Without
    this, an installed ``~/.lhassa/observe.json`` made the CLI tests start the real
    observers (and write the real records directory).
    """
    import lhassa.config

    live = lhassa.config.Config
    monkeypatch.setattr(live, "observe_config", str(tmp_path / "no-observe.json"), raising=False)
    monkeypatch.setattr(live, "observe_runtime_dir", str(tmp_path / "observe-run"), raising=False)
    monkeypatch.setattr(live, "records_dir", str(tmp_path / "records"), raising=False)


@pytest.fixture(autouse=True)
def _no_real_sway(tmp_path, monkeypatch):
    """The sway observer discovers sockets under XDG_RUNTIME_DIR: never the real one."""
    monkeypatch.delenv("SWAYSOCK", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "xdg-runtime"))


@pytest.fixture
def short_tmp():
    """A directory with a short path, for tests that bind a unix socket.

    pytest's ``tmp_path`` is long on macOS (``/private/var/folders/...``) and a
    ``sockaddr_un`` holds only 104 bytes there, so binding under it fails with
    "AF_UNIX path too long".
    """
    path = Path(tempfile.mkdtemp(prefix="lh", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)
