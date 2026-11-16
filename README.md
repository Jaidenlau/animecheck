# AnimeCheck

AnimeCheck is a program for people who finish anime. When a studio paints a cut (one shot), someone has to look through every painted frame for mistakes: a colour that does not match the colour model, a patch left unpainted, a stray speck of dust, a drawing numbered wrongly on the timing sheet. AnimeCheck does that first pass for you. You point it at a folder holding one cut and, in a few seconds, it writes a single report page that lists each mistake it found, which drawing and frames it is on, how sure it is, and a picture of the frame with the problem boxed. It runs only on your own computer, sends nothing anywhere, never changes your files, and never draws or paints. It only points at problems, and for two safe cases (a speck of dust, and an empty patch fully enclosed by lines and bordered by exactly one colour from the colour model) it can write a corrected copy into a new folder.

## Install

Python 3.11 or newer.

```
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Dependencies are numpy, opencv-python-headless, Pillow, scikit-image, pydantic, typer, jinja2 (and pytest for development). The optional web UI adds fastapi and uvicorn (`pip install -e ".[web]"`), and the optional PSD adapter adds psd-tools (`pip install -e ".[psd]"`). Nothing in the program makes an outbound network call.

## The studio (video workflow in the browser)

```
animecheck studio                          # drop a clip, check it, click through the problems, mark them into the retake list, export it, verify the retake
python scripts/demo_director.py --source clip.mp4 --out demo_video   # records a scripted 60-90 s product demo of it (Playwright + ffmpeg; the footage is one parameter)
```

## Plant and catch (demo)

```
animecheck demo-live demo/cut_pass --count 10      # or a clip: animecheck demo-live clip.mp4
```

Plants hidden mistakes in a copy, checks it, and shows planted vs found with a big counter. The page says plainly that the mistakes were planted.

On a clip: `animecheck demo-live clip.mp4 --busiest 60 --profile subtle --review` picks the busiest 60 seconds (by measured detail and motion), plants small realistic mistakes, and opens a review playback that zooms into every found problem (Japanese, English, Chinese, Korean, Vietnamese; a button records it as MP4).

## Retake verification

```
animecheck verify-retake old_cut new_cut --report report.json --out verify_out --lang ja   # or two clips
```

Fixed / not fixed for every flagged problem, anything else that changed outside the flagged areas, and any new problem, with before and after pictures.

## Retake list (リテイク表)

```
animecheck export-retake-list cut_001_broken --out list --lang all --format xlsx,html,pdf   # ja / en / zh
animecheck export-retake-list clip_out --out list --lang zh                                # a video report folder
```

One row per problem with timecode, check type, a plain description and a close-up. The .xlsx is written with the standard library only.

## Video QC on finished footage (second layer, SPEC 15)

The cel checks above are the core. For footage that has already been composited (an .mp4 or .mov) there is a second, smaller layer. It
reads the file with OpenCV, never writes it, and flags only changes that are isolated in time with the neighbouring frames in agreement.

```
animecheck check-video clip.mp4 --out clip_out          # shots with timecodes, flags, crops of frames n-1, n, n+1
animecheck check-video clip.mp4 --out clip_out --profile studio_profile.json   # leave logos, subtitles and credits out (video.ignore_boxes)
animecheck export-retakes clip_out --out retake_list.csv   # the リテイク表 (also written by check-video, with video_report.html)
animecheck export-feedback clip_out --out judged.jsonl     # every 正しい / 誤検出 pressed in the player, with crops
animecheck serve-video clip.mp4 --report clip_out       # the player: play, step, timeline with problem markers (Japanese by default)
animecheck make-clips --out clips --count 3             # clean synthetic test clips (nothing is downloaded)
animecheck inject-video clips/clean_001.mp4 --out bad.mp4 --errors 20   # plants errors, writes bad.mp4.truth.json
animecheck eval-video clips/clean_001.mp4 --work eval_work --errors 20  # the clean test, then recall and precision per code
```

Codes: COLOR_POP (色パカ), ELEMENT_DROP (素材抜け), JITTER (ガタつき), FRAME_DUP_DROP (コマ重複・コマ落ち), BLANK_FRAME (空白フレーム), CUT_EDGE_FRAME (頭尻の1コマ残り), INTERLACE_COMB (インターレースの残り), BLOCK_BANDING (ブロックノイズ・バンディング), VIDEO_SPEC (解像度・フレームレート違い: needs `video.width` / `height` / `fps` in the studio profile given with `--profile`). Flashes, impact frames,
smears, fades, dissolves, static overlays and deliberate holds are recognised and do not raise flags at display confidence (SPEC 15.5). Footage is
never committed. Limits are in KNOWN_LIMITS.md.

## The five commands

### 1. `generate`: make a clean test cut

```
animecheck generate --out synthetic/cut_001 --seed 1
```

Draws a simple animated character and a bouncing ball with code: 24 frames, held on 2s (layer A, 12 drawings) and 3s (layer B, 8 drawings), at 1920x1080, with line, paint and shadow layers. It also writes an empty `truth.json`. Options: `--seed`, `--width`, `--height`, `--drawings`, `--line-width`, `--no-shadow-layer`, `--cut-id`. Takes about 3 seconds.

### 2. `inject`: break it in known ways

```
animecheck inject synthetic/cut_001 --errors 20 --seed 7 --out synthetic/cut_001_broken
```

Copies the clean cut and injects errors of nine kinds (wrong colour, missed paint, dust, line gap, wrong layer, frame order, registration shift, flicker, leftover trace line), writing `truth.json` with every one. The original is never modified. Defaults: 20 errors, seed 7.

### 3. `check`: find the mistakes

```
animecheck check synthetic/cut_001_broken --out report.html
```

Runs every check and writes `report.html` plus `report.json` next to it. Prints a one-line summary, for example `28 problems found: 7 high, 19 medium, 2 low`. A full-size cut of 20 drawings takes about 6 seconds. Open `report.html` in any browser.

### 4. `fix`: write a corrected copy

```
animecheck fix synthetic/cut_001_broken --out synthetic/cut_001_fixed
```

Applies only two deterministic fixes, into a new folder, and records every change in `fixes.json`:

* **Dust removal.** Specks flagged with confidence 0.9 or more are made transparent.
* **Fill missed paint.** An unpainted patch fully enclosed by lines, bordered on all sides by exactly one colour from the colour model, is filled with that colour. If the border touches two colours, or the patch is only part of a painted area, nothing is filled and the flag stays for a person.

Nothing else is ever fixed. Line gaps, wrong colours and shifted frames need a human. The output folder must be new or empty and outside the original.

**Undo.** `fixes.json` gives every fix an id (`fix-001`, ...), the rectangle it touched, and SHA-256 hashes of that rectangle's pixels before and after. The fixed folder also keeps the original rectangle of each fix in `fixes_undo/`. To take fixes back:

```
animecheck undo-fix synthetic/cut_001_fixed --fix fix-002 --out synthetic/cut_001_undone
animecheck undo-fix synthetic/cut_001_fixed --all
```

This writes a new folder (default `<fixed>_undone`) with those fixes reverted; the fixed copy and the original cut are never touched. It refuses, and writes nothing, if the fixed pixels were edited since (hash mismatch) or if the fix overlaps one you are keeping. In the web UI each applied fix has a 「元に戻す / Undo」 button that does the same into a new sibling folder.

### Log file and feedback export

`animecheck log-path` prints where the local log is (macOS `~/Library/Logs/Passato`, Windows `%LOCALAPPDATA%\Passato\Logs`, Linux `~/.local/state/passato`). It rotates at 2 MB and keeps 5 files. It records the version, the command, the cut's folder name, seconds per check, flag counts, warnings, and errors with tracebacks. It never records pixels or file contents, and nothing is sent anywhere.

`animecheck export-feedback <folder> --out feedback.jsonl` turns every 正しい / 誤検出 click (the `feedback.json` in an episode folder) into one JSONL line per flag: check code, confidence, bbox, label (`correct` or `false_alarm`), crop path, cut hash, palette hash and app version. Crops (at most 120 px a side, never a full frame) are copied to `feedback_crops/` beside the file. A flag with no box gets no crop.

### 5. `eval`: prove the checker works

```
animecheck make-evalset --seeds 10 --errors 20 --out synthetic/evalset
animecheck eval --dir synthetic/evalset
```

`make-evalset` writes 10 clean cuts and 10 broken versions (`cut_NNN` and `cut_NNN_broken`). `eval` checks every cut in parallel (`--jobs 1` runs them one by one), compares each `*_broken` cut with its `truth.json`, and prints precision and recall per kind of mistake. It also counts the flags raised on the clean cuts, which must be zero. On a 12-core laptop it takes about 26 seconds.

## The web UI

```
pip install -e ".[web]"
animecheck serve
```

Opens `http://127.0.0.1:8765/` in your browser. Pick a cut folder in the list (or type a path), press **検査する / Check**, and the same report appears inline on the page. **修正コピーを作る / Write fixed copy** runs `fix` into a new folder next to the cut (`cut_001_fixed`, then `cut_001_fixed_2`, and so on; it never overwrites) and offers a button to check the fixed copy straight away. **レポートを保存 / Save report** downloads the report as a single file. The page opens in Japanese; the button at the top switches it to English. Options: `--port`, `--start` (the folder the picker opens in), `--no-open`.

