import pytest

from animecheck import applog


@pytest.fixture(autouse=True)
def _private_log_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """Tests that run CLI commands must never write to the real log in the user's app data folder."""
    monkeypatch.setenv(applog.ENV_DIR, str(tmp_path_factory.mktemp("applog")))
    applog.close()
    yield
    applog.close()


@pytest.fixture(autouse=True)
def _plain_wide_terminal(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """``--help`` is rendered with colour and wrapped at the terminal's width on a CI runner: tests read it as plain text, wide."""
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    yield
