"""Pack tests share core's hermetic fixtures (env pins, throwaway brain DB).

``tests/conftest.py`` only reaches files under ``tests/``; importing it here
applies its module-level isolation and re-exports its fixtures, including the
autouse ones that keep every test off ``~/.lhassa/brain.db``.
"""

import pytest

from tests.conftest import (  # noqa: F401
    _isolate_brain_db,
    _reset_seen_telegram_updates,
    clean_env,
    tmp_db,
)


@pytest.fixture(autouse=True)
def _no_real_sway(tmp_path, monkeypatch):
    """The sway observer discovers sockets under XDG_RUNTIME_DIR: never the real one."""
    monkeypatch.delenv("SWAYSOCK", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "xdg-runtime"))
