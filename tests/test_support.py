"""Support bundle (サポート用データを書き出す): logs and settings only, no images and no studio files, home folder removed, never sent."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck import applog, cli, licence, support, updates


@pytest.fixture(autouse=True)
def _own_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv(updates.ENV_DIR, str(tmp_path / "settings"))
    monkeypatch.setenv(applog.ENV_DIR, str(tmp_path / "logs"))
    monkeypatch.setenv(licence.ENV_FILE, str(tmp_path / "settings" / "licence.json"))
    (tmp_path / "logs").mkdir()
    yield


def names(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        return z.namelist()


def test_the_bundle_holds_only_the_listed_files_and_a_readme_in_two_languages(tmp_path: Path) -> None:
    b = support.build(tmp_path / "support.zip")
    assert b.path == tmp_path / "support.zip" and set(names(b.path)) == {"README.txt", "system.json", "settings.json", "updates.json"}
    with zipfile.ZipFile(b.path) as z:
        readme = z.read("README.txt").decode("utf-8")
        assert "サポート用データ" in readme and "never sends" in readme and "no studio file" in readme
        system = json.loads(z.read("system.json"))
        assert system["app_version"] and "numpy" in system["libraries"] and system["python"]
        assert json.loads(z.read("settings.json"))["licence"]["state"] == "missing"


def test_the_extension_is_added_and_an_existing_file_is_replaced(tmp_path: Path) -> None:
    assert support.build(tmp_path / "x").path.name == "x.zip"
    support.build(tmp_path / "x.zip")
    assert zipfile.is_zipfile(tmp_path / "x.zip") and not list(tmp_path.glob("*.part"))


def test_logs_are_included_with_the_home_folder_and_user_name_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = Path.home()
    monkeypatch.setattr("getpass.getuser", lambda: "taro_yamada")
    (tmp_path / "logs" / applog.FILE_NAME).write_text(
        f"2026-11-15 INFO check cut=cut_001 flags=3\nTraceback (most recent call last):\n  File \"{home}/Desktop/x/animecheck/a.py\", line 3\nError for taro_yamada in C:/Users/taro_yamada/AppData\n", encoding="utf-8")
    (tmp_path / "logs" / (applog.FILE_NAME + ".1")).write_text("older line cut=cut_000\n", encoding="utf-8")
    (tmp_path / "logs" / "notes.txt").write_text("not a log", encoding="utf-8")
    (tmp_path / "logs" / "animecheck.log.bak").write_text("not a rotated log", encoding="utf-8")
    b = support.build(tmp_path / "s.zip")
    assert set(names(b.path)) == {"README.txt", "system.json", "settings.json", "updates.json", "logs/animecheck.log", "logs/animecheck.log.1"}
    with zipfile.ZipFile(b.path) as z:
        text = z.read("logs/animecheck.log").decode("utf-8")
    assert str(home) not in text and "taro_yamada" not in text and "~/Desktop/x/animecheck/a.py" in text and "<user>" in text
    assert "cut=cut_001 flags=3" in text and b.redactions >= 3


def test_nothing_of_a_studio_goes_in_and_every_entry_is_on_the_allowed_list(tmp_path: Path) -> None:
    cut = tmp_path / "studio_cut"
    for kind in ("line", "paint"):
        (cut / kind).mkdir(parents=True)
        (cut / kind / "A_0001.png").write_bytes(b"\x89PNG secret-pixels-" + kind.encode())
    (cut / "palette.json").write_text('{"secret": "SECRET-COLOUR-MODEL-xyz"}', encoding="utf-8")
    (tmp_path / "logs" / applog.FILE_NAME).write_text("INFO checked cut=studio_cut\n", encoding="utf-8")
    b = support.build(tmp_path / "s.zip")
    with zipfile.ZipFile(b.path) as z:
        for n in z.namelist():
            assert n in support.ALLOWED or n.startswith(support.LOG_PREFIX)
            assert not n.lower().endswith((".png", ".tga", ".tif", ".tiff", ".psd", ".mp4", ".mov", ".csv"))
            data = z.read(n)
            assert b"secret-pixels" not in data and b"SECRET-COLOUR-MODEL-xyz" not in data and b"\x89PNG" not in data


def test_the_licence_state_and_the_update_in_force_are_in_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date

    from animecheck import ed25519

    seed = bytes(range(32))
    monkeypatch.setattr(licence, "PUBLIC_KEY_HEX", ed25519.public_key(seed).hex())
    lic = licence.issue(seed, licence.Licence(id="L1", studio="Studio X", issued=date(2026, 1, 1), expires=date(2099, 1, 1)))
    (tmp_path / "settings").mkdir()
    (tmp_path / "settings" / "licence.json").write_text(json.dumps(lic), encoding="utf-8")
    info = updates.UpdateInfo(id="u1", serial=1, issued=date(2026, 11, 15), notes={"en": "n"})
    pkg = updates.issue(seed, info, {"config_overrides.json": b'{"VARIANT_MIN_SHARE": 0.7}'}, tmp_path / "u.passato-update")
    updates.install(pkg)
    try:
        with zipfile.ZipFile(support.build(tmp_path / "s.zip").path) as z:
            st = json.loads(z.read("settings.json"))
            ups = json.loads(z.read("updates.json"))
    finally:
        updates.reset()
    assert st["licence"]["state"] == "ok" and st["licence"]["studio"] == "Studio X" and "signature" not in json.dumps(st)
    assert st["active_update"] == 1 and st["update_settings_in_force"]["thresholds"] == 1 and ups[0]["id"] == "u1"


def test_building_the_bundle_changes_no_setting(tmp_path: Path) -> None:
    from animecheck import config

    before = config.VARIANT_MIN_SHARE
    support.build(tmp_path / "s.zip")
    assert config.VARIANT_MIN_SHARE == before


def test_a_missing_log_folder_is_fine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(applog.ENV_DIR, str(tmp_path / "nowhere"))
    assert set(names(support.build(tmp_path / "s.zip").path)) == {"README.txt", "system.json", "settings.json", "updates.json"}


def test_cli_support_bundle(tmp_path: Path) -> None:
    r = CliRunner().invoke(cli.app, ["support-bundle", "--out", str(tmp_path / "out.zip")])
    assert r.exit_code == 0 and (tmp_path / "out.zip").is_file() and "out.zip" in r.output and "サポート用データ" in r.output


def test_the_modules_make_no_network_calls() -> None:
    root = Path(__file__).resolve().parent.parent / "animecheck"
    for name in ("support.py", "updates.py"):
        text = (root / name).read_text(encoding="utf-8")
        for banned in ("requests", "urllib", "http.client", "socket", "httpx", "smtplib", "ftplib"):
            assert banned not in text, (name, banned)
