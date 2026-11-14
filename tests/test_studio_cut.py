"""The studio shows a cel cut next to a clip: live candidates while the check runs, auto-fix into a copy, before/after crops, undo, verification."""

import time
from pathlib import Path

from animecheck.studio import Studio
from animecheck.synthetic.generate import GenerateParams, generate_cut
from animecheck.synthetic.inject import inject_errors


def _wait(st: Studio, jid: str) -> dict:
    for _ in range(600):
        s = st.status(jid)
        if s["state"] != "running":
            return s
        time.sleep(0.1)
    raise AssertionError("check did not finish")


def _planted(tmp_path: Path) -> Path:
    clean, bad = tmp_path / "clean", tmp_path / "bad"
    generate_cut(clean, GenerateParams(seed=11, width=1280, height=720, drawings=8, cut_id="c1", presets=["hard", "thin_lines"]))
    inject_errors(clean, bad, n_errors=8, seed=5, max_per_drawing=3)
    return bad


def test_cut_job_streams_live_candidates_then_final(tmp_path: Path) -> None:
    st = Studio()
    try:
        oid = st.offer_cut(_planted(tmp_path), "C-012")
        assert st.offers() == [{"id": oid, "name": "C-012", "kind": "cut"}]
        job = st.start_offered(oid)
        done = _wait(st, job.id)
        assert done["state"] == "done" and done["kind"] == "cut"
        assert done["result"]["items"], "planted mistakes are found"
        assert done["live_total"] >= 1 and done["checks"][0] == done["checks"][1]
        assert st.status(job.id, since=done["live_total"])["live"] == []
        it = done["result"]["items"][0]
        assert set(it["label"]) >= {"ja", "en", "zh"}
        assert st.cut_frame(job.id, it["frame"], 480, it["bbox"]).startswith("data:image/png")
    finally:
        st.close()


def test_cut_fix_undo_and_verify_never_touch_the_original(tmp_path: Path) -> None:
    bad = _planted(tmp_path)
    before = sorted((p.name, p.stat().st_size) for p in bad.rglob("*") if p.is_file())
    st = Studio()
    try:
        job = st.start_cut(bad)
        _wait(st, job.id)
        fx = st.cut_fix(job.id)
        assert fx["fixes"], "at least one deterministic fix applies"
        f0 = fx["fixes"][0]
        assert st.cut_crop(job.id, f0["frame"], f0["bbox"], "fixed").startswith("data:image/png")
        for m in job.result["items"]:
            st.mark(job.id, m["code"], m["frame"], m["bbox"], "correct", m["layer"], m["drawing"])
        v = st.cut_verify(job.id)
        assert any(i["status"] == "fixed" for i in v["items"])
        back = st.cut_undo(job.id, None)
        assert back["fixes"] == [] and back["reverted"] >= 1
    finally:
        st.close()
    assert before == sorted((p.name, p.stat().st_size) for p in bad.rglob("*") if p.is_file())
