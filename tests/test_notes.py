"""Notes mode (animecheck serve --demo --notes): saving, editing and deleting notes, the page script, live reload, the notes command."""

import base64
import http.client
import io
import json
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from PIL import Image
from typer.testing import CliRunner

from animecheck import cli
from animecheck.web import notes as nm
from animecheck.web.app import create_app

TOKEN = "t0ken"
runner = CliRunner()


def png_uri(size=(30, 20), colour=(200, 30, 30)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@pytest.fixture()
def srv(tmp_path: Path):  # type: ignore[no-untyped-def]
    ui = tmp_path / "uifiles"
    ui.mkdir()
    (ui / "x.txt").write_text("v1")
    app = create_app(token=TOKEN, notes=True, notes_path=tmp_path / "ui_notes.json", watch=[ui])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    yield SimpleNamespace(port=port, tmp=tmp_path, ui=ui)
    server.should_exit = True
    thread.join(10)


def call(srv, method: str, path: str, body: dict | None = None, token: str | None = TOKEN):  # type: ignore[no-untyped-def]
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=30)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-AnimeCheck-Token"] = token
    conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
    r = conn.getresponse()
    raw = r.read().decode()
    return r.status, (json.loads(raw) if raw and r.getheader("content-type", "").startswith("application/json") else raw)


NEW = {"screen": "viewer:cut_flagged frame 1", "selector": "#flist > div.grp.high > div.f:nth-of-type(2)", "element_text": "色違い 7コマ",
       "note": "ここが見づらい", "viewport": {"w": 1440, "h": 900}}


def test_a_note_is_saved_with_its_selector_text_crop_and_timestamp(srv) -> None:  # type: ignore[no-untyped-def]
    status, note = call(srv, "POST", "/api/notes", {**NEW, "crop": png_uri()})
    assert status == 200 and note["id"] == 1 and note["status"] == "open"
    assert note["selector"] == NEW["selector"] and note["element_text"] == "色違い 7コマ" and note["screen"].startswith("viewer:")
    assert note["note"] == "ここが見づらい" and note["viewport"] == {"w": 1440, "h": 900}
    assert note["created"] and note["updated"] == note["created"]
    saved = json.loads((srv.tmp / "ui_notes.json").read_text(encoding="utf-8"))
    assert saved["notes"][0]["crop"] == "ui_notes/note-1.png"
    crop = Image.open(srv.tmp / "ui_notes" / "note-1.png")
    assert crop.size == (30, 20)  # the crop is a real PNG file next to the notes file
    assert call(srv, "GET", "/api/notes")[1]["notes"][0]["id"] == 1


def test_ids_count_up_and_are_not_reused_after_a_delete(srv) -> None:  # type: ignore[no-untyped-def]
    ids = [call(srv, "POST", "/api/notes", {**NEW, "note": f"n{i}"})[1]["id"] for i in range(3)]
    assert ids == [1, 2, 3]
    assert call(srv, "DELETE", "/api/notes/3")[0] == 204
    assert call(srv, "POST", "/api/notes", NEW)[1]["id"] == 3  # the highest id is gone, so the next one takes its number
    call(srv, "DELETE", "/api/notes/1")
    assert call(srv, "POST", "/api/notes", NEW)[1]["id"] == 4


def test_a_note_can_be_edited_marked_done_with_a_reply_and_reopened(srv) -> None:  # type: ignore[no-untyped-def]
    call(srv, "POST", "/api/notes", NEW)
    status, edited = call(srv, "PUT", "/api/notes/1", {"note": "文言を変えたい"})
    assert status == 200 and edited["note"] == "文言を変えたい" and edited["status"] == "open"
    _, done = call(srv, "PUT", "/api/notes/1", {"status": "done", "reply": "見出しの文言を変更"})
    assert done["status"] == "done" and done["reply"] == "見出しの文言を変更" and done["note"] == "文言を変えたい"
    assert call(srv, "PUT", "/api/notes/1", {"status": "open"})[1]["status"] == "open"
    assert call(srv, "PUT", "/api/notes/9", {"note": "x"})[0] == 404
    assert call(srv, "PUT", "/api/notes/1", {"note": ""})[0] == 422  # an empty note is refused


def test_a_note_can_be_deleted_with_its_crop(srv) -> None:  # type: ignore[no-untyped-def]
    call(srv, "POST", "/api/notes", {**NEW, "crop": png_uri()})
    assert (srv.tmp / "ui_notes" / "note-1.png").is_file()
    assert call(srv, "DELETE", "/api/notes/1")[0] == 204
    assert not (srv.tmp / "ui_notes" / "note-1.png").exists()
    assert call(srv, "GET", "/api/notes")[1]["notes"] == []
    assert call(srv, "DELETE", "/api/notes/1")[0] == 404