It is still fully local. The server listens on 127.0.0.1 only (there is no option to change that) and never connects out. Because other web pages open in your browser can reach a local server, it also refuses any request whose Host is not `localhost` or `127.0.0.1`, requires a random per-run token on every API call, lists folders but never files, and runs the report in a sandboxed frame.

### The demo and the Mac app

`animecheck serve --demo` opens the web UI, in Japanese, on the cuts in `demo/`: `cut_flagged` (exactly one clear flag of each of the nine kinds) and `cut_pass` (合格, zero flags), with a button to switch between them. They are seeded 1920x1080 cuts made with the `gradients` and `aa_lines` presets, committed to the repo (about 2 MB) and rebuilt, identical byte for byte, by `python scripts/build_demo.py` (`--check` compares). The demo works on a throwaway copy, so fixing, undoing and marking flags never change `demo/`. Closing the page stops the server. (`--demo-cut PATH` is the old behaviour: open straight into one cut of yours.)

`python scripts/build_mac_app.py` builds `dist/Passato.app` (git-ignored): a plain bundle (`Info.plist` and a shell launcher, no new dependency) that starts `serve --demo` from this repo's `.venv`, opens your browser, and stops the server when you close the page or quit the app. The repo path is written into it, so rebuild after moving the repo. Its server log is `~/Library/Logs/Passato/passato-app.log`.

