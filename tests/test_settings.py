"""Step 33: per-check sensitivity in plain words, the list of recent cuts, the three-language checker page and its keyboard shortcuts."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

from animecheck import config, settings  # noqa: E402
from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from animecheck.synthetic.inject import inject_errors  # noqa: E402
from animecheck.web import app as app_mod  # noqa: E402
from animecheck.web.app import create_app  # noqa: E402
from animecheck.web.page import PAGE  # noqa: E402
from tests.test_web import TOKEN, call  # noqa: E402


@pytest.fixture(scope="module")
def srv(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    root = tmp_path_factory.mktemp("settings_web")
    clean = generate_cut(root / "cut_001", GenerateParams(seed=1, width=640, height=360, drawings=6))
    inject_errors(clean, root / "cut_001_broken", n_errors=8, seed=7)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token=TOKEN, start_dir=root), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield SimpleNamespace(port=port, root=root)
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(settings.ENV_DIR, str(tmp_path / "settings"))
    return tmp_path / "settings"


def test_the_default_is_standard_for_every_check_and_the_levels_are_80_60_50(folder: Path) -> None:
    s = settings.load()
    assert s.sensitivity == {} and all(s.level(c) == "standard" and s.min_confidence(c) == config.REPORT_MIN_CONFIDENCE for c in config.CODES)
    assert settings.LEVEL_CONFIDENCE == {"low": 0.8, "standard": 0.6, "high": 0.5}


def test_only_what_differs_from_standard_is_saved_and_a_damaged_file_means_defaults(folder: Path) -> None:
    settings.save(settings.Settings(sensitivity={"DUST": "high", "LINE_GAP": "standard", "NOPE": "low"}))  # type: ignore[dict-item]
    assert settings.load().sensitivity == {"DUST": "high"}
    assert settings.load().min_confidence("DUST") == 0.5 and settings.load().min_confidence("LINE_GAP") == 0.6
    (folder / "settings.json").write_text("{not json", encoding="utf-8")
    assert settings.load().sensitivity == {}
    (folder / "settings.json").write_text('{"sensitivity": {"DUST": "loud"}, "lang": "xx"}', encoding="utf-8")
    assert settings.load().sensitivity == {} and settings.load().lang == "ja"


def test_every_level_is_explained_in_plain_words_in_three_languages() -> None:
    for lang in ("ja", "en", "zh"):
        assert set(settings.LEVEL_TEXT[lang]) == set(settings.LEVELS)
        assert all(name and why for name, why in settings.LEVEL_TEXT[lang].values())
    assert settings.LEVEL_TEXT["ja"]["standard"][0] == "標準（おすすめ）" and "見逃しが増えます" in settings.LEVEL_TEXT["ja"]["low"][1] and "誤検出が増えます" in settings.LEVEL_TEXT["ja"]["high"][1]


def test_recent_cuts_newest_first_without_duplicates_without_missing_folders_and_at_most_twelve(folder: Path, tmp_path: Path) -> None:
    cuts = []
    for i in range(15):
        d = tmp_path / f"cut_{i:02d}"
        d.mkdir()
        cuts.append(d)
        settings.add_recent(d, shown=i)
    settings.add_recent(cuts[3], shown=0, seconds=1.234)
    got = settings.recent_list()
    assert len(got) == settings.MAX_RECENT and got[0].name == "cut_03" and got[0].shown == 0 and got[0].seconds == 1.2
    assert [r.name for r in got].count("cut_03") == 1
    cuts[14].rmdir()
    assert "cut_14" not in [r.name for r in settings.recent_list()]


def test_the_settings_api_lists_every_check_in_three_languages_and_refuses_what_it_does_not_know(srv, folder: Path) -> None:  # type: ignore[no-untyped-def]
    status, data, _ = call(srv, "GET", "/api/settings")
    assert status == 200 and [c["code"] for c in data["codes"]] == list(config.CODES) and all(c["ja"] and c["en"] and c["zh"] for c in data["codes"])
    assert [lv["id"] for lv in data["levels"]] == ["low", "standard", "high"] and set(data["level_text"]) == {"ja", "en", "zh"}
    assert call(srv, "POST", "/api/settings", {"sensitivity": {"DUST": "high"}})[1]["sensitivity"] == {"DUST": "high"}
    assert call(srv, "GET", "/api/settings")[1]["sensitivity"] == {"DUST": "high"}
    assert call(srv, "POST", "/api/settings", {"sensitivity": {"NOPE": "high"}})[0] == 400
    assert call(srv, "POST", "/api/settings", {"sensitivity": {"DUST": "loud"}})[0] == 422
    assert call(srv, "GET", "/api/settings", token=None)[0] in (401, 403, 404)


def test_sensitivity_moves_only_the_line_below_which_a_finding_is_hidden(srv, folder: Path) -> None:  # type: ignore[no-untyped-def]
    path = str(srv.root / "cut_001_broken")
    base = call(srv, "POST", "/api/check", {"path": path})[1]
    assert base["flags"] and all(f["low"] == (f["confidence"] < 0.6) for f in base["flags"]) and all(f["code_zh"] and f["message_zh"] for f in base["flags"])
    call(srv, "POST", "/api/settings", {"sensitivity": {c: "low" for c in config.CODES}})
    careful = call(srv, "POST", "/api/check", {"path": path})[1]
    call(srv, "POST", "/api/settings", {"sensitivity": {c: "high" for c in config.CODES}})
    sensitive = call(srv, "POST", "/api/check", {"path": path})[1]
    assert len(careful["flags"]) == len(base["flags"]) == len(sensitive["flags"]), "the findings are the same; only what is shown changes"
    assert all(f["low"] == (f["confidence"] < 0.8) for f in careful["flags"]) and all(f["low"] == (f["confidence"] < 0.5) for f in sensitive["flags"])
    assert careful["summary"]["total"] <= base["summary"]["total"] <= sensitive["summary"]["total"]
    assert base["summary"]["total"] == sum(not f["low"] for f in base["flags"])


def test_a_checked_folder_becomes_a_recent_cut_but_a_dropped_upload_does_not(srv, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    path = str(srv.root / "cut_001")
    call(srv, "POST", "/api/check", {"path": path})
    assert call(srv, "GET", "/api/recent")[1] == [], "this folder is under the temp folder, like an upload"
    monkeypatch.setattr(app_mod, "_is_upload", lambda p: False)
    call(srv, "POST", "/api/check", {"path": path})
    rec = call(srv, "GET", "/api/recent")[1]
    assert len(rec) == 1 and rec[0]["name"] == "cut_001" and rec[0]["shown"] == 0 and rec[0]["path"] == str(Path(path).resolve())


def test_the_page_is_in_three_languages_has_the_home_screen_the_settings_and_the_shortcuts() -> None:
    for text in ("把镜头文件夹拖放到这里", "各项检查的灵敏度", "最近のカット", "Recent cuts", "最近的镜头", "感度を上げると見逃しは減りますが、間違った指摘（誤検出）が増えます", "键盘快捷键", "キーボードショートカット",
                 'id="settings"', 'id="help"', 'id="settingsbtn"', 'id="helpbtn"', "loadRecent", "openSettings", "toggleHelp", "nextLang()", 'k === "?"', 'k === "j" || k === "k"', 'k === "1" || k === "2"'):
        assert text in PAGE, text
    assert "story" not in PAGE.split("<script>")[1].split("</script>")[0].split("function renderIntro")[1].split("function whenText")[0], "the first screen is the drop area and the recent cuts"
    assert PAGE.count("lblWhat:") == 3
