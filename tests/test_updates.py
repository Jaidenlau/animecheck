"""Offline signed updates (SPEC 17): a package is verified before anything is written; data only; rollback; never fatal at start."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck import cli, config, ed25519, licence, updates

SEED = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
PUB = ed25519.public_key(SEED).hex()
OVER = json.dumps({"VARIANT_MIN_SHARE": 0.7}).encode()
LABELS = json.dumps({"CODE_LABELS": {"ja": {"WRONG_COLOR": "色が違います（更新後）"}}}).encode()


@pytest.fixture(autouse=True)
def _own_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv(updates.ENV_DIR, str(tmp_path / "settings"))
    monkeypatch.setattr(licence, "PUBLIC_KEY_HEX", PUB)
    updates.reset()
    yield
    updates.reset()


def package(tmp_path: Path, serial: int = 1, files: dict[str, bytes] | None = None, min_app: str = "0.0.0", name: str | None = None) -> Path:
    info = updates.UpdateInfo(id=f"u{serial}", serial=serial, min_app_version=min_app, issued=date(2026, 11, 15),
                              notes={"ja": "しきい値を調整", "en": "tuned a threshold", "zh": "调整阈值"})
    return updates.issue(SEED, info, {"config_overrides.json": OVER, "labels.json": LABELS} if files is None else files, tmp_path / (name or f"u{serial}.passato-update"))


def rewrite(path: Path, edit) -> Path:  # type: ignore[no-untyped-def]
    """The package with its zip entries changed by ``edit(dict name -> bytes)``, the signature left as it was."""
    with zipfile.ZipFile(path) as z:
        entries = {n: z.read(n) for n in z.namelist()}
    edit(entries)
    out = path.with_name("t_" + path.name)
    with zipfile.ZipFile(out, "w") as z:
        for n, d in entries.items():
            z.writestr(n, d)
    return out


# ---- installing

def test_a_valid_package_installs_and_applies(tmp_path: Path) -> None:
    before_t, before_l = config.VARIANT_MIN_SHARE, config.CODE_LABELS["ja"]["WRONG_COLOR"]
    got = updates.install(package(tmp_path))
    assert (got.serial, got.id) == (1, "u1") and updates.active_serial() == 1
    assert (updates.updates_dir() / "1" / "update.json").is_file() and (updates.updates_dir() / "1" / "config_overrides.json").is_file()
    applied = updates.apply_active()
    assert applied is not None and (applied.thresholds, applied.labels) == (1, 1)
    assert config.VARIANT_MIN_SHARE == 0.7 and config.CODE_LABELS["ja"]["WRONG_COLOR"] == "色が違います（更新後）"
    updates.reset()
    assert (config.VARIANT_MIN_SHARE, config.CODE_LABELS["ja"]["WRONG_COLOR"]) == (before_t, before_l)


def test_the_package_can_be_given_as_bytes(tmp_path: Path) -> None:
    assert updates.install(package(tmp_path).read_bytes()).serial == 1


def test_a_wrong_signature_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    pkg = package(tmp_path)
    forged = rewrite(pkg, lambda e: e.__setitem__("update.json", e["update.json"].replace(b'"serial": 1', b'"serial": 9')))
    with pytest.raises(updates.UpdateError) as e:
        updates.install(forged)
    ja, en = str(e.value).split("\n")
    assert "署名" in ja and "signature" in en
    assert not updates.updates_dir().exists() or updates.installed() == []
    with pytest.raises(updates.UpdateError, match="signature"):
        updates.install(pkg, public_hex=ed25519.public_key(bytes(range(32))).hex())  # signed by someone else


def test_a_changed_file_extra_file_or_missing_file_is_refused(tmp_path: Path) -> None:
    pkg = package(tmp_path)
    with pytest.raises(updates.UpdateError, match="does not match the signature"):
        updates.install(rewrite(pkg, lambda e: e.__setitem__("config_overrides.json", b'{"VARIANT_MIN_SHARE": 0.1}')))
    with pytest.raises(updates.UpdateError, match="does not cover"):
        updates.install(rewrite(pkg, lambda e: e.__setitem__("evil.py", b"print(1)")))
    with pytest.raises(updates.UpdateError, match="lacks a file"):
        updates.install(rewrite(pkg, lambda e: e.pop("labels.json")))
    assert updates.installed() == []


def test_unsafe_zip_names_and_sizes_are_refused(tmp_path: Path) -> None:
    pkg = package(tmp_path)
    for bad in ("../x.json", "/abs.json", "sub/x.json", "a\\b.json"):
        with pytest.raises(updates.UpdateError, match="not allowed"):
            updates.install(rewrite(pkg, lambda e, bad=bad: e.__setitem__(bad, b"x")))
    with pytest.raises(updates.UpdateError, match="too large"):
        updates.install(rewrite(pkg, lambda e: e.__setitem__("labels.json", b" " * (updates.MAX_FILE_BYTES + 1))))
    with pytest.raises(updates.UpdateError, match="cannot be opened"):
        updates.install(b"not a zip")
    with pytest.raises(updates.UpdateError, match="no update.json"):
        updates.install(rewrite(pkg, lambda e: e.pop("update.json")))


def test_only_data_files_can_be_carried_even_when_signed(tmp_path: Path) -> None:
    with pytest.raises(updates.UpdateError, match="cannot be installed by an update"):
        updates.install(package(tmp_path, files={"payload.py": b"import os"}))
    assert updates.installed() == []


def test_a_licence_cannot_pass_as_an_update(tmp_path: Path) -> None:
    """A licence is signed without the update's domain prefix, so its signature never verifies as an update's."""
    body = {"format": 1, "id": "x", "serial": 1, "min_app_version": "0.0.0", "issued": "2026-11-15", "notes": {}, "files": []}
    sig = base64.b64encode(ed25519.sign(SEED, licence.canonical(body))).decode()  # the licence's way of signing
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("update.json", json.dumps({"update": body, "signature": sig}))
    with pytest.raises(updates.UpdateError, match="signature"):
        updates.install(z.getvalue())


def test_serial_must_increase_and_the_app_must_be_new_enough(tmp_path: Path) -> None:
    updates.install(package(tmp_path, 2))
    with pytest.raises(updates.UpdateError, match="not newer"):
        updates.install(package(tmp_path, 1))
    with pytest.raises(updates.UpdateError, match="not newer"):
        updates.install(package(tmp_path, 2, name="again.passato-update"))
    with pytest.raises(updates.UpdateError, match="needs app version 9.0.0"):
        updates.install(package(tmp_path, 3, min_app="9.0.0"))
    assert updates.install(package(tmp_path, 3, min_app="0.1.0")).serial == 3


@pytest.mark.parametrize("name,value,why", [
    ("REPORT_MIN_CONFIDENCE", 0.1, "cannot be changed by an update"),
    ("VERSION", 1, "cannot be changed by an update"),
    ("DEFAULT_TOLERANCE_DELTA_E", 5.0, "cannot be changed by an update"),
    ("NO_SUCH_THING", 1, "not a setting"),
    ("CODE_LABELS", 1, "not a setting|not a numeric"),
    ("COMPARE_PIXEL_TOLERANCE", "6", "wrong kind of value"),
    ("COMPARE_PIXEL_TOLERANCE", 2.5, "wrong kind of value"),
    ("COMPARE_PIXEL_TOLERANCE", True, "wrong kind of value"),
])
def test_bad_settings_are_refused_before_anything_is_written(tmp_path: Path, name: str, value, why: str) -> None:
    with pytest.raises(updates.UpdateError, match=why):
        updates.install(package(tmp_path, files={"config_overrides.json": json.dumps({name: value}).encode()}))
    assert updates.installed() == []


@pytest.mark.parametrize("labels,why", [
    ({"SEVERITY_LABELS": {"ja": {"high": "x"}}}, "cannot be changed"),
    ({"CODE_LABELS": {"xx": {"WRONG_COLOR": "x"}}}, "not a language"),
    ({"CODE_LABELS": {"ja": {"NEW_CODE": "x"}}}, "cannot change this entry"),
    ({"CODE_LABELS": {"ja": {"WRONG_COLOR": ""}}}, "cannot change this entry"),
    ({"CODE_LABELS": {"ja": {"WRONG_COLOR": 5}}}, "cannot change this entry"),
])
def test_bad_labels_are_refused(tmp_path: Path, labels: dict, why: str) -> None:
    with pytest.raises(updates.UpdateError, match=why):
        updates.install(package(tmp_path, files={"labels.json": json.dumps(labels).encode()}))


def test_an_integer_setting_takes_a_whole_number_and_a_float_setting_takes_either(tmp_path: Path) -> None:
    updates.install(package(tmp_path, files={"config_overrides.json": json.dumps({"COMPARE_PIXEL_TOLERANCE": 9.0, "VARIANT_MIN_SHARE": 1}).encode()}))
    updates.apply_active()
    assert config.COMPARE_PIXEL_TOLERANCE == 9 and isinstance(config.COMPARE_PIXEL_TOLERANCE, int)
    assert config.VARIANT_MIN_SHARE == 1.0 and isinstance(config.VARIANT_MIN_SHARE, float)


# ---- applying and rolling back

def test_no_update_means_nothing_changes() -> None:
    assert updates.apply_active() is None and updates.active_status() is None


def test_a_tampered_installed_update_is_ignored_not_fatal(tmp_path: Path) -> None:
    updates.install(package(tmp_path))
    (updates.updates_dir() / "1" / "config_overrides.json").write_text('{"VARIANT_MIN_SHARE": 0.01}', encoding="utf-8")
    before = config.VARIANT_MIN_SHARE
    assert updates.apply_active() is None and config.VARIANT_MIN_SHARE == before
    (updates.updates_dir() / "1" / "update.json").write_text("garbage", encoding="utf-8")
    assert updates.apply_active() is None


def test_rollback_goes_back_one_update_at_a_time_and_keeps_the_files(tmp_path: Path) -> None:
    updates.install(package(tmp_path, 1, files={"config_overrides.json": json.dumps({"VARIANT_MIN_SHARE": 0.7}).encode()}))
    updates.install(package(tmp_path, 2, files={"config_overrides.json": json.dumps({"VARIANT_MIN_SHARE": 0.8}).encode()}))
    updates.apply_active()
    assert config.VARIANT_MIN_SHARE == 0.8
    assert updates.rollback().serial == 1 and config.VARIANT_MIN_SHARE == 0.7 and updates.active_serial() == 1
    assert updates.rollback() is None and config.VARIANT_MIN_SHARE == 0.6 and updates.active_serial() is None
    assert [i.serial for i in updates.installed()] == [1, 2]
    import shutil

    for d in updates.updates_dir().glob("[0-9]*"):
        shutil.rmtree(d)
    with pytest.raises(updates.UpdateError, match="no update is installed"):
        updates.rollback()


def test_messages_in_three_languages(tmp_path: Path) -> None:
    item = updates.install(package(tmp_path))
    assert "しきい値" in updates.message(item, "ja") and "tuned" in updates.message(item, "en") and "调整" in updates.message(item, "zh")
    assert all(updates.message(None, lg) for lg in updates.LANGS)


# ---- the allowed targets really are read through config at run time

def test_no_protected_or_import_time_name_is_read_by_name() -> None:
    """An override only works for a setting that code reads as ``config.NAME``; the one name imported directly is protected."""
    import re

    root = Path(__file__).resolve().parent.parent / "animecheck"
    direct = {n.strip() for p in root.rglob("*.py") for m in re.finditer(r"from animecheck\.config import ([^\n(]+)", p.read_text(encoding="utf-8")) for n in m.group(1).split(",")}
    assert direct <= updates.PROTECTED, direct


# ---- the command line and the issuing tool

def test_cli_install_status_rollback(tmp_path: Path) -> None:
    pkg = package(tmp_path)
    r = CliRunner().invoke(cli.app, ["update-install", str(pkg)])
    assert r.exit_code == 0 and "u1" in r.output
    r = CliRunner().invoke(cli.app, ["update-status"])
    assert r.exit_code == 0 and "しきい値" in r.output
    r = CliRunner().invoke(cli.app, ["update-install", str(pkg)])
    assert r.exit_code == 1 and "not newer" in r.output
    r = CliRunner().invoke(cli.app, ["update-rollback"])
    assert r.exit_code == 0
    r = CliRunner().invoke(cli.app, ["update-install", str(tmp_path / "missing.passato-update")])
    assert r.exit_code == 1


def test_the_issuing_tool_signs_what_the_app_accepts_and_refuses_what_it_would_refuse(tmp_path: Path) -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parent.parent
    keys = tmp_path / "keys"
    keys.mkdir()
    (keys / "licence_private.key").write_text(SEED.hex() + "\n", encoding="utf-8")
    ov = tmp_path / "o.json"
    ov.write_text(OVER.decode(), encoding="utf-8")
    out = tmp_path / "made.passato-update"
    tool = [sys.executable, str(root / "scripts" / "make_update.py"), "--keys", str(keys)]
    r = subprocess.run([*tool, "issue", "--serial", "4", "--id", "t", "--overrides", str(ov), "--out", str(out)], capture_output=True, text=True, cwd=root)
    assert r.returncode == 0, r.stderr
    r = subprocess.run([*tool, "verify", str(out), "--public", PUB], capture_output=True, text=True, cwd=root)
    assert r.returncode == 0 and "valid" in r.stdout
    assert updates.install(out).serial == 4
    bad = tmp_path / "b.json"
    bad.write_text('{"REPORT_MIN_CONFIDENCE": 0.1}', encoding="utf-8")
    r = subprocess.run([*tool, "issue", "--serial", "5", "--id", "t", "--overrides", str(bad), "--out", str(tmp_path / "no.passato-update")], capture_output=True, text=True, cwd=root)
    assert r.returncode != 0 and not (tmp_path / "no.passato-update").exists()