If macOS refuses to open it the first time ("Apple cannot check it for malicious software", or the app is "damaged"), it is carrying the quarantine mark that downloads and copies from other Macs get: double-click it once, then open System Settings → Privacy & Security, scroll to "Passato was blocked", press Open Anyway, and confirm with your password. Or run `xattr -dr com.apple.quarantine dist/Passato.app` in the repo folder and double-click again. (On macOS 14 and earlier, Control-click → Open → Open also works.)

## What the report shows

`report.html` is one file that works offline (about 400 KB with the pictures built in). It opens in Japanese; the language button at the top switches the whole page between Japanese and English.

1. **Header.** Cut id, number of frames and drawings, time taken, version, date.
2. **Summary.** The count of problems by severity in one sentence, with a rough fix-time estimate (5 minutes per high, 2 per medium, 1 per low, labelled as rough).
3. **Flag list,** sorted by severity and then by frame. Each row has a thumbnail with a **magenta box** around the problem, the severity (要リテイク high, 要修正 medium, 確認推奨 low), the kind of mistake, the drawing and frames (for example `A_0004 · 7〜8コマ`), what was found (検出), what it should be (本来), and how sure the check is: 確実 (0.9 or more), おそらく (0.7 to 0.9) or 要確認 (0.6 to 0.7).
4. **Click a row** to open the **close-up** (the problem enlarged 4x, pixels kept sharp, outlined in magenta) and the full-size frame. Beside the close-up is what it should look like: for 色違い the expected and found colours as swatches with their palette names; for ズレ and ちらつき the same spot in the previous drawing; for the rest the same spot on the line layer. The close-ups are also saved as PNG files in `<report name>_crops/` next to the report (never inside the cut). Only the first 300 flags get one.

   **PDFで保存 / Save as PDF** at the top opens the browser's print dialog (choose "Save as PDF"). The print layout is A4, one flag per block, with the cut name, date and counts at the top of each page; it prints in the language currently shown (Japanese by default).