def test_bad_input_is_refused_and_nothing_is_written(srv) -> None:  # type: ignore[no-untyped-def]
    assert call(srv, "POST", "/api/notes", {**NEW, "note": ""})[0] == 422
    assert call(srv, "POST", "/api/notes", {**NEW, "crop": "data:image/png;base64,AAAA"})[0] == 400  # not a PNG
    assert call(srv, "POST", "/api/notes", {**NEW, "crop": "http://elsewhere/x.png"})[0] == 400
    assert not (srv.tmp / "ui_notes.json").exists()


def test_every_notes_endpoint_needs_the_token(srv) -> None:  # type: ignore[no-untyped-def]
    for method, path in (("GET", "/api/notes"), ("POST", "/api/notes"), ("PUT", "/api/notes/1"), ("DELETE", "/api/notes/1"), ("GET", "/api/ui-version")):
        assert call(srv, method, path, NEW if method in ("POST", "PUT") else None, token=None)[0] == 403
        assert call(srv, method, path, NEW if method in ("POST", "PUT") else None, token="wrong")[0] == 403


def test_the_page_carries_the_notes_script_only_in_notes_mode(srv) -> None:  # type: ignore[no-untyped-def]
    _, page = call(srv, "GET", "/", token=None)
    assert 'id="pn-script"' in page and "メモ" in page and TOKEN in page
    plain = create_app(token="x")
    html = next(r for r in plain.routes if getattr(r, "path", "") == "/").endpoint()  # type: ignore[attr-defined]
    assert "pn-script" not in html and "メモ" not in html
    off = next(r for r in plain.routes if getattr(r, "path", "") == "/api/notes").endpoint  # type: ignore[attr-defined]
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as e:
        off()
    assert e.value.status_code == 404  # no notes endpoint answers when the mode is off


def test_live_reload_version_changes_when_a_ui_file_changes(srv) -> None:  # type: ignore[no-untyped-def]
    v1 = call(srv, "GET", "/api/ui-version")[1]["version"]
    assert call(srv, "GET", "/api/ui-version")[1]["version"] == v1  # stable while nothing changes
    (srv.ui / "x.txt").write_text("v2 changed")
    v2 = call(srv, "GET", "/api/ui-version")[1]["version"]
    assert v2 != v1
    (srv.ui / "new.css").write_text("a{}")
    assert call(srv, "GET", "/api/ui-version")[1]["version"] != v2
    # the real UI files are watched too
    assert any(p.name == "page.py" for p in nm.ui_files()) and any(p.name == "template.py" for p in nm.ui_files())


def test_notes_command_prints_open_notes_readably(tmp_path: Path) -> None:
    f = tmp_path / "ui_notes.json"
    store = nm.NoteStore(f)
    a = store.add(nm.NoteIn(**NEW, crop=png_uri()))
    b = store.add(nm.NoteIn(**{**NEW, "note": "二つ目"}))
    store.update(b.id, nm.NoteEdit(status="done", reply="直した"))
    out = runner.invoke(cli.app, ["notes", "--file", str(f)]).output
    assert f"#{a.id} [open]" in out and "ここが見づらい" in out and "ui_notes/note-1.png" in out and "#2" not in out
    all_out = runner.invoke(cli.app, ["notes", "--all", "--file", str(f)]).output
    assert "#2 [done]" in all_out and "reply:   直した" in all_out
    empty = runner.invoke(cli.app, ["notes", "--file", str(tmp_path / "none.json")]).output
    assert "No notes yet." in empty


def test_serve_has_a_notes_flag_and_the_mac_app_starts_with_it() -> None:
    assert "--notes" in runner.invoke(cli.app, ["serve", "--help"]).output
    from tests.test_mac_app import script

    text = (script().build_app(Path(__import__("tempfile").mkdtemp())) / "Contents" / "MacOS" / "Passato").read_text(encoding="utf-8")
    assert "serve --demo --no-open --notes" in text


def test_claude_md_tells_how_to_apply_notes() -> None:
    text = (Path(__file__).resolve().parent.parent / "CLAUDE.md").read_text(encoding="utf-8")
    assert "When asked to apply UI notes: read ui_notes.json" in text and "ask about any note that conflicts with SPEC.md" in text
