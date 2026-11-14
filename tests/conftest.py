import pytest

from animecheck import applog


@pytest.fixture(autouse=True)
def _private_log_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """Tests that run CLI commands must never write to the real log in the user's app data folder."""
    monkeypatch.setenv(applog.ENV_DIR, str(tmp_path_factory.mktemp("applog")))
    monkeypatch.setenv("ANIMECHECK_SETTINGS_DIR", str(tmp_path_factory.mktemp("settings")))  # a test never writes the real settings or recent cuts
    applog.close()
    yield
    applog.close()


@pytest.fixture(autouse=True)
def _plain_wide_terminal(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """``--help`` is rendered with colour and wrapped at the terminal's width on a CI runner: tests read it as plain text, wide."""
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    try:  # typer decides at import time (GitHub Actions, FORCE_COLOR) to force colour and a fixed width
        import typer.rich_utils as ru

        monkeypatch.setattr(ru, "FORCE_TERMINAL", False, raising=False)
        monkeypatch.setattr(ru, "MAX_WIDTH", 200, raising=False)
    except ImportError:
        pass
    yield
