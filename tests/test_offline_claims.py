"""The claims of docs/security_ja.md that a test can hold: no network client in the product code, every server on 127.0.0.1, and `animecheck run` works with outbound connections forbidden."""

from __future__ import annotations

import re
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from animecheck.cli import app

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo" / "cut_flagged"
CLIENTS = re.compile(r"^\s*(?:import|from)\s+(requests|urllib\.request|urllib3|httpx|http\.client|ftplib|smtplib|poplib|imaplib|telnetlib|aiohttp|websockets?|paramiko|boto3|sentry_sdk)\b", re.M)


def product_files() -> list[Path]:
    return [p for p in sorted((ROOT / "animecheck").rglob("*.py"))]


def test_the_product_code_imports_no_network_client() -> None:
    hits = [f"{p.relative_to(ROOT)}: {m.group(1)}" for p in product_files() for m in CLIENTS.finditer(p.read_text(encoding="utf-8"))]
    assert not hits, hits


def test_every_server_the_product_starts_listens_on_loopback_only() -> None:
    text = "\n".join(p.read_text(encoding="utf-8") for p in product_files())
    hosts = re.findall(r"host\s*=\s*([\"'][^\"']*[\"'])", text)
    assert hosts and set(hosts) == {'"127.0.0.1"'}, set(hosts)
    assert "0.0.0.0" not in text


def test_run_works_when_every_outbound_connection_is_forbidden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []

    def refuse(*a, **k):  # type: ignore[no-untyped-def]
        calls.append(a)
        raise OSError("outbound connections are forbidden in this test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    res = CliRunner().invoke(app, ["run", str(DEMO), "--out", str(tmp_path / "out")])
    assert res.exit_code == 0, res.output
    assert (tmp_path / "out" / "report.html").is_file() and (tmp_path / "out" / "retake_list_ja.html").is_file()
    assert not calls, "the check tried to open a connection"