5. **Low-confidence section,** collapsed. Anything below 0.6 goes here instead of the main list.
6. **Footer.** "AnimeCheck checks, it never draws. 検査のみ、描画はしません。"

`report.json` holds the same flags as structured data.

## What it checks

| Kind | Japanese | What it looks for |
|---|---|---|
| WRONG_COLOR | 色違い | A painted region whose colour is not in the colour model |
| MISSED_PAINT | 塗り残し | Unpainted patches inside areas enclosed by lines |
| DUST | ゴミ | Small stray specks away from the line art |
| LINE_GAP | 線切れ | A break in a line, two stroke ends pointing at each other |
| WRONG_LAYER | レイヤー違い | A shadow colour on the paint layer, or a normal colour on the shadow layer |
| FRAME_ORDER | 番号違い | Drawings on disk that do not match the timing sheet: missing, unlisted, duplicate, identical, or numbers out of order |
| REGISTRATION | ズレ | A drawing that jumps off the path its neighbours give it, with the next drawing jumping back |
| FLICKER | ちらつき | A part that changes colour on one or two drawings and changes back |
| TRACE_LEFT | 色トレス残り | A leftover red, blue or green trace line |
| TIMING_MISMATCH | タイミング違い | When the delivered frames change drawing against the timesheet (needs `delivered` in cut.json: a video or a folder of frames) |

A false alarm costs more than a miss, because inspectors stop trusting a tool that cries wolf. When a check is unsure it lowers its confidence or stays silent.

## How well it works

Measured on the synthetic evaluation set (10 cuts, 200 injected errors, seeds 1 to 10):

```
code          injected  found  missed  false_alarms  precision  recall
WRONG_COLOR         20     20       0             0       1.00    1.00
MISSED_PAINT        22     21       1             0       1.00    0.95
DUST                22     22       0             0       1.00    1.00
LINE_GAP            21     18       3             0       1.00    0.86
WRONG_LAYER         22     21       1             0       1.00    0.95
FRAME_ORDER         23     23       0             0       1.00    1.00
REGISTRATION        22      4      18             0       1.00    0.18
FLICKER             25     23       2             0       1.00    0.92
TRACE_LEFT          23     23       0             0       1.00    1.00

Clean cuts: 0 flags across 10 cuts (required: 0)
```

These are synthetic cuts, so they show the checks work, not that they work on your studio's files yet. LINE_GAP and REGISTRATION are best effort in this version. REGISTRATION in particular cannot see shifts on the first or last drawings or on a bouncing object's vertical motion, so it finds few; what it does flag is right. Real studio formats arrive through adapters (see `SPEC.md`).

## The cut folder format

One simple folder per cut. Real formats are converted into this by adapters, so every check understands only one format.

