# AnimeCheck

Read SPEC.md before any task. It is the source of truth. If a task conflicts with SPEC.md, stop and ask.

## Rules
- Local only. No network calls, no telemetry, no cloud SDKs. If a dependency phones home, do not add it.
- Never generate pixels. Checks flag. Fixes are deterministic and listed in SPEC.md Section 8 only. No inpainting, no ML drawing, ever.
- Never modify original files. All outputs go to a new folder.
- Precision over recall. A false alarm is worse than a miss. When unsure, lower confidence; do not flag.
- One format: the v0 cut folder in SPEC.md Section 4. Real formats come through adapters in animecheck/io/adapters/.
- Every check is a class in animecheck/checks/ with run(cut) -> list[Flag], and has unit tests on tiny hand-made images plus the synthetic cut.
- Zero flags at or above the 0.6 display threshold on a clean synthetic cut is a required passing test (flags below it are counted separately, SPEC 5 and 10). Never weaken it to make a check pass.
- Labels and messages exist in Japanese and English (config.py label dictionaries). Japanese is the default in the report.
- Python 3.11+, type hints everywhere, pydantic for all data shapes. Dependencies only: numpy, opencv-python-headless, Pillow, scikit-image, pydantic, typer, jinja2, pytest. Ask before adding anything else.
- Run `pytest` before saying a step is done. Report which "done when" criteria pass and which fail.
- Only commit if pytest passed in the same command (pytest && git commit). Clear __pycache__ before the final pytest run.
- Never pipe pytest output in a commit chain (`pytest | tail && git commit` commits on tail's status, not pytest's). Redirect it to a file instead: `pytest > out.txt && git commit`.
- Run `python scripts/install_hooks.py` once per clone. The pre-push hook runs pytest and blocks a failing push; the pre-commit hook blocks private data (realframes/, realframes_out/, synthetic/, and .psd/.tga/.tif/.mp4 outside tests/fixtures/). Never use --no-verify.
- Commit messages: one line, imperative. No AI attribution, no session links.

## Workflow
- Start each session by stating which Step of SPEC.md Section 12 we are on and listing the files you will touch.
- Build one step at a time. Do not start the next step until the current one's "done when" passes.
- When SPEC.md is wrong (a threshold, a format detail), say so and propose the change to SPEC.md first, then code.

## UI notes
- When asked to apply UI notes: read ui_notes.json, apply each note, mark each one done with a one-line reply of what changed, take before/after screenshots with playwright, and ask about any note that conflicts with SPEC.md.
