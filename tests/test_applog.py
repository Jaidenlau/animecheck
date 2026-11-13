import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck import applog
from animecheck.checks.runner import run_all
from animecheck.cli import app
from animecheck.io.cut_folder import load_cut
from tests.fixtures.builder import clean_line, clean_paint, write_cut

runner = CliRunner()


@pytest.fixture()
def logdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(applog.ENV_DIR, str(tmp_path / "logs"))
    applog.close()
    yield tmp_path / "logs"
    applog.close()


def text(logdir: Path) -> str:
    return (logdir / applog.FILE_NAME).read_text(encoding="utf-8")


def test_default_folder_per_platform(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(applog.ENV_DIR, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert applog.log_dir() == tmp_path / "Library" / "Logs" / "Passato"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert applog.log_dir() == tmp_path / "Local" / "Passato" / "Logs"
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    assert applog.log_dir() == tmp_path / ".local" / "state" / "passato"


def test_log_path_command_prints_the_file(logdir: Path) -> None:
    res = runner.invoke(app, ["log-path"])
    assert res.exit_code == 0 and res.output.strip() == str(logdir / applog.FILE_NAME)


def test_rotation_is_5_files_of_2_mb(logdir: Path) -> None:
    applog.setup()
    h = next(h for h in applog.logger.handlers if isinstance(h, RotatingFileHandler))
    assert h.maxBytes == 2 * 1024 * 1024 and h.backupCount + 1 == 5


def test_a_check_run_logs_version_command_cut_timings_and_counts(logdir: Path, tmp_path: Path) -> None:
    root = write_cut(tmp_path / "mycut", line={"0001": clean_line()}, paint={"0001": clean_paint()})
    res = runner.invoke(app, ["check", str(root), "--out", str(tmp_path / "r.html")])
    assert res.exit_code == 0
    applog.close()
    log = text(logdir)
    assert "start version=" in log and "command=check" in log
    assert "check PaletteCheck cut=mycut seconds=" in log and "check RegistrationCheck" in log  # one timing line per check
    assert "checked cut=mycut" in log and "flags=0 shown=0" in log
    assert str(tmp_path) not in log  # folder names only, never paths


def test_errors_are_logged_with_a_traceback(logdir: Path, tmp_path: Path) -> None:
    runner.invoke(app, ["check", str(tmp_path / "nothing-here")])
    applog.close()
    log = text(logdir)
    assert "ERROR check failed" in log and "Traceback" in log


def test_a_crashing_check_is_logged_and_still_raises(logdir: Path, tmp_path: Path) -> None:
    from animecheck.checks.base import Check

    class Boom(Check):
        def run(self, cut):  # type: ignore[no-untyped-def]
            raise RuntimeError("boom")

    cut = load_cut(write_cut(tmp_path / "c", line={"0001": clean_line()}, paint={"0001": clean_paint()}))
    applog.setup()
    with pytest.raises(RuntimeError):
        run_all(cut, (Boom,))
    applog.close()
    assert "check Boom failed on cut c" in text(logdir) and "RuntimeError: boom" in text(logdir)


def test_log_holds_no_image_or_file_content_and_long_records_are_cut(logdir: Path, tmp_path: Path) -> None:
    root = write_cut(tmp_path / "c", line={"0001": clean_line()}, paint={"0001": clean_paint()})
    runner.invoke(app, ["check", str(root), "--out", str(tmp_path / "r.html")])
    applog.setup()
    applog.logger.error("x" * 10_000)
    applog.close()
    log = text(logdir)
    assert "PNG" not in log and "base64" not in log and "{" not in log  # no pixels, no JSON from a file
    assert max(len(line) for line in log.splitlines()) < 4100 + 50


def test_unwritable_folder_never_stops_the_tool(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv(applog.ENV_DIR, str(blocker / "sub"))
    applog.close()
    assert applog.setup() is None


def test_nothing_in_the_logging_path_touches_the_network() -> None:
    assert not any(type(h).__module__ == "logging.handlers" and type(h).__name__ in {"SocketHandler", "HTTPHandler", "SMTPHandler", "DatagramHandler"}
                   for h in logging.getLogger(applog.LOG_NAME).handlers)
    src = Path(applog.__file__).read_text(encoding="utf-8")
    for word in ("socket", "urllib", "requests", "http.client", "SMTPHandler", "HTTPHandler"):
        assert word not in src.replace('"SocketHandler"', ""), word