```
cut_001/
  cut.json        cut id, frame size, fps, layers
  palette.json    the colour model: normal, shadow and highlight colours per part
  timesheet.csv   which drawing shows on which frame
  line/           A_0001.png ...  transparent background, dark lines
  paint/          flat paint, one PNG per drawing
  shadow/         optional shadow layer
```

`examples/cut_001` is a tiny hand-made example. The full definition is in `SPEC.md`, Section 4.

## One command for a studio delivery

`animecheck run <delivery> --out DIR` takes what a studio sent (a folder of TGA, PNG / TIFF or PSD files, an OpenToonz `.tlv`, a PaintBucket-Character folder, or one of our cut folders), finds the format itself, converts it into a new cut folder, checks every frame and writes `DIR/report.html` (Japanese by default), `report.json` and the retake list (`retake_list_ja.xlsx` and `.html`; `--lang all` and `--format csv,pdf` are options). The delivery is never changed. PSD deliveries also need `studio_profile.json` and `palette.json` in the folder (or `--studio-profile` and `--palette`).

## The free check (one cut, results the same day, footage deleted after)

Five commands; nothing in them ever sends anything.

1. `animecheck intake <the studio's cut or clip> --studio "Studio name"`: copies it into a new case folder (under `~/Desktop/passato-data/cases`, or `--root`), runs the check, prints the **purge-by date (30 days)**, and opens the review screen.
2. In the review screen mark every problem **正しい** (a real mistake) or **誤検出** (a false alarm), then press Ctrl+C in the terminal. `animecheck review <case>` opens it again.
3. `animecheck export-case <case>`: writes `send/` with **only the problems you marked 正しい**: the Japanese report and the retake sheet (xlsx and html; `--format xlsx,html,pdf`). If some were never marked it says so and stops (`--skip-unreviewed` leaves them out).
4. Send the files in `send/` yourself.
5. `animecheck purge <case>` (and delete the studio's original download or attachment yourself): everything is deleted except an anonymous `counts.json` (true and false alarms per check). `animecheck cases` lists every case with its purge-by date and marks the overdue ones.

Keep the cases folder somewhere that is not synced to a cloud service (the intake warns if it is).

## Windows package

`Build apps` (Actions, by hand) builds `Passato-windows.zip` with its `.sha256` file and then unzips it on a fresh Windows machine and runs `Passato.exe run` on the demo cuts, an empty folder and a PSD delivery. The guide for a studio PC is `docs/install_ja.md` (PDF next to it); the one-page security note is `docs/security_ja.md`. The package is not code-signed, so Windows may show a SmartScreen warning; the guide says what to do.

## Importing real studio files

Real formats are converted into the cut folder format by adapters in `animecheck/io/adapters/`.

**Timing sheets (XDTS).** `animecheck.io.adapters.xdts.parse_xdts("cut.xdts")` reads Toei's open digital timesheet format (the one Clip Studio Paint EX and OpenToonz write) and returns a `TimeSheet`; `timesheet_csv()` turns it into the `timesheet.csv` a cut folder needs. It follows the official Celsys spec (versions 5 and 10) and OpenToonz's reader. Frame numbers become 1-based, a cell number like `12` becomes the drawing `0012`, and holds are filled in. It ignores the dialog and camerawork fields, any timetable after the first, the `header` cut and scene numbers (returned, not used), keyframe and reference-frame marks, and the `subversion` extension; every ignored item is listed in `XdtsImport.ignored`. It refuses, rather than guesses at, cell numbers with a letter suffix (`12A`), unknown markers, negative frames, and layer names that are not a single letter unless you pass `layer_map={"cel1": "A"}`. The full list is at the top of `xdts.py`.

**Colour model (palette from an image).** `animecheck palette-from-image model.png --out palette.json` finds the flat colour swatches in a colour model image, shows each with its RGB value, and asks you to name each part in the terminal (plus a Japanese name, the character, and the line colour). It writes `palette.json` and will not overwrite an existing one without `--force`. Assumptions, all checked and refused with a message when they do not hold: swatches are single exact colours in a PNG (a JPEG's noisy swatches are not found), at least 400 px (`--min-area`), the background is the colour of the image border, and each row of swatches is one part read left to right as normal, shadow, highlight (`--layout columns` reads columns instead). Labels on the sheet are not read. Check the result before using it on a real cut.

**Import a studio delivery.** `animecheck import <delivery> --out <cut>` combines the PSD adapter, the XDTS importer and the colour model reader. The delivery folder holds one PSD per drawing (`A_0001.psd`), one `.xdts` (or a `timesheet.csv` already in our format) and the colour model: a `palette.json`, or `--palette-image model.png` with `--parts skin=肌,hair=髪` (top to bottom; asked in the terminal if left out). `--studio-profile` points at the studio's `studio_profile.json` (default: the one in the delivery folder). The delivery folder is never modified; the cut is built aside and moved to `--out` only when it loads cleanly, so a failed import leaves nothing behind. If the delivery has no shadow layer, `shadow_on_paint_layer` is set so the wrong-layer check is skipped. Notes from the adapters (layers skipped, opacity not applied) are printed.

**Layered files (PSD).** `animecheck.io.adapters.psd` turns one finished drawing in a PSD into our `line/`, `paint/`, `shadow/` and `highlight/` PNGs (`pip install -e ".[psd]"`). Every studio names layers differently, so you write a `studio_profile.json` once per studio (see `examples/studio_profile.json`): a `file_pattern` that reads the cel letter and drawing number from the file name (`A_0001.psd`), and ordered `rules`, regular expressions on layer names, that say which layers are line, paint, shadow or highlight. `read_psd` reads one file, `write_drawing` writes its PNGs, and `convert_psds` converts all the drawings of a cut, checking everything first and writing nothing unless every file is usable.

This adapter was built without a real studio PSD, so its assumptions matter. It reads only pixel layers, skips hidden layers and anything the profile ignores, merges several layers of one kind bottom to top, and reads pixels **raw**: layer opacity, blend modes, masks and clipping are not applied (flat paint must keep its exact colours) and each one found is listed in the drawing's `notes`. It accepts only 8-bit RGB. A layer that matches no rule is skipped and listed, and a PSD where nothing matches is refused, so a wrong profile shows up immediately. The tests use hand-written PSDs laid out the way Photoshop lays them out (including Japanese layer names), plus a round trip of a whole synthetic cut through PSD that must give identical pixels and zero flags. Try it on one real PSD from a studio before relying on it. The full list is at the top of `psd.py`.

## Rules

* **Local only.** No outbound network calls, no telemetry, no cloud. The web UI listens on 127.0.0.1 and nothing else.
* **Never overwrites originals.** Every output goes to a new folder.
* **Never draws.** Checks flag. The only fixes are the two above, and they are deterministic.
* **Zero flags on a clean cut** is a required test, never weakened to make a check pass.

## Development

```
pytest
python scripts/install_hooks.py
```

Run `scripts/install_hooks.py` once in every clone (the PC too); git does not copy hooks with the repository. It installs two:

* **pre-commit** blocks any staged file under `realframes/`, `realframes_out/` or `synthetic/`, and any `.psd`, `.tga`, `.tif`, `.tiff` or `.mp4` file outside `tests/fixtures/`, so private or heavy data can never be committed.
* **pre-push** clears every `__pycache__` and runs `pytest`; if any test fails the push is blocked. It takes about a minute and a half. (`git push --no-verify` skips it; do not.)

In a commit chain never pipe pytest (`pytest | tail && git commit` commits on `tail`'s status): use `pytest > out.txt && git commit`.

`SPEC.md` is the source of truth for the checks, thresholds and formats. If it and the code disagree, change the spec first. The Japanese labels in the report should be reviewed by a native speaker before a studio sees them.
