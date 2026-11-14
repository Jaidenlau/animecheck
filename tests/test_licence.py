"""Licence files: Ed25519 in pure Python against the RFC 8032 vectors, signed licence files, the three-language messages, the offline gate, the issuing tool."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck import cli, ed25519, licence

ROOT = Path(__file__).resolve().parent.parent
# RFC 8032 section 7.1, tests 1 and 2
VECTORS = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60", "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb", "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
]
SEED = bytes.fromhex(VECTORS[0][0])
PUB = ed25519.public_key(SEED).hex()
TODAY = date(2026, 11, 14)


@pytest.mark.parametrize("sk,pk,msg,sig", VECTORS)
def test_the_rfc_8032_vectors(sk: str, pk: str, msg: str, sig: str) -> None:
    assert ed25519.public_key(bytes.fromhex(sk)).hex() == pk
    assert ed25519.sign(bytes.fromhex(sk), bytes.fromhex(msg)).hex() == sig
    assert ed25519.verify(bytes.fromhex(pk), bytes.fromhex(msg), bytes.fromhex(sig))


def test_verify_rejects_anything_that_is_not_the_signature_and_never_raises() -> None:
    sk, pk, msg, sig = (bytes.fromhex(x) for x in VECTORS[1])
    assert ed25519.verify(pk, msg + b"x", sig) is False
    assert ed25519.verify(pk, msg, sig[:-1] + bytes([sig[-1] ^ 1])) is False
    assert ed25519.verify(bytes.fromhex(VECTORS[0][1]), msg, sig) is False, "another key"
    assert ed25519.verify(pk, msg, sig[:63]) is False and ed25519.verify(pk[:31], msg, sig) is False
    assert ed25519.verify(pk, msg, sig[:32] + (ed25519.Q).to_bytes(32, "little")) is False, "s must be below the group order"
    assert ed25519.verify(b"\xff" * 32, msg, sig) is False and ed25519.verify(pk, msg, b"\xff" * 64) is False


def make(tmp_path: Path, **kw) -> Path:  # type: ignore[no-untyped-def]
    lic = licence.Licence(id="t1", studio=kw.pop("studio", "Studio X"), issued=kw.pop("issued", date(2026, 1, 1)), expires=kw.pop("expires", date(2027, 1, 1)), **kw)
    p = tmp_path / "licence.json"
    p.write_text(json.dumps(licence.issue(SEED, lic)), encoding="utf-8")
    return p


def test_a_valid_licence_is_ok_and_one_that_ends_within_30_days_says_so(tmp_path: Path) -> None:
    p = make(tmp_path)
    st = licence.check(p, TODAY, PUB)
    assert st.state == "ok" and st.usable and st.days_left == (date(2027, 1, 1) - TODAY).days and st.licence.studio == "Studio X"
    soon = licence.check(p, date(2026, 12, 20), PUB)
    assert soon.state == "expiring" and soon.usable
    assert licence.gate(p, date(2026, 12, 20), PUB)[0] is True and "12" in licence.gate(p, date(2026, 12, 20), PUB)[1]
    assert licence.gate(p, TODAY, PUB) == (True, "")


def test_an_expired_licence_blocks_with_the_message_in_japanese_english_and_chinese(tmp_path: Path) -> None:
    p = make(tmp_path)
    st = licence.check(p, date(2027, 1, 2), PUB)
    assert st.state == "expired" and not st.usable and st.days_left == -1
    allowed, text = licence.gate(p, date(2027, 1, 2), PUB)
    assert allowed is False
    ja, en, zh = text.split("\n")
    assert "有効期限（2027-01-01）が切れています" in ja and "expired on 2027-01-01" in en and "2027-01-01 到期" in zh
    assert licence.message(st, "ja") == ja and licence.message(st, "en") == en and licence.message(st, "zh") == zh
    assert licence.check(p, date(2027, 1, 1), PUB).state == "expiring", "the last day still counts"


def test_the_licence_cannot_be_edited_forged_or_read_with_another_key(tmp_path: Path) -> None:
    p = make(tmp_path)
    raw = json.loads(p.read_text(encoding="utf-8"))
    later = json.loads(json.dumps(raw))
    later["licence"]["expires"] = "2099-01-01"
    p.write_text(json.dumps(later), encoding="utf-8")
    assert licence.check(p, TODAY, PUB).state == "bad_signature", "a later expiry date breaks the signature"
    other = json.loads(json.dumps(raw))
    other["licence"]["studio"] = "Someone Else"
    p.write_text(json.dumps(other), encoding="utf-8")
    assert licence.check(p, TODAY, PUB).state == "bad_signature"
    p.write_text(json.dumps(raw), encoding="utf-8")
    assert licence.check(p, TODAY, VECTORS[1][1]).state == "bad_signature", "signed by another key"
    assert licence.check(p, TODAY, PUB).state == "ok"


def test_damaged_files_missing_files_and_early_dates(tmp_path: Path) -> None:
    p = tmp_path / "x.json"
    for text in ("", "not json", "{}", json.dumps({"licence": {"id": "x"}, "signature": "AAAA"}), json.dumps({"licence": {}, "signature": "!!!"})):
        p.write_text(text, encoding="utf-8")
        assert licence.check(p, TODAY, PUB).state == "unreadable", text
    assert licence.check(tmp_path / "nothing.json", TODAY, PUB).state == "missing"
    assert licence.check(make(tmp_path, issued=date(2026, 12, 1)), TODAY, PUB).state == "not_yet_valid"
    for st in ("ok", "expiring", "expired", "not_yet_valid", "bad_signature", "unreadable", "missing"):
        assert set(licence.MESSAGES[st]) == {"ja", "en", "zh"}


def test_no_licence_is_allowed_unless_one_is_required(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(licence.ENV_REQUIRE, raising=False)
    assert licence.gate(tmp_path / "none.json", TODAY, PUB) == (True, "")
    monkeypatch.setenv(licence.ENV_REQUIRE, "1")
    allowed, text = licence.gate(tmp_path / "none.json", TODAY, PUB)
    assert allowed is False and "ライセンスファイルが見つかりません" in text and "未找到许可证文件" in text


def test_the_commands_stop_on_a_bad_licence_and_licence_info_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = make(tmp_path, issued=date(2020, 1, 1), expires=date(2021, 1, 1))
    monkeypatch.setenv(licence.ENV_FILE, str(p))
    monkeypatch.setattr(licence, "PUBLIC_KEY_HEX", PUB)
    runner = CliRunner()
    res = runner.invoke(cli.app, ["check", str(tmp_path), "--out", str(tmp_path / "r")])
    assert res.exit_code == 3 and "有効期限（2021-01-01）が切れています" in res.output 
    info = runner.invoke(cli.app, ["licence-info"])
    assert info.exit_code == 1 and "expired on 2021-01-01" in info.output
    monkeypatch.delenv(licence.ENV_FILE)
    monkeypatch.setenv(licence.ENV_FILE, str(tmp_path / "none.json"))
    assert runner.invoke(cli.app, ["licence-info"]).exit_code == 0, "no licence is not an error unless required"


def test_the_public_key_in_the_app_is_a_real_point_and_no_private_key_is_in_the_repository() -> None:
    assert len(licence.PUBLIC_KEY_HEX) == 64 and licence.PUBLIC_KEY_HEX != "0" * 64
    assert ed25519._decompress(bytes.fromhex(licence.PUBLIC_KEY_HEX)) is not None
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True).stdout.splitlines()
    assert not [f for f in listed if "licence_private" in f or f.endswith((".key", ".pem"))]


def test_the_issuing_tool_makes_keys_with_mode_600_signs_and_verifies_offline(tmp_path: Path) -> None:
    tool = [sys.executable, str(ROOT / "scripts" / "make_licence.py"), "--keys", str(tmp_path / "keys")]
    out = subprocess.run([*tool, "keygen"], capture_output=True, text=True)
    assert out.returncode == 0 and (tmp_path / "keys" / "licence_private.key").is_file()
    pub = (tmp_path / "keys" / "licence_public.key").read_text(encoding="utf-8").strip()
    if sys.platform != "win32":
        assert (tmp_path / "keys" / "licence_private.key").stat().st_mode & 0o777 == 0o600
    assert subprocess.run([*tool, "keygen"], capture_output=True, text=True).returncode != 0, "never overwrites a private key"
    f = tmp_path / "l.json"
    assert subprocess.run([*tool, "issue", "--studio", "Studio Z", "--days", "90", "--out", str(f)], capture_output=True, text=True).returncode == 0
    body = json.loads(f.read_text(encoding="utf-8"))
    assert body["licence"]["studio"] == "Studio Z" and len(base64.b64decode(body["signature"])) == 64
    ok = subprocess.run([*tool, "verify", str(f), "--public", pub], capture_output=True, text=True)
    assert ok.returncode == 0 and "Studio Z" in ok.stdout
    assert subprocess.run([*tool, "verify", str(f), "--public", VECTORS[0][1]], capture_output=True, text=True).returncode == 1
