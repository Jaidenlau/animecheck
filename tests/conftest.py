import pytest

from animecheck import applog


@pytest.fixture(autouse=True)
def _private_log_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """Tests that run CLI commands must never write to the real log in the user's app data folder."""
    monkeypatch.setenv(applog.ENV_DIR, str(tmp_path_factory.mktemp("applog")))
    applog.close()
    yield
    applog.close()
