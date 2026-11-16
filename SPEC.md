# AnimeCheck: Technical Build Spec, Version 0

**Note:** AnimeCheck is a placeholder name. Rename the package and CLI when the final name is decided; it is one find-and-replace.

**What this is:** the build plan for the first working version of AnimeCheck, the tool that checks anime finishing work (painted frames) before delivery and flags mistakes in minutes.

**Who it's for:** Jaiden, building tonight with Claude Code. Written so Claude Code can follow it step by step with no other context.

**Date:** 11 November 2026

---

## 0. How to use this with Claude Code

1. New empty folder. `git init`. Save this file as `SPEC.md` in the root.
2. Save Appendix A as `CLAUDE.md` in the root.
3. First message to Claude Code: "Read SPEC.md and CLAUDE.md. We are on Step 1 of Section 12. Tell me the files you will create before creating them."
4. Work in the order in Section 12. Do not skip. Each step has a "done when" test.
5. When something is unclear, Claude Code asks. It does not guess.

---

## 1. What we are building tonight

Version 0 is a command-line tool plus an HTML report. You point it at a folder containing one cut (one shot: the painted frames, the colour model, the timing sheet). In under ten seconds it produces a report listing every mistake it found, where, how sure it is, and a picture of each one.

Tonight's demo is: generate a fake but realistic cut, deliberately break it in twenty known ways, run AnimeCheck, and watch it find them. That demo is what you show studios this week, and it's what you record for Z Fellows.

**Done when:** `animecheck check ./synthetic/cut_001_broken --out report.html` finds at least 90% of injected errors with fewer than 10% false alarms on palette, missed paint, dust and frame order checks, and the report opens in a browser and shows each flagged frame with the problem circled.

**Not tonight:** real studio file formats, a graphical app, installers, machine learning, auto-fixes beyond dust removal. Those are days two to twenty.

---

## 2. Rules that never change

1. **Local only.** Everything runs on the user's machine. No network calls. No cloud. No telemetry in v0.
2. **Never generate pixels.** The tool flags and, where safe and deterministic, fixes. It never draws, redraws, inpaints or generates. If a fix needs judgement, it's a flag, not a fix.
3. **Never overwrite originals.** Fixes write to a new folder. Always.
4. **Precision over recall.** A false alarm costs more than a miss, because inspectors stop trusting a tool that cries wolf. When unsure, lower the confidence or don't flag.
5. **One format at a time.** v0 uses our own simple folder format. Real studio formats come through adapters later.
6. **Every flag explains itself.** Frame, location, what's wrong, what it should be, confidence.
7. **Labels in Japanese and English.** The user is a Japanese or Chinese inspector. English is the fallback, not the default.

---

## 3. Architecture

Plain Python. No frameworks beyond what's listed.

```
animecheck/
  __init__.py
  config.py            thresholds, version, label dictionaries
  schemas.py           pydantic models: Palette, TimeSheet, Cut, Flag, Report
  io/
    cut_folder.py      load our v0 folder format into a Cut object
    adapters/          later: psd.py, xdts.py, clip_export.py
  checks/
    base.py            Check interface: run(cut) -> list[Flag]
    palette.py         wrong colour vs colour model
    missed_paint.py    unpainted enclosed areas
    dust.py            stray specks
    line_gaps.py       breaks in lines
    wrong_layer.py     shadow colour on paint layer and vice versa
    frame_order.py     numbering vs timing sheet
    registration.py    frame shift
    flicker.py         colour changing across frames in one cut
    trace_lines.py     leftover coloured trace lines
  fixes/
    dust_remove.py
    fill_missed.py
  report/
    html.py            single-file HTML report with inline images
    json_out.py
    overlay.py         draw flag boxes on thumbnails
  synthetic/
    generate.py        makes clean test cuts
    inject.py          breaks them in known ways, writes ground truth
    truth.py           truth.json model (Truth, TruthError)
    evalset.py         N clean cuts plus broken versions for eval
  eval/
    score.py           precision and recall per check against ground truth
cli.py                 typer app: check, fix, eval, generate, inject
tests/
```

**Stack:** Python 3.11+, numpy, opencv-python-headless, Pillow, scikit-image, pydantic, typer, jinja2, pytest. Nothing else in v0. Later: psd-tools (PSD import), fastapi + uvicorn (local web UI), pyinstaller (Windows build).

**Why Python and not a web app:** the heavy lifting is image maths, and OpenCV and scikit-image are the fastest way to a working checker. The UI can be anything later. Tonight the UI is an HTML file.

---

## 4. The cut folder format (v0)

Our own simple format. Real studio files get converted into this by adapters later, so every check only ever has to understand one format.

```
cut_001/
  cut.json              metadata: cut id, frame size, fps, layers present
  palette.json          the colour model (see below)
  timesheet.csv         which drawing shows on which frame
  line/                 line layer, one PNG per drawing, transparent background, dark lines
    A_0001.png
    A_0002.png
  paint/                flat paint layer, one PNG per drawing, transparent outside the character
    A_0001.png
  shadow/               optional: shadow (かげ) layer
    A_0001.png
  highlight/            optional: highlight (ハイライト) layer
  key/                  optional: key drawings (原画) for reference, same naming
  transparent/          optional: transparent-region masks, one PNG per drawing, same naming (see below)
```

**Delivered frames (optional).** `cut.json` may carry `"delivered"`: a video file or a folder of numbered frame images of the finished cut, relative to the cut folder; only the timing check (7.22) uses it.

**Transparent-region masks (optional).** In anime the cel is transparent in places that line art encloses: the gap between a hair lock and a shoulder, the space between an arm and the body. `cut.json` may carry `"transparent_dir": "transparent"`. The folder then holds a mask per drawing (`A_0001.png`, white where the cel is intentionally transparent, black elsewhere; a drawing without a file has no such region). In real studios this comes from the 色指定 or from a painted reference frame, and an adapter writes it. When present it is authoritative: those pixels are never unpainted paint. The synthetic generator knows which enclosed pockets are background and always writes it.

**Layers that are not checked.** Effect, camera and background layers (特効, エフェクト, effect, fx, 撮影, 撮影処理, BG, 背景) carry no character paint, and checking them as paint only produces false alarms. A layer is known by its name: `cut.json` may carry `"layer_names": {"C": "特効"}` (letter to the studio's name; a layer without one is known by its letter). A layer whose name matches the not-checked list is skipped by every check that reads pixels (paint, line, shadow, highlight); the numbering rules of 7.6 (missing, extra, out-of-order files) still apply to it. The list is `SKIP_LAYER_NAMES` in `config.py` unless `skip_layers` in `cut.json`, or in a `studio_profile.json` beside it, gives the studio's own (an empty list skips nothing). Matching is case-insensitive and full-width letters count as ASCII; an entry of ASCII letters and digits matches a whole word of the name, with optional trailing digits (`BG`, `BG01`, `A_fx2`, not `background`); any other entry matches anywhere in the name. Nothing is skipped silently: every skipped layer is listed in the report under 未検査レイヤー / Not checked with the reason in both languages. The PSD adapter applies the same list to the layers of a PSD (the profile's `skip_layers`): a matching visible layer is not imported, and is written to `cut.json` as `skipped_layers` (name and matching entry) so the report lists it too.

**TGA image sequences.** `animecheck from-tga <folder> --out <cut>` (adapter `io/adapters/tga.py`, Pillow only) converts numbered TGAs (`A0001.tga`, `A_0001.tga`, `A-001.tga`, or `A/0001.tga`) into this format. It reads 8-bit RGB and RGBA, RLE or not, with any origin flag (the image always comes out upright). A TGA is one plane: a `line/`, `paint/`, `shadow/` or `highlight/` folder (or 線, 塗り, 影, ハイライト) names it, otherwise `--kind` (default paint). Drawing numbers are kept, so a gap stays a gap and check 7.6 reports it. A sequence has no timing: the adapter writes one frame per drawing number unless `--timesheet` is given. `palette.json` comes from `--palette` or the source folder. Unsupported (indexed, greyscale, 15/16-bit), truncated or damaged files, mixed sizes, and duplicate drawings are refused with a Japanese and an English message naming the file; nothing is written unless every file is good, and the source is never modified.

**PNG and TIFF image sequences.** `animecheck from-images <folder> --out <cut>` (adapter `io/adapters/image_seq.py`, Pillow only) converts numbered `.png`, `.tif` and `.tiff` files the same way `from-tga` does: the same names (`A0001`, `A_0001`, `A-001`, `A/0001`), the same plane folders (`line`, `paint`, `shadow`, `highlight`, or 線, 塗り, 影, ハイライト; otherwise `--kind`, default paint), the same timesheet rule (one frame per drawing number unless `--timesheet`), the same `palette.json` rule. It reads RGB and RGBA at 8 or 16 bits per channel; 16-bit channels are scaled to 8 (`round(v / 257)`) and the notes say how many files were. A file without alpha is opaque; a line, shadow or highlight plane saved that way is listed in the notes (the paper is not transparent and the adapter never guesses which pixels are paper). Refused with a Japanese and an English message naming the file, nothing written: greyscale, indexed, CMYK and 1-bit images, multi-page TIFFs, empty or damaged files, mixed sizes, two files for one drawing, a name with no layer or number. CLIP STUDIO PAINT `.clip` files are NOT read directly: the format is a proprietary container (chunked file with an embedded SQLite database and compressed tile data) with no public specification, and no sample file was available to build or test a parser against, so a guessed parser would be unverified code on the path of studio deliveries. A `.clip` is exported from CLIP STUDIO as a PNG or TIFF sequence (or a layered PSD, which the PSD adapter reads) and goes through the adapters above.

**Naming:** `<layer letter>_<drawing number 4 digits>.png`. Layer letters A, B, C are standard cel layers in anime (A is usually the main character). One drawing can be shown on several frames (held on 2s or 3s), which is why the timesheet exists.

**palette.json**

```json
{
  "character": "Hero A",
  "parts": [
    {"name": "skin",  "name_ja": "肌",   "normal": [255, 220, 190], "shadow": [230, 180, 150], "highlight": null},
    {"name": "hair",  "name_ja": "髪",   "normal": [40, 40, 60],    "shadow": [20, 20, 35],    "highlight": [90, 90, 120]},
    {"name": "shirt", "name_ja": "シャツ", "normal": [200, 40, 40],  "shadow": [140, 20, 20],   "highlight": null}
  ],
  "line_color": [20, 15, 15],
  "trace_colors": {"red": [255, 0, 0], "blue": [0, 0, 255], "green": [0, 255, 0]},
  "tolerance_delta_e": 2.0,
  "gradients": [["skin", "skin_shadow"], ["hair", "hair_highlight"]]
}
```

`gradients` is optional (default none). Each entry is a pair of colour names between which the studio allows a smooth blend (グラデーション) or airbrush (ブラシ): a part name means its normal colour, `<part>_shadow` and `<part>_highlight` its other colours. A name that is not in the palette is an error. Declared pairs are tolerated a little more by 7.1 and 7.5 (below); a pair that is not declared can still be recognised from its shape.

**Colour variants (色変え).** `palette.json` may hold named variants of the colour model: `"variants": {"night": {"skin": {"normal": [..], "shadow": [..]}, "hair": {"normal": [..]}}, "sunset": {..}}`. Each variant maps a part name to the colours that differ (`normal`, `shadow`, `shadow2`, `highlight`); a part or colour left out is the base palette's. The base palette itself is the variant `default` (the name is reserved). A part name that is not in the palette is an error. `cut.json` says which variant a cut is meant to be painted in: `"variant": "night"`. The loader then resolves that variant into the cut's palette, so every check judges the cut against the colour set it should use (7.1 WRONG_COLOR, 7.5, 7.8, ...). A variant the palette does not have is refused when the cut is loaded, naming the variants it does have. A cut that names no variant is judged against the base palette, and 7.17 does not run. A palette without `variants` and a cut.json without `variant` are written exactly as before.

Normal colours belong on the paint layer. Shadow colours belong on the shadow layer. If a studio paints shadows on the same layer, `cut.json` says `"shadow_on_paint_layer": true` and the wrong-layer check is skipped.

**timesheet.csv**

```
frame,A,B
1,0001,0001
2,0001,0001
3,0002,0001
4,0002,0001
```

Frame number, then one column per layer with the drawing number shown on that frame. Empty cell means that layer is not visible on that frame. This is a simplified version of a real anime timing sheet. Toei's open XDTS digital timesheet format is the real-world target; a parser for it is a day-two task.

**cut.json**

```json
{"cut_id": "001", "width": 1920, "height": 1080, "fps": 24, "layers": ["A", "B"], "shadow_on_paint_layer": false}
```

---

## 5. Synthetic cut generator

We need realistic test data tonight without waiting for a studio. `animecheck generate` draws a simple animated character with code.

**What it draws:** a character made of simple shapes (head circle, hair shape, body, two arms) plus a bouncing ball on layer B. 24 frames, held on 2s (12 drawings for layer A, 8 for layer B). Anti-aliased dark lines about 3 px wide on the line layer. Flat fills from the palette on the paint layer, exact RGB, no anti-aliasing inside (paint in anime is flat). Shadow shapes on the shadow layer using shadow colours. Every drawing shifts slightly so the character "moves."

**Parameters:** seed, frame size (default 1920x1080), number of drawings, line width, whether shadows are on their own layer.

**Output:** a complete valid cut folder plus `truth.json` saying there are zero errors.

**Gradients and airbrush (opt-in).** The preset `gradients` (not part of `hard`, so every existing evalset is unchanged) paints smooth blends between two palette colours on layer A: a linear gradient across the shirt, a radial one on the head, airbrush spots (soft blush on the arms, a glow on the hair) and a small soft glow outside the outline. Region edges stay hard. With `declare_gradients` on (default) the blended pairs are written to `palette.json` as `gradients`; off, the checks must recognise the ramps by their shape. A clean cut with this preset must still produce zero flags at or above 0.6 from every check.

**Smoothed edges (opt-in).** Two more presets, also outside `hard`: `aa_lines` (line edges fade over 3 px instead of 1; the paint under that soft edge carries the blend of line colour into paint colour; the paint's outer edge is soft) and `resized` (the finished cut, every plane and mask, scaled to 0.75x and back with bilinear filtering, so every edge between two colours has a 1 to 2 px blend band). Both must produce zero flags at or above 0.6 on a clean cut, like every other preset.

Use Pillow's ImageDraw for shapes. Draw lines on their own transparent image; draw fills on another. Keep fills strictly inside lines by drawing fills first with the line shape eroded by half the line width, so clean cuts have no missed paint by construction.

**Done when:** `animecheck check` on a clean generated cut produces zero flags at or above the 0.6 display threshold (`REPORT_MIN_CONFIDENCE`). Flags below it (such as the 0.5 transparent-or-missed question of 7.2 and the 0.4 gaps of 7.4) are allowed on clean art and counted separately. This is the most important test in the project. If clean data produces flags, the thresholds are wrong, and inspectors will hate the tool.

---

## 6. Error injector

`animecheck inject ./cut_001 --errors 20 --seed 7 --out ./cut_001_broken` copies a clean cut and breaks it in known ways, writing `truth.json` with every injected error so the evaluator can score the checks.

**Error catalogue (v0):**

| Code | Japanese | What the injector does |
|---|---|---|
| WRONG_COLOR | 色違い | Recolours one part's region on one drawing to an off-palette colour: ΔE 4 to 12 from the original and at least ΔE 4 from every colour in the colour model. Never to another part's palette colour (that is a FLICKER case) |
| MISSED_PAINT | 塗り残し | Erases paint inside an enclosed region (full part or a blob 50 to 2000 px) |
| DUST | ゴミ | Adds 1 to 8 specks, each 2 to 10 px wide (up to about 78 px in area), in a cluster on the line or paint layer, at least 14 px from any existing pixel |
| LINE_GAP | 線切れ | Erases a 3 to 10 px segment of a line, and optionally lets paint leak through |
| WRONG_LAYER | レイヤー違い | Moves a shadow blob onto the paint layer, or paints a normal colour onto the shadow layer |
| FRAME_ORDER | 番号違い | Swaps two drawing numbers, deletes a drawing referenced by the timesheet, or adds an unreferenced drawing |
| REGISTRATION | ズレ | Shifts all layers of one drawing by 3 to 12 px while the timesheet holds the same drawing on neighbouring frames |
| FLICKER | ちらつき | Changes one part's colour on a single held drawing then back, to another part's colour from the colour model (the case the palette check cannot see, since the colour is in the palette) |
| TRACE_LEFT | 色トレス残り | Leaves a red, blue or green trace line segment on the line layer |

**truth.json**

```json
{
  "cut_id": "001",
  "errors": [
    {"code": "WRONG_COLOR", "layer": "A", "drawing": "0005", "bbox": [812, 300, 940, 420], "part": "shirt", "note": "recoloured to hair normal"},
    {"code": "DUST", "layer": "A", "drawing": "0002", "bbox": [1500, 900, 1506, 906]}
  ]
}
```

Optional extra fields, omitted from the JSON when empty: `plane` (line, paint or shadow: where the damage is), `frames` (timesheet frames affected), `drawings` (every drawing involved, e.g. both halves of a swap; `drawing` is the lower number) and `boxes` (one corner-format box per speck for DUST, where `bbox` is their union). The model is `animecheck/synthetic/truth.py`. FRAME_ORDER "swaps two drawing numbers" means the two numbers are exchanged on the timesheet (7.6 rule 7 catches it).

A flag counts as a hit if its code, layer and drawing match and its box overlaps the truth box by at least 30% (`EVAL_MIN_OVERLAP` in `config.py`), or (for frame-level errors like FRAME_ORDER, which have no box) if the drawing matches. Overlap is the intersection area divided by the area of the smaller of the two boxes. Box conventions: `truth.json` boxes are corners `[x0, y0, x1, y1]`; Flag boxes are `(x, y, w, h)`. The scorer converts.

---

## 7. The checks

Every check follows the same shape: take a `Cut`, return a list of `Flag`. A flag has: `code`, `layer`, `drawing`, `frames` (which frames show it), `bbox` (x, y, w, h), `confidence` (0 to 1), `severity` (high, medium, low), `message_ja`, `message_en`, `expected` (what it should be), `found` (what it is).

Confidence and severity rules: high severity means "this would come back as a retake" (wrong colour, missed paint over 200 px, frame order, registration). Medium: dust, gaps, wrong layer. Low: possible flicker, tiny missed paint. Only flags with confidence ≥ 0.6 appear in the default report; everything else goes to a "low confidence" section the user can expand.

### 7.1 Palette check (色違い)

Goal: every painted pixel region uses a colour from the colour model.

Method:

1. Load the paint layer. Take only pixels with alpha above 250 (fully opaque), then erode the opaque mask by 2 px so anti-aliased edges are ignored.
2. Find connected regions of identical RGB (exact match, since flat paint is exact).
3. For each region larger than 20 px, compute ΔE (CIEDE2000, scikit-image `deltaE_ciede2000`) between the region colour and every colour in the palette (normal, shadow and highlight of every part), on any layer. This check only asks "is this colour in the colour model?". Which layer a colour belongs on is 7.5's job. WRONG_COLOR therefore means off-palette only; a region painted with another part's palette colour passes here and is caught across drawings by 7.8.
4. If the smallest ΔE is below `tolerance_delta_e` (2.0): fine. Between 2 and 6: flag, confidence 0.7, message "near [part] but off by ΔE x". Above 6: flag, confidence 0.95, and the message names the nearest palette colour.

False alarm guards: ignore regions under 20 px (that's dust's job), ignore pixels within 2 px of a line, ignore semi-transparent pixels.

**Gradients and airbrush.** Smooth blends are not wrong colours. A region that fails step 4 is skipped when both hold: (a) its colour lies on the straight blend between two palette colours, strictly between the ends, within one tolerance of the blend for any pair of palette colours, within 1.5 tolerances for a pair declared in `gradients`; and (b) it is a smooth band: of the paint it touches (opaque, outside the line margin) that has another colour, at least half differs from it by ΔE 2.5 or less, and at least 4 px touch. A hard-edged flat colour fails (b) (its neighbours are ΔE 4 or more away, or it touches no paint at all) and is flagged as before; so is a blend towards a colour that is not in the palette (fails a); so is a hard patch inside a gradient, while the gradient bands around it stay unflagged because most of what they touch is still smooth. Thresholds: `PALETTE_RAMP_*` in `config.py`.

**Soft edges.** Anti-aliased lines and resized cels leave a band 1 to 3 px wide where a line's colour, or a neighbouring paint's colour, blends into the paint. A region that fails step 4 is also skipped when it is at most 3 px wide (`PALETTE_EDGE_BAND_MAX_PX`) and its colour lies within 1.5 tolerances of the straight blend between two colours found within 3 px of it (the line margin does not hide them: the colour it blends into may lie across the line), or between one such colour and `line_color`. A flat region wider than 3 px, or any colour off every blend, is flagged as before. 7.8 does not judge such a band either (it is not a part).

### 7.2 Missed paint check (塗り残し)

Goal: find enclosed areas inside the lines that have no paint.

Method:

1. Line mask = line layer alpha above 128.
2. **(a) Areas enclosed with no closing.** Invert the raw line mask and label connected regions. Any region touching the image border is "outside." Everything else is an enclosed area. Inside every enclosed area, find the pixels that are transparent on the paint layer AND on the shadow layer AND on the highlight layer. Erode that unpainted mask by 1 px (so slivers along line edges vanish), label connected blobs, and keep blobs of at least 30 px. Flag each as MISSED_PAINT with the bbox of the blob (grown back by the 1 px). There is no minimum fraction of the area: a blob inside a larger painted area counts. Confidence 0.95 if the blob is the whole enclosed area, 0.75 if it is part of one.
3. **(b) Areas enclosed only after the closing.** Close the line mask with a 5 px kernel, so a gap of up to 4 px does not make the inside of a figure read as outside, and label again. An area that is enclosed now but whose pixels belong to a region touching the border in the raw mask is enclosed only by the closing. It is either a real small gap in the line (a retake) or a narrow slit between two strokes (real characters have them, for example between an arm and the body, and they are background). Run the 7.4 detector on the line layer. Unpainted blobs (same rule as step 2) in such an area are flagged MISSED_PAINT with confidence 0.7 only if the detector found a line break within 5 px of the area's boundary. Otherwise the area is background and is skipped. Never auto-filled by Section 8, since 0.7 is below its threshold.
4. Severity: high if the blob is over 200 px, low if under.
5. **Transparent regions.** If the cut has a transparent-region mask for the drawing, its pixels count as covered: they are never reported. Without masks (the cut declares none) the check cannot know whether an unpainted pocket is a hole or a background opening, so it judges by what borders it. When the cut declares masks they are authoritative and this step does not apply: every unpainted blob outside them keeps the confidence of steps 2 and 3. The border test: collect the palette parts of the paint within 9 px of the blob (across the line), counting a part only if it makes up at least 20% of that paint. Exactly one part (a hole inside a shirt): MISSED_PAINT, confidence 0.95. Two or more different parts (a pocket between hair and shoulder, which is normally background showing through): confidence 0.5, below the display threshold, with the message 要確認: 背景の抜きか塗り残し (check: background opening or missed paint). No part found (nothing painted around): the confidences of steps 2 and 3 stand. Blobs from step 3 keep 0.7.

False alarm guards: skip areas the palette marks as intentionally unpainted (future: `"transparent_parts"` in cut.json, e.g., glass). Skip blobs smaller than 30 px after erosion. A narrow slit with no line break is never flagged.

**Soft edges.** On anti-aliased or resized art two strokes that nearly meet can have their soft edges grow together, closing a thin gap of background that plain art leaves open. An area enclosed with no closing (a) whose unpainted blob is a thin sliver (no point further than 3 px from the blob's edge, `MISSED_SOFT_SLIVER_MAX_HALF_WIDTH_PX`) and whose surrounding line edge is a ramp (at least 40% of the line pixels within 2 px have alpha other than a plain fringe's 128 ±16 and below 240) is not reported. Plain, hard-edged art never has that ramp, so a thin real sliver there is flagged as before. A wider blob is flagged on soft art too.

Step 13 addition to 7.2: an unpainted blob that is found at the same place (boxes overlapping by half of the smaller one) on at least two OTHER drawings of the layer is how the cel is drawn (an opening between arm and body), not one drawing's slip: its confidence is lowered to the pocket value 0.5. Not applied to a cut that declares transparent regions. One drawing's missed fill is unaffected.

### 7.3 Dust check (ゴミ)

Goal: stray specks that shouldn't be there.

Method:

1. On the line layer: connected components of the alpha mask. Any component with area from 4 px (a 2 x 2 mark; smaller ones are the aliased edge of thin line art) to under 100 px and no side longer than 12 px, whose distance to the nearest component larger than 100 px is more than 12 px, is dust. Confidence 0.9. (The distance was 6 px until Step 13: marks within 12 px of real line art are fragments of broken thin lines, tips and eyelashes. Every injected speck on `evalset50_v8` is at least 14.7 px from a line, so none is lost.)
2. On the paint layer: opaque components with area under 100 px and no side longer than 12 px that are not inside any enclosed area from 7.2. Confidence 0.85.
3. Severity medium.
4. Soft marks are not dust: a speck whose pixels (looked at 4 px around it, alpha above 16) are mostly partly transparent (alpha below 240, at least half of them) is airbrush or a glow with a fading edge, not a speck. A hard-edged speck, whatever lies under it, is still dust. `DUST_SOFT_*` in `config.py`.

5. Frame size: the paint-layer limits in step 2 (area 100, side 12) are for 1080p art. For frames 540 to 1079 lines tall they are multiplied by height / 1080 (the area limit by its square), because a small painted detail such as a hair highlight shrinks with the frame (136 px at 1080p, 73 at 720p, 34 at 540p). They never grow above 1080p, and under 540 lines (test images) they are left as they are. The line-layer limits (step 1) do not change with size. `DUST_REFERENCE_HEIGHT_PX` and `DUST_MIN_HEIGHT_PX` in `config.py`.

Soft edges: the fringe of an anti-aliased or resized line is partial alpha below the line threshold and never forms a speck on its own; a soft mark is handled by step 4.

Guards: don't flag anything within 12 px of a real line (6 px under 540 lines tall, and scaled with the frame height from 540 to 1080: item 5), since real line art has small intentional marks (eye highlights, eyelashes). The 12 px side limit keeps an isolated thin strand (a hair strand can be under 100 px in area) from being called dust. Tune on the synthetic clean cut until it produces zero dust flags. (The area limit was 12 px; it was raised to 100 because injected specks reach about 78 px.)

### 7.4 Line gap check (線切れ)

Goal: breaks in a line that should be continuous.

Method:

1. Skeletonize the line mask (scikit-image `skeletonize`).
2. Endpoints = skeleton pixels with exactly one skeleton neighbour.
3. For each endpoint, look for another endpoint within 3 to 10 px, in roughly the continuing direction (angle within 45 degrees of the line's direction at that endpoint, estimated from the last 5 skeleton pixels). If found: flag LINE_GAP with bbox around both, confidence 0.8.
4. Also: if closing the mask with a 5 px kernel merges two enclosed areas that were separate with a 1 px kernel, there's a gap between them; flag at the location of the difference, confidence 0.7.

Guards: intentional open lines exist (hair strands, motion lines). Only flag when the gap is small relative to the surrounding line and the two ends point at each other. Expect this check to need the most tuning. It is allowed to be imperfect in v0.

5. **Paint consequence.** A tapered hair tip that stops 3 to 7 px short of a body line is normal drawing, and a break only matters when the paint shows it. Look at the paint layer around the gap, with a small disc (1.5 px radius) at the middle of the two stroke ends and a ring from 2 to 7 px beyond half the gap size. The gap scores 0.9 when the paint has a consequence: (a) paint leaks: the ring holds two or more different paint values (5 px or more each, transparent counts as one) while the disc holds just one, and that value runs at least 12 px across the line on one side (a leak happens in a real region, not in a hair-thin sliver of paint); or (b) an unpainted region results: at least 30% of the disc is unpainted while at most 10% of the ring is. A gap whose paint is correct on both sides is judged by its ends (step 6).
6. **Blunt ends.** Measure each end's line width over its last 3 skeleton pixels against the width 6 to 12 pixels back (distance transform of the line mask). A ratio of 0.8 or more is blunt (a line cut cleanly: width kept right up to the end); less is tapering (a drawn tip). Two ends that are both blunt and collinear (each within 0.5 px of the line through the other) score 0.75: a display-level flag with no paint consequence, one line cut in two. Anything else, tapering ends or ends side by side, scores 0.4, below the display threshold. The 0.5 px limit comes from the evalset: injected gaps lie at 0 to 1 px, but the nearest look-alike in clean art, a strand edge cut by a tip opening, sits at 0.7. A looser limit finds more injected gaps and flags that clean cut. A cut with no paint layer for the drawing is judged on the line alone and keeps its confidence.

7. **Soft bridge.** A candidate whose two ends are joined by line alpha that never drops below 40 along the straight line between them (`LINE_GAP_SOFT_MIN_ALPHA`) is a soft edge that fell under the 128 line threshold (anti-aliased or resized art), not a break, and is not reported (nor used by 7.2). A real break is clear (alpha 0) in its middle.

Step 13 additions to 7.4 step 5 (paint consequence): (a) paint pixels of the palette's line colour are the line baked into a flattened paint layer, so they are left out of the disc and the ring (they are not a second paint value); (b) for a pair of facing stroke ends, a leak also needs different paint on the two sides of the line, read 4 px off the line at each end and in the middle; the same paint everywhere is a decorative stroke inside one region and a colour edge nearby is not a leak. (b) is not applied to a gap sealed between two enclosed areas.

### 7.5 Wrong layer check (レイヤー違い)

Goal: shadow colours on the paint layer, normal colours on the shadow layer.

Method: reuse 7.1's regions. This is the only check that judges which layer a colour sits on. On the paint layer, any region matching a shadow colour (ΔE under 2) is WRONG_LAYER, confidence 0.9. On the shadow layer, any region matching a normal colour is WRONG_LAYER, confidence 0.9. Skipped entirely when `shadow_on_paint_layer` is true. The end band of a gradient or airbrush ramp (7.1) is not a wrong layer: a region that lies on a blend between two palette colours (ends included) and is a smooth band (7.1 (b)) is skipped; a hard-edged shadow-coloured patch is still flagged.

### 7.6 Frame order check (番号違い)

Goal: the drawings on disk match the timing sheet.

Method:

1. Parse the timesheet. For every layer, collect the set of drawing numbers referenced.
2. Drawing referenced but file missing: FRAME_ORDER, high, confidence 1.0, "A_0007 referenced on frames 13 to 14 but not found."
3. File present but never referenced: FRAME_ORDER, medium, confidence 0.9, "A_0013 exists but is not on the sheet."
4. Numbering gaps (0005 then 0007 with no 0006 anywhere): low, confidence 0.6, since some studios skip numbers on purpose.
5. Duplicate files for one number (e.g., A_0005.png and A_0005 (1).png): high, 1.0.
6. Visual duplicate: two different drawing numbers whose line layers are pixel-identical: medium, 0.8, "A_0004 and A_0005 are identical, possible wrong export."
7. Not ascending in sheet order: walking the frames in order and ignoring holds (the same drawing on consecutive frames), a drawing number lower than the one before it is flagged on the lower drawing and its frames: low, confidence 0.6, "A_0004 follows A_0005 on frames 9 to 10: numbers are not ascending in sheet order." This is how a swapped pair shows up. It is deliberately weak: a looped cycle (1 2 3 1 2 3) also goes down, and the message says to ignore it for loops.

### 7.7 Registration check (ズレ)

Goal: a drawing shifted relative to where it should be.

Real animation moves, so a drawing is never judged by how far it moved. It is judged by whether it sits where its neighbours say it should: the jump-and-jump-back rule.

Method:

1. Take the drawings that are on the timesheet and have a line file, in drawing-number order (motion belongs to the drawings; a swapped sheet is 7.6's finding). Between each consecutive pair compute the shift of the figure with `cv2.phaseCorrelate` on the blurred line alpha (Gaussian sigma 2 px, Hanning window). Peaks weaker than 0.2 count as "no estimate" and the layer is skipped. Add the shifts up to get a position for every drawing. Fewer than five drawings: not judged.
2. For each drawing compute the residual: its position minus the cubic through the four nearest other drawings (by drawing number, so a missing drawing is only a longer step), evaluated at that drawing. Smooth motion, acceleration and direction reversals fit a cubic and leave almost nothing. A shift s at one drawing leaves s at that drawing and about -2s/3 at each neighbour.
3. A drawing is flagged REGISTRATION, confidence 0.85, severity high, when all hold: its jump is 3 px or more; the residuals around it (within two drawings) are almost entirely that one jump and its echo (at least 85% of their energy, fit by least squares to the pattern the cubic's own weights predict); the drawing before and the drawing after both jump back against it by at least half its size; and no neighbour fits the pattern better. A move that stays (a step in position) echoes only about a third on one side and is not flagged.
4. Guards: only drawings with two neighbours on each side are judged (the first two and the last two serve only as the neighbours that must jump back, since a one-sided cubic cannot tell the shifted drawing from its neighbour). Each axis is judged only if its own motion is smooth (lower quartile of its residuals at most 6 px): a bouncing ball moves smoothly in x and kinks in y, so only x is used for it.
5. Not built in v0: the 15%-of-frame-width rule (confidence 0.6; real animation moves, so it is mostly noise) and a static-layer shift rule. Later (real files): peg-hole detection for scanned drawings, which makes this exact.

v0 on the synthetic evalset: no flags on clean cuts and no false alarms on the broken ones, at a recall of about 0.3. The injector's 3 to 12 px shifts are far below the old 15% rule, and shifts on the first and last drawings or on a bouncing ball's y axis cannot be seen at all, so REGISTRATION stays best effort (Section 10).

### 7.8 Flicker check (ちらつき)

Goal: a part's colour changes for one or two frames and changes back.

Method:

1. For each drawing in sheet order, get the palette regions from 7.1 with their part label and centroid.
2. Match regions across consecutive drawings (sheet order, holds collapsed) by overlap: move the earlier drawing's regions by the figure's shift between the two drawings (the phase-correlation estimate from 7.7, rounded to whole pixels), then take mutual-best matches with IoU above 0.5. If no shift can be estimated, use zero shift: the part is then simply not judged, never flagged.
3. If a matched region's part label goes X, Y, X across three consecutive drawings: FLICKER, confidence 0.85, high severity. If it goes X then Y and stays Y: low confidence 0.5, "colour changed and stayed, possibly intentional."

### 7.9 Trace line check (色トレス残り)

Goal: coloured trace lines (red, blue, green used as guides for shadow and highlight boundaries) that should have been converted or removed.

Method: on the line layer, pixels whose colour is within ΔE 10 of a palette `trace_colors` entry. Connected components over 15 px: TRACE_LEFT, confidence 0.9, medium. If the palette lists intentional coloured lines (some studios keep coloured outlines, 色トレス線), those colours are excluded.

---

### 7.10 Semi-transparent paint check (半透明の塗り)
Paint that should be solid but is partly transparent over a patch (a brush left at half opacity, a fill at 50%). Reads the paint layer's alpha: pixels with alpha between 16 and 240 that lie more than 3 px from fully transparent ones, in a connected patch of at least 60 px (at 1080 p; smaller frames scale it down) whose alpha is **flat** (standard deviation at most 6). A soft rim touches clear paper and an airbrush ramp or glow varies, so neither counts. Confidence 0.85, severity high. Injection: a disc inside solid paint set to 50% alpha.

### 7.11 Alpha hole check (透け・はみ出し)
(a) **Pinhole:** a see-through speck of 3 to 29 px (below MISSED_PAINT's 30 px blob), enclosed by solid paint (95% of its ring at alpha 200 or more), with no line near it and nothing over it on the shadow, highlight or declared-transparent layers. (b) **Island:** a solid paint blob of at least 400 px (1080 p) whose every pixel is more than 8 px from any line: paint in the empty space around the figure. Paint that continues out of a normal cell is joined to that cell and has a line near it, so it is never an island (outlines are often open on purpose). Smaller specks are DUST's, bigger unpainted areas inside a cell are MISSED_PAINT's. Confidence 0.85 (pinhole), 0.8 (island). Injection: a 2 px disc in solid paint; a 24 px disc far from everything.

### 7.12 Line colour check (線の色違い)
The line layer uses a colour the palette does not allow. Allowed: `line_color`, every colour in the new optional palette key `line_colors` (the coloured lines a studio uses for hair, skin, cloth: 色トレス in the sense of coloured outlines), and, for this check only, the `trace_colors` (a leftover guide line is 7.9's). A solid line pixel (alpha 128 or more) whose colour is 8 or more ΔE (CIEDE2000) from every allowed colour, in a patch of 12 px or more, is flagged, 0.85, high. A palette with no `line_colors` is judged against `line_color` alone; converters (TLV) and the production generator declare the colours they use. A layer with more than 4000 distinct line colours (a scan) is not judged. Injection: 12 px of line recoloured violet.

### 7.13 Canvas spec check (規格違い)
Each drawing file's PNG header gives its size and bit depth, its pHYs chunk its dpi. The expected size is `cut.json`'s, or `studio_profile.json` `canvas.width / height`; `canvas.bit_depth` and `canvas.dpi` are checked only when the profile gives them (a file with no dpi tag against a dpi requirement is a mismatch; 0.5 dpi tolerance). One flag per drawing, 0.95, high, naming every difference. A file whose size differs from the canvas is cropped or padded with transparency by the shared loader so the other checks keep running. Injection: a paint file 8 px too narrow; a line file without its dpi tag.

### 7.14 Naming check (命名規則違反)
Only when the cut has a `studio_profile.json` (no studio rules, nothing to break). Drawing file names (without .png) in the plane folders must match `naming.file_pattern` (default `^[A-Za-z]_\d{4}$`, the v0 name), and each layer's studio name (`cut.json` `layer_names`, else the letter) must match `naming.layer_pattern` when given. 0.9, medium. Injection: a stray `A_0001_copy.png`; a layer renamed against the pattern.

### 7.15 Layer count check (レイヤー数の不一致)
Layers of `cut.json` against the timesheet's columns and the drawing files: a layer with files and no column; a column with no files at all; files for a letter the cut does not list. 0.9, high. A single missing drawing is 7.6's. Injection: a column removed from the sheet; a layer `Z` on the sheet with no files.

### 7.16 Shape jump check (影・ハイライトの形飛び)
Goal: a shadow (影, 影2) or highlight (ハイライト) that changes shape, jumps to another place or vanishes in one drawing while the line art of that drawing has barely moved, and is the same again in the drawing before and the drawing after.

Method (per layer, per plane among `shadow`, `shadow2`, `highlight`; drawings in sheet order with holds collapsed, only drawings that have both a line file and that plane's file; three or more are needed):

1. For each drawing n with a drawing p before it and q after it, **line art must be steady.** Estimate the figure's shift p to n and n to q with 7.7's phase-correlation estimate. The triplet is judged only when both shifts are at most 4 px (scaled with frame height from 1080) and, after moving the neighbour by its shift, at least 85% of the line pixels of the smaller drawing lie within 3 px of the other's line, in both pairs. A figure that moves, or a line that is redrawn, makes the triplet not judged: never flagged. The shift cannot be estimated: not judged.
2. Move the plane masks (alpha above 128) of p and of q onto n by those shifts: P, Q; N is n's own mask. Let r be the tolerance, 6 px at 1080 (scaled), which covers a shadow that follows the drawing's ordinary motion.
3. **Extra**: pixels of N farther than r from P or Q (N minus the r-dilation of P union Q). **Missing**: pixels deep inside both neighbours (the r-erosion of P intersect Q) that the r-dilation of N does not reach. Components of at least 150 px at 1080 (area scaled with the square of the height ratio) are candidates.
4. **The neighbours must agree there**: inside the candidate's window (its box grown by 10 r) the IoU of P and Q must be at least 0.85. If a shadow moves from drawing to drawing, P and Q differ and nothing is flagged.
5. Confidence **0.5** (the low-confidence list, severity low, 確認推奨): a shape change like this is also what a deliberate in-between looks like. Raised to **0.7** (medium) when the evidence is strong: both shifts at most 3 px (at 1080), line coverage at least 90%, window agreement at least 95% and the candidate at least three times the minimum area. Never above 0.7.
6. First and last drawings, and drawings whose neighbour lacks the plane, are not judged (one-sided evidence cannot tell the odd drawing from its neighbour). A run of two odd drawings is not flagged (n-1 and n+1 would disagree).

Injection (`synthetic/inject_shape.py`, own module so older eval sets stay byte-identical): in a drawing with both neighbours, the plane file only is changed: the mask is moved by 14 to 30 px, or one blob is removed, or a blob of 40 to 60 px is grown over a clean area; the line and paint files are untouched. Truth box is the changed area.

### 7.17 Wrong colour variant check (色変え違い)

Goal: a drawing painted in another variant's colours than the cut's own.

Method (only for a cut that names a `variant` of a palette that has variants):

1. Take the flat paint regions of every drawing as in 7.1 step 1 and 2, on the paint, shadow, shadow2 and highlight planes.
2. A region's colour is *the cut's own* when it is within the tolerance (ΔE under `tolerance_delta_e`) of a colour of the cut's variant, and *another variant's* when it is within the tolerance of a colour of that variant. Only colours that tell the two apart count: a colour of variant V that is at least `VARIANT_SEPARATION_DELTA_E` (6) from every colour of the cut's own variant (and the reverse). A colour the two variants share, or that is nearer than that, says nothing and is left out.
3. For each other variant V, the share is the painted area in V-only colours divided by the area in V-only plus own-only colours. A drawing is painted in V when the share is at least `VARIANT_MIN_SHARE` (0.6) and the V-only area is at least `VARIANT_MIN_AREA_FRACTION` of the frame (0.02%, never under 30 px). The variant with the most V-only area wins.
4. Flag WRONG_VARIANT, high severity. Drawings of one layer painted in the same wrong variant are one flag (a cut painted in the wrong set is one finding, not one per drawing): `drawing` is the first of them, `frames` are all their frames, `bbox` is None; a single drawing gets the box around its V-only regions. Confidence 0.9 when the share is at least 0.9 (every drawing of the flag), else 0.75.
5. 7.1 does not repeat the finding: in a drawing judged painted in V, regions in V-only colours are not reported as WRONG_COLOR. Anything else in that drawing, and every drawing not judged wrong, is judged as before. A few regions in another variant's colour (share under 0.6) are ordinary WRONG_COLOR; so is a colour that exists in no variant.

False alarm guards: a cut with no declared variant is not judged; shared colours are ignored; the check only reads pixels.

### 7.18 Reused cel check (兼用)

Goal: a cel shared with another cut is the same picture as the original.

`cut.json` lists the cels this cut takes from another cut: `"reused": [{"layer": "B", "drawing": "0003", "source": "../cut_002", "source_layer": "B", "source_drawing": "0007", "tolerance": 6}]`. `source` is the folder of the original cut (relative to this cut's folder, or absolute); `source_layer` and `source_drawing` default to `layer` and `drawing`; `tolerance` (levels of 255, default `COMPARE_PIXEL_TOLERANCE` = 6) is optional. A layer that is not a layer of the cut is refused when the cut is loaded. The original is only read.

Method, for every declared cel (skipped for a not-checked layer, SPEC 4; skipped when this cut has no file for the drawing, since 7.6 reports that):

1. The original must be a readable cut folder that has the drawing; if not, one flag at `REUSE_UNVERIFIED_CONFIDENCE` (0.5, below the display line) says it cannot be verified. A different canvas size is one flag, 0.95.
2. For each plane (line, paint, shadow, shadow2, highlight): present on both sides, the two images are compared pixel for pixel. A pixel differs when its alpha differs by more than the tolerance, or, where either pixel is visible (alpha over 16), a colour channel does. Differing pixels within `COMPARE_MERGE_PX` (3) of each other are one change, measured by its raw differing pixels. Present on one side only: a flag 0.9 unless that file is blank. Files of different size: a flag 0.95.
3. Each change is flagged REUSE_MISMATCH, high severity, with its box and the plane named: 0.9 from `COMPARE_STRONG_AREA_PX` (20) differing pixels, 0.7 from `COMPARE_MIN_AREA_PX` (4), else 0.4 (below the display line: a few pixels are as likely noise from a re-export). At most `COMPARE_MAX_FLAGS_PER_PLANE` (8) changes per plane.

### 7.19 Held frame check (止め)

Goal: nothing changes inside a hold the timesheet declares.

`cut.json` lists the holds: `"holds": [{"layer": "A", "start": 5, "end": 12}]`, frames inclusive; with no `layer` the hold is on every checked layer. A start under 1, an end before the start, or a layer that is not a layer of the cut is refused when the cut is loaded. Real timesheets (XDTS) do not keep hold marks (7.6 and the XDTS adapter collapse them into repeated drawing numbers), so a studio's holds are written into `cut.json` by whoever converts the cut; the check never infers a hold.

Method, per layer of a hold, on the frames of the sheet that lie in it (fewer than two, or no cel at all: nothing to judge):

1. The drawing on the first frame is the reference. A cel that is shown on some frames of the hold and empty on others is a change: one flag, 0.9, `bbox` None, on the frames that differ from the first.
2. Every other drawing number in the hold is compared with the reference plane by plane exactly as in 7.18 (same tolerance, merge, confidences, one-sided plane 0.9). A different number with the same pixels is not a change. A drawing held under one number all the way cannot change.
3. HOLD_BROKEN, high severity, on the drawing that differs, with the frames it is on inside the hold.

### 7.20 Off-model check (作画崩れ)

Goal: a character's shape goes wrong in one drawing while the rest of the drawing matches its neighbours. Judged like 7.16, on the character's outline (paint alpha above 128 together with the line art) instead of a shadow.

Method (per layer; drawings in sheet order, holds collapsed, only drawings that have both a line and a paint file; three or more are needed):

1. For drawing n with p before and q after, the figure must be steady: the shifts p to n and n to q (7.7's estimate) are at most `OFF_MAX_SHIFT_PX` (4, scaled with frame height from 1080) and at least `OFF_LINE_COVERAGE` (0.7) of the line pixels of the smaller drawing lie within 3 px of the other's, in both pairs. Otherwise not judged, never flagged.
2. Move p's and q's outlines onto n. **Extra**: n's outline farther than `OFF_TOLERANCE_PX` (5) from both; **missing**: deep inside both neighbours (eroded by the tolerance) and not within the tolerance of n. Components of at least `OFF_MIN_AREA_PX` (400, scaled with the square of the height ratio) are candidates.
3. The neighbours must agree there: IoU of p's and q's outlines in the candidate's window (box grown by 10 tolerances) at least 0.85.
4. The line art must have changed there (in the patch's box grown by `OFF_LINE_WINDOW_GROW` = 3 tolerances, at least `OFF_LINE_CHANGE_SHARE` = 0.25 of n's line pixels, or of the neighbours', are more than 3 px from the other's) and must match outside the windows of all the patches of the drawing (at least `OFF_OUTSIDE_COVERAGE_MIN` = 0.9 of n's line pixels outside them lie within 3 px of the neighbours'). A change of the paint with the line unchanged is not an off-model drawing: the other checks see it.
5. Confidence is `OFF_CONFIDENCE` **0.45** (low-confidence list, severity low, 確認推奨): an odd drawing between two like ones is also what an intended pose, a blink or a smear looks like. Raised to `OFF_STRONG_CONFIDENCE` **0.65** (medium) only when the evidence is strong: both shifts at most 3 px (1080), the line art outside the window matches to 0.97, the neighbours agree to 0.95, the patch is at least 1.5 times the minimum area, and the pose is held: the two drawings before n and the two after it all agree with each other in the window to 0.95 (a motion passing through the place cannot satisfy this). Never above 0.65.
6. First and last drawings, a run of two odd drawings, and neighbours that disagree are not judged.

### 7.21 Hard materials (背景動画, 3DCG, 質感のあるセル, 群衆)

Goal: do not call a layer a bad cel when it is not a cel. The checks assume flat, exact paint inside line art painted from the colour model; a real delivery also holds background animation (背景動画), 3D CG, textured paint and crowd scenes.

`load_cut` judges every cel layer that is not already on the not-checked list (Section 4), from one or two of its paint drawings (plus one line drawing for a crowd), on a copy decimated by two (`animecheck/materials.py`, thresholds `MATERIAL_*` and `CROWD_*` in `config.py`). Measurements: opaque coverage of the frame, the share of opaque pixels equal to all four neighbours (flat share), the distinct colours, the share of pixels within 24 levels of a colour of the colour model (palette-near), and the mean small step between neighbours (roughness: grain is several levels, a smooth ramp about one).

1. **background** (背景動画): palette-near under 0.30 and the layer opaquely covers at least 0.6 of the frame. **Not checked.**
2. **cg** (3DCG): palette-near under 0.30, flat share under 0.5 and at least 200 distinct colours: shaded, not flat. **Not checked.** A cel painted wholly in wrong colours is flat, stays a cel, and is the colour check's to flag.
3. **textured**: flat share under 0.15, palette-near at least 0.6 and roughness at least 3: the colour model's colours with grain on them (a smooth gradient has no grain). Noted in `Cut.materials`; still checked as a cel.
4. **crowd**: at least 20 separate pieces of line art of figure size (under 0.35 of the frame height, over 60 decimated px). Noted; still checked as a cel.
5. Both drawings judged must agree, or the layer is a cel. A doubtful layer is a cel (precision over recall: skipping a real cel hides its mistakes). `cut.json` `"detect_materials": false` turns the judgement off.
6. A background or CG layer is added to the cut's not-checked layers with source `auto` and a reason in both languages, so the report lists it under 未検査レイヤー (Section 9); nothing is skipped silently. Every check that reads pixels skips it (Section 4); 7.6 still reads its numbering, but asks only that a drawing has some picture file: such a layer has no line art.
7. Textured and crowd layers are only noted because the existing checks already stay silent on them at the display line: the synthetic textured preset raises 1 to 3 LINE_GAP flags at 0.4 and the crowd preset none (KNOWN_LIMITS.md). Lowering their confidence on a guess would only cost recall.

Synthetic presets (`generate --preset`, opt-in, so every older eval set is byte-identical; each must give zero flags at 0.6 or above on a clean cut): `textured` (grain on the flat paint, uneven pencil alpha and speckle on the line art), `bg_animation` (layer D: a full-frame painterly picture that pans on every drawing, paint only), `crowd` (layer A is 72 small characters in a grid, drawn by the ordinary character builder in small cells), `cg_mixed` (layer F: shaded sphere and cylinder, anti-aliased, no outline). `synthetic/materials.py`.

### 7.22 Timing mismatch (タイミング違い)

Each drawing's duration on the timesheet against the delivered frames. **Needs the delivered frames:** `cut.json` may carry `"delivered": "<path>"`, relative to the cut folder: a video file (mp4, mov; H.264 or MPEG-4) or a folder of numbered frame images (PNG, TIFF, TGA, JPEG, BMP; sorted by the last number in the name; frame 1 of the delivery is the first frame of the timesheet). A cut with no `delivered` is not checked; a `delivered` path that does not exist is refused by the loader. (This is an optional addition to the cut format, Section 4; nothing else changes.) The delivered frames are only read.

What is compared is *when the picture changes*, not what it looks like. Each delivered frame becomes a 96x54 grey thumbnail; the mean absolute difference to the frame before is `d`. `d < TIMING_SAME_MAD` (0.4) is the same picture (a drawing held), `d >= TIMING_CHANGE_MAD` (1.0) a change, between the two neither. The sheet's changes are the frames at which a drawing of any checked layer (not the effect and background layers) differs from the frame before; a sheet change counts as **required** only when the cut's own rendering of the two frames differs by at least `TIMING_CHANGE_MAD` (a drawing change too small to see is not demanded of the delivery).

1. **Not judgeable:** fewer than `TIMING_MIN_SAME_SHARE` (0.15) of the delivered frame pairs are the same picture (the delivery moves all the time, a camera move): no change flags.
2. **Matching.** Required sheet changes are taken in order; each looks for an unused delivered change within `TIMING_MATCH_TOLERANCE` (2; 1 when two sheet changes are two frames apart or less) frames of `s + offset`, nearest first. A match at another distance than the running offset is a **shifted** change (the drawing before it lasts longer or shorter than the sheet says), reported at the sheet frame with the drawing, its duration on the sheet and in the delivery, and the offset then continues from there: a frame added or dropped earlier is reported once, not at every later boundary. No match is a **missing** change. A delivered change that no required or small sheet change explains is an **extra** change.
3. **Frame count:** the delivery has more or fewer frames than the timesheet: one flag for the whole cut (no frame, no box).
4. **Unreadable delivered frames** (a bad image, a video that cannot be opened): one flag saying so; never skipped silently.

Confidence: shifted 0.8 (`TIMING_CONFIDENCE`, severity medium), missing or extra 0.75, frame count 0.85 (high), unreadable 0.9 (high). Flags have no box. Not detected, by design: a timing difference in a delivery that moves all the time; a drawing change too small to see.

## 8. Fixes (v0: two only)

`animecheck fix ./cut --out ./cut_fixed` applies only deterministic fixes and writes `fixes.json` listing every change. Originals untouched.

1. **Dust removal:** delete components flagged by 7.3 with confidence ≥ 0.9. Set alpha to 0.
2. **Fill missed paint:** for a MISSED_PAINT region fully enclosed by lines and bordered on all sides by exactly one palette colour, fill it with that colour. If the border touches two colours, do not fix, leave the flag. Confidence requirement 0.95.

No other fixes in v0. Not line gaps, not recolouring, not shifting frames. Those need a human.

---

## 9. The report

**report.html**, single file, works offline, inline base64 thumbnails. Sections:

1. Header: cut id, frames, drawings, time taken, AnimeCheck version, date. Language toggle JA/EN (JA default).
2. Summary: count of flags by code and severity. One line in words: "12 problems found: 3 high, 7 medium, 2 low. Estimated fix time: 25 minutes." (Fix time estimate: 5 min per high, 2 per medium, 1 per low. Rough, labelled as rough.)
3. Flag list, sorted by severity then frame. Each row: thumbnail with a magenta box around the problem, code in Japanese, drawing and frames, what was found, what was expected, confidence as a word (確実 / おそらく / 要確認).
4. Click a row: full-size frame with the overlay.
5. Low-confidence section, collapsed by default.
6. **未検査レイヤー / Not checked**, only when something was skipped: each skipped layer with the reason, in both languages (Section 4). Nothing is silently ignored.
7. Footer: "AnimeCheck checks, it never draws. 検査のみ、描画はしません。"

**report.json**: the same flags as structured data, for the future web UI and for integrations.

Keep the HTML plain and fast: one Jinja2 template, no JavaScript framework, a few hundred lines of CSS at most. It must open instantly on a cheap Windows laptop.

---

## 10. Evaluation harness

`animecheck eval --dir ./synthetic` runs `check` on every `*_broken` folder, compares to `truth.json`, prints a table:

```
code          injected  found  missed  false_alarms  precision  recall
WRONG_COLOR   40        39     1       1             0.98       0.98
MISSED_PAINT  35        33     2       3             0.92       0.94
DUST          60        55     5       4             0.93       0.92
...
```

**v0 targets (synthetic):** precision ≥ 0.9 and recall ≥ 0.9 for WRONG_COLOR, MISSED_PAINT, DUST, FRAME_ORDER, WRONG_LAYER, TRACE_LEFT. Best effort for LINE_GAP, REGISTRATION, FLICKER.

Run eval on at least 10 generated cuts with different seeds, 20 injected errors each, so the numbers mean something. `animecheck make-evalset --seeds 10 --errors 20 --out synthetic/evalset` writes them as `cut_NNN` (clean) and `cut_NNN_broken` (injected, with `truth.json`); generation seed *i* is paired with injection seed *i* + 6. After the table, `eval` prints how many flags at or above the display threshold the clean cuts produced, which must be 0, and separately how many low-confidence flags they produced. `eval --no-masks` ignores the transparent-region masks, which shows what the heuristic of 7.2 step 5 does on its own; run it both ways.

This harness is what you imagined as "training." It isn't training a model. It's proving the checker works and tuning thresholds. Keep it forever; every new file format and every real cut gets added to it.

---

## 11. Performance targets

- One 1920x1080 drawing with all checks: under 0.5 seconds.
- A 50-drawing cut: under 10 seconds on a laptop CPU.
- An episode (300 cuts): under an hour in batch, run overnight. Parallelise by cut with `multiprocessing` once correctness is proven, not before.

---

## 12. Build order

### Tonight (about 8 hours of work)

**Step 1 (45 min): skeleton.**
Repo, venv, `pyproject.toml`, the folder structure in Section 3, `schemas.py` with Palette, TimeSheet, Cut, Flag, Report as pydantic models, `cut_folder.py` loader, example `palette.json`, `timesheet.csv`, `cut.json` in `examples/`. `pytest` runs and passes one trivial test.
Done when: `python -c "from animecheck.io.cut_folder import load_cut; print(load_cut('examples/cut_001'))"` prints a Cut.

**Step 2 (75 min): synthetic generator.**
`animecheck generate --out synthetic/cut_001 --seed 1`. Produces the full clean cut in Section 5.
Done when: the PNGs open and look like a simple character and a ball, lines are clean, paint is flat and exact palette colours, `truth.json` is empty.

**Step 3 (60 min): error injector.**
`animecheck inject synthetic/cut_001 --errors 20 --seed 7 --out synthetic/cut_001_broken`. All nine error codes implemented, `truth.json` written.
Done when: opening the broken frames you can see the injected mistakes, and `truth.json` lists exactly 20.

**Step 4 (120 min): the three core checks.**
7.1 palette, 7.2 missed paint, 7.3 dust. Unit tests for each using small hand-made 64x64 images plus the synthetic cut.
Done when: zero flags on the clean cut; the broken cut's WRONG_COLOR, MISSED_PAINT and DUST errors are found at ≥ 0.9 recall.

**Step 5 (45 min): frame order and flicker.**
7.6 and 7.8.
Done when: swapped and missing drawings are reported with the right frame numbers; a one-frame colour flip is caught.

**Step 6 (75 min): report.**
`overlay.py` draws boxes, `html.py` renders the single-file report with JA/EN labels, `json_out.py` writes the JSON.
Done when: `report.html` opens in a browser, every flag has a thumbnail with a box in the right place, and the Japanese labels are right (check them yourself).

**Step 7 (45 min): CLI and eval.**
`animecheck check`, `animecheck eval`, README with the five commands. Run eval on 10 seeds.
Done when: the eval table prints and meets the v0 targets for the core checks. Record a 60-second screen capture: generate, inject, check, open report. That's your demo.

Then stop. Sleep. Do not start Step 8 at 7am.

### Days 2 to 3

- 7.4 line gaps, 7.5 wrong layer, 7.7 registration, 7.9 trace lines.
- Section 8 fixes with `fixes.json`.
- Report polish: filters by code and severity, keyboard navigation between flags.
- Eval on 50 seeds. Tune thresholds. Write down every threshold and why in `config.py`.

### Days 4 to 7 (meeting week)

- Collect real formats from the studios you meet (Section 13).
- Adapter 1: PSD import with `psd-tools`. Map layer names to line/paint/shadow/highlight using a per-studio mapping file (`studio_profile.json`), because every studio names layers differently.
- Adapter 2: XDTS timing sheet parser (Toei's open digital timesheet format, supported by Clip Studio Paint and OpenToonz).
- Colour model import: most studios keep the colour model as a PSD or PNG with labelled swatches. Start with a manual tool: `animecheck palette-from-image model.png` that samples swatches and asks the user to name them. Automatic later.

### Weeks 2 to 3

- Local web UI: FastAPI serving a page where you drag a cut folder, see the report, click fixes. Still fully local, still no network.
- Windows build with PyInstaller. One `.exe`, double-click, runs. Studios run Windows.
- First real cut from a studio: adapter, run, before/after video.

### Done since Step 7

The Days 2 to 3 and Days 4 to 7 lists above were worked through in the order the real cuts needed, not as written. What was built after Step 7, in commit order, each with the test that shows it is done. Unnumbered because it was not planned as steps; Steps 8 to 10 follow.

- **Checks 7.4, 7.5, 7.7, 7.9, fixes (Section 8), difficulty presets, transparent-region masks, 7.2 pocket rules.** Done when: `animecheck eval` on `make-evalset --presets rotate` prints the per-check tables in KNOWN_LIMITS.md, with zero flags at or above 0.6 on clean cuts.
- **Adapters and import.** PSD (`psd-tools`, `studio_profile.json`), XDTS timing sheets, `palette-from-image`, `import`, `from-frame`. Done when: `tests/test_psd.py`, `test_xdts.py`, `test_palette_image.py`, `test_frame_image.py`, `test_import.py` pass on hand-written fixtures.
- **Batch, feedback buttons, web UI (Passato).** `batch` (a report per cut and a worst-first index), 正しい / 誤検出 buttons and `feedback-summary`, `serve` (127.0.0.1 only, token per run). Done when: `tests/test_batch.py`, `test_feedback.py`, `test_web.py` pass, including the tests that the page loads nothing from outside and the cut is never modified.
- **Speed-ups.** LINE_GAP and DUST stop doing whole-frame work per gap and per speck; Palette, Flicker and WrongLayer share a faster colour-region finder. No threshold or rule changed. Done when: `tests/test_speedups_unchanged.py` shows results identical to the original logic, and `docs/PERFORMANCE.md` records the timings (all checks 355 to 258 ms per 1080p drawing on the synthetic evalset).
- **Memory-aware batch.** `batch` plans workers from the machine's RAM (60% share, per-cut estimate from frame size), recycles a worker after each cut, and `--memory-gb` sets the budget. Done when: `tests/test_batch.py` passes, including `test_a_tiny_memory_budget_still_finishes_every_cut`.
- **Effect and background layers (7.1 to 7.9, Section 4).** Layers named on the not-checked list (特効, エフェクト, fx, 撮影, BG, 背景, ...) are not judged as paint, and each is listed in the report under 未検査レイヤー, `cut.json` and the PSD adapter. Done when: `tests/test_skip_layers.py` and `test_skip_layers_psd.py` pass and `check` prints each skipped layer.
- **TGA image sequences.** `from-tga` reads numbered 8-bit TGAs (RLE or not, any origin) with Pillow only. Done when: `tests/test_tga.py` passes.
- **Gradients and airbrush (7.1 b, 7.3, 7.5).** A smooth blend between two palette colours is not a wrong colour, a wrong layer or dust; palette.json may declare allowed `gradients` pairs; the generator has a `gradients` preset. Done when: `tests/test_gradients.py` passes and a clean `gradients` cut has zero flags at or above 0.6.
- **Anti-aliased and resized art (7.4 step 7).** Soft edges that fell under the line threshold are not breaks; the generator has `aa_lines` and `resized` presets. Done when: `tests/test_soft_edges.py` passes and clean `aa_lines` and `resized` cuts have zero flags at or above 0.6 (at 1920x1080; see KNOWN_LIMITS.md for smaller frames).
- **Git hooks.** `scripts/install_hooks.py` installs a pre-commit hook that blocks private data (`realframes/`, `realframes_out/`, `synthetic/`, and .psd/.tga/.tif/.mp4 outside `tests/fixtures/`) and a pre-push hook that runs pytest. Done when: `tests/test_hooks.py` passes and a push with a failing test is refused.

**Step 8: report close-ups and PDF.**
Every flag in the HTML report shows its problem enlarged 4x with nearest-neighbour scaling and outlined, next to what is expected (colour swatches named from the palette for WRONG_COLOR, the same spot in the previous drawing for FLICKER and REGISTRATION, the same spot on the line layer for the rest). Crops are also written to `<report>_crops/` beside the report, never into the cut. A print stylesheet makes the report print on A4 with one flag per block, and a 「PDFで保存 / Save as PDF」 button opens the browser print dialog (no new dependency).
Done when: `tests/test_closeup.py` passes (crops for every flag type, crop coordinates match the flag, originals unchanged, print styles and button present).

**Step 9: undo, log file, feedback export.**
`fixes.json` gives each fix an id, its rectangle and before and after pixel hashes; `animecheck undo-fix <fixed> --fix <id>|--all` writes a new folder with those fixes reverted, and the web UI has a 「元に戻す / Undo」 button per fix. A rotating local log (5 files of 2 MB; macOS `~/Library/Logs/Passato`, Windows `%LOCALAPPDATA%\Passato\Logs`, Linux `~/.local/state/passato`) records version, command, cut name, per-check timings, flag counts, warnings and errors with tracebacks, never pixels or file contents; `animecheck log-path` prints it. `animecheck export-feedback <folder> --out feedback.jsonl` writes one line per judged flag with crops (never full frames).
Done when: `tests/test_undo.py`, `test_applog.py` and `test_export_feedback.py` pass.

**Step 10: demo preset, Mac app, SPEC update.**
`demo/` (git-tracked, about 2 MB, rebuilt by `python scripts/build_demo.py`) holds two seeded 1920x1080 cuts made with the `gradients` and `aa_lines` presets: `cut_pass`, which has zero flags at or above 0.6 (合格), and `cut_flagged`, which has exactly one clear flag (confidence 0.85 or more) of each of the nine kinds and nothing else. `animecheck serve --demo` opens the web UI on them, in Japanese, the same every run. `scripts/build_mac_app.py` builds `dist/Passato.app` (plain bundle: Info.plist and a launch script, no new dependency; `dist/` is git-ignored) which starts `serve --demo` from the repo's `.venv`, opens the browser, and stops the server when the app is quit.
Done when: `tests/test_demo.py` passes (a fresh build equals the committed `demo/` byte for byte; `cut_pass` has no flags; `cut_flagged` has exactly the nine expected flags; originals unchanged) and `tests/test_mac_app.py` passes (bundle layout, executable launcher, rebuild is deterministic).

**Step 11: DUST at 540p and 720p.**
A clean cut made with the gradients and aa_lines presets raised 8 DUST flags at 0.85 at 960x540 and 1280x720 because the hair highlight, a painted region of 34 px at 540p and 73 px at 720p, was under the fixed 100 px paint-layer speck limit. The limit now scales with the frame height (7.3 step 5). Never flags more than before; a hard speck on the line layer (flat paint or over a gradient) and a small hard speck on the paint layer are still found at every size.
Done when: `tests/test_dust_resolution.py` passes (zero DUST flags on clean cuts at 540p, 720p and 1080p with the gradients, aa_lines and resized presets; specks still found at all three), `evalset50_v8` recall is unchanged from before the change (same table), and the item is gone from KNOWN_LIMITS.md.

**Step 12: scale test on cel-like data (PaintBucket-Character).**
`animecheck from-pbc <character folder> --out DIR` (adapter `animecheck/io/adapters/pbc.py`) turns the dataset's `gt` frames, `line` frames and `colorbook.yml` into v0 cuts: the paint is `gt`, the line is the black ink only (the blue, green and red region guides are not finished line art), the palette is the colour book plus the dark line colours. The dataset is non-commercial test data, kept outside the repository, never committed.
Done when: `tests/test_pbc.py` passes, and a run on 30 cuts (240 frames, 1024x1024) with every check, then the injected eval (3 errors per frame), is recorded in KNOWN_LIMITS.md (false alarms per check, recall and precision per code).

**Step 13: fix false alarms on real cels.**
Found on the OpenToonz and PaintBucket-Character cuts: DUST on fragments of broken thin lines and 1 to 3 px marks near line art; LINE_GAP read as a paint leak where the line colour is baked into the paint layer or where a decorative stroke sits near a colour edge; MISSED_PAINT on an opening that is the same on neighbouring drawings. The three rules are in 7.2, 7.3 and 7.4; each only lowers confidence or skips.
Done when: `tests/test_real_cel_regressions.py` passes (hand-drawn tiny shapes, no real pixel), `evalset50_v8` is identical before and after (same table), and the before and after counts on the real cuts are in KNOWN_LIMITS.md. Zero flags at or above 0.6 on every real cel was NOT reached: see KNOWN_LIMITS.md for what is left.

**Step 14: a Japanese-first first-run UI (the shape a studio manager sees).**
Japanese is the default language of the page (an English button on every screen; the choice is remembered). Screens:
(1) the intro: one sentence on what Passato does, then the story 海外スタジオから仕上げが届く → Passatoが数秒で全フレーム検査 → 問題をクリックして確認・修正 → 合格, a button for the guided demo (demo mode only) and a drop zone;
(2) a guided walkthrough on the demo cut: seven steps with a spotlight and a tooltip (the result, the problem list, the box on the frame, the filmstrip, Fix, the report, the passing cut), reachable again from the ガイド button;
(3) drag and drop of a cut folder, or a folder of TGAs or PSDs, anywhere on the window (or click the drop zone to choose a folder), with a progress bar. The page cannot read a path on this computer, so the files are copied one by one (`PUT /api/upload/<id>?path=`, no new dependency) into a throwaway folder that is removed when the app stops; paths that leave the folder, hidden files and every extension but png, json, csv, xdts, tga, psd, tif and txt are refused or skipped, and total size and file count are capped. `POST /api/upload-finish` finds the cut (cut.json; a TGA folder is converted with its palette.json; a PSD folder with its studio_profile.json and palette.json) and says why in both languages when it cannot;
(4) each problem in plain words: what is wrong, where (layer, drawing, frames, part of the frame), how sure (a four-step meter and the percentage, never a bare number), and what to do (Fix is said to repair only dust and missed paint; line gaps are never fixed automatically), with a number that matches the numbered box on the frame;
(5) a big result banner: 合格 in green, or 要修正（N件） in red with the counts per severity. N counts only what is at or above the 0.6 display threshold;
(6) a path picker for large data that is already on this computer (the old Open dialog).
Demo art: the `cel` preset of the synthetic generator draws a character that reads as a finished cel (long hair that sways, bangs, a blink, eyes with glints, brows, mouth, neck, bow, uniform, skirt, legs, shoes, two arms with sleeves; flat paint, anti-aliased outlines, shadows, a hair-shine highlight) from polygons and ellipses in `synthetic/cel_art.py`. No image model is used and nothing is copied. The preset is new, so every earlier eval set is byte-identical. Demo seeds are chosen so that each of the nine mistakes is clear (0.85 or more, 0.75 for an unpainted patch inside one region), small, apart from the others on its drawing, and, for dust and missed paint, actually repaired by Fix.
Done when: `tests/test_web.py` (upload refusals, a dropped cut, TGA with and without a palette, several cuts, the page's strings in both languages) and `tests/test_demo.py` pass.

**Step 18: TLV reader (real hand-painted cels).**
`animecheck from-tlv <file.tlv> --out <cut>` reads an OpenToonz Toonz raster level and its `.tpl` palette with `io/adapters/tlv.py`: pure Python (the LZO1X stream is unpacked by our own decoder, no `python-lzo`), versions 13 to 15. A pixel is ink id (12 bits), paint id (12 bits) and tone (8 bits); ink becomes the line layer (the ink style's colour, alpha from the tone), paint the paint layer; rows are flipped to top-down. The TPL's style names become the cut's colour model (`palette.json`) as they are (a repeated name gets `#<id>`); the most used ink style is the line colour; `shadow_on_paint_layer` is set (Toonz has no shadow layer). The timesheet is one frame per drawing number. Errors are bilingual and name the file; the source and its palette are never written; nothing is left behind when a conversion fails. Tests use a test-only writer (`tests/tlv_writer.py`) and hand-assembled LZO streams: no copyrighted pixels.
Done when: `tests/test_tlv.py` passes (each LZO opcode family, damaged streams, header and frame table, flip, TPL names, conversion, refusals, the command). Findings on the OpenToonz sample are in KNOWN_LIMITS.md.

**Step 19: the production preset.**
`generate --preset production [--frames N --characters N]`: anime-level synthetic cels (see KNOWN_LIMITS for what they are and are not). The cut format gains an optional second shadow level: a `shadow2` plane (folder `shadow2/`, drawn between 影 and ハイライト) and `PalettePart.shadow2` (影2); a palette check treats it as one more allowed colour; files without it are unchanged. A production cut has 16 to 48 frames (24 to 48 in the spec of the preset), 1 to 3 character layers, 33 named parts per character, a highlight layer and coloured lines. Done when: `tests/test_production.py` passes (planes, 50 to 100 parts, motion, nesting of 影2 in 影, highlight colours, coloured lines, zero flags at 0.6 or above, byte-identical for one seed) and the demo is rebuilt from it.

**Step 20: flipbook player.**
In the web UI a player under the frame: play / pause, previous / next frame (left and right arrows; up and down step problems), 8 / 12 / 24 fps, an onion skin toggle, and a timeline with a marker on every frame that has a problem, coloured by the most serious one (the same colours as the banner and the list). Clicking a marker jumps to that frame and opens the problem card. Japanese is the default. `/api/frame` gains `size: "play"` (960 px) and `/api/check` returns `frame_keys` (equal keys = a hold). Done when: `tests/test_web.py` passes (frame keys, play size, the page's player, timeline, keys and strings in both languages).

**Step 24: six new checks.**
SEMI_TRANSPARENT, LINE_COLOR, ALPHA_HOLE, CANVAS_SPEC, NAMING and LAYER_COUNT (7.10 to 7.15), each its own class with JA/EN labels, registered in the runner. The cut format gains an optional `studio_profile.json` in the cut folder (`canvas`, `naming`; the PSD import rules in the same file are ignored here) and the palette an optional `line_colors`. `synthetic/inject_extra.py` injects the six into copies of clean cuts (`add_studio_profile` first gives a clean cut a profile it already satisfies). Done when: `tests/test_step24_checks.py` passes and no clean set raises one of the six at 0.6 or above. Numbers in KNOWN_LIMITS.md.

**Step 22: accuracy on real cels.**
Three precision-only changes (they only lower confidences; `evalset50_v8` is unchanged): DUST drops below the display threshold for a mark three times longer than wide or one with twins near the same place on two other drawings; MISSED_PAINT drops a partly unpainted cell edged 50 to 95% by outline (and not nearly the whole of its cell, and small) to the 0.5 "background opening or missed paint" group; REGISTRATION scales its pixel limits with frame height above 1080 p. Results in KNOWN_LIMITS.md. Done when: `tests/test_step22_accuracy.py` passes and `evalset50_v8` recall is unchanged. The 80% clean-cut target was not met (23%).

**Step 23: LINE_GAP and REGISTRATION recall.**
Analysed, not changed: LINE_GAP recall 0.47 (0.86 for gaps where paint leaks) and REGISTRATION 0.11 (ceiling 0.54: 46% of injected shifts are on drawings that cannot be judged) on `evalset50_v8`; the targets (0.8 and 0.6) need a loosened precision rule, which the rules forbid. KNOWN_LIMITS.md has the numbers and the causes.

**Step 25: SHAPE_JUMP (影・ハイライトの形飛び).**
7.16: a shadow, second shadow or highlight that changes shape, jumps or vanishes in one drawing while the line art is steady and the drawings before and after agree. Own class `checks/shape_jump.py`, JA/EN labels, injector `synthetic/inject_shape.py`, eval `scripts/eval_shape_jump.py`. Done when: `tests/test_shape_jump.py` passes (steady, jump, vanish, add, small change, travelling shadow, hopping highlight, moving or redrawn line art, first/last drawing, both extra planes, injector touches only plane files) and no clean set raises it at 0.6 or above. Numbers in KNOWN_LIMITS.md: recall is low by design (confidence is 0.5 unless the evidence is clear).

**Step 26: video QC on finished footage.**
Section 15: `check-video`, shot detection, Farneback alignment, five checks (COLOR_POP, ELEMENT_DROP, JITTER, FRAME_DUP_DROP, BLANK_FRAME) in `animecheck/video/`, `make-clips`, `inject-video`, `eval-video`, and the player (`serve-video`, `/video`). Done when: `tests/test_video_checks.py`, `test_video_inject.py` and `test_video_web.py` pass (shots and timecodes, each check on hand-made and rendered clips, the clean synthetic clip has no flag at 0.6 or above, injected errors are found, the player page has play, frame stepping, a timeline with markers and the three-frame view in both languages, the page cannot choose a file, the source is never changed). Real-footage numbers are NOT part of this step's record: they are run by the owner (KNOWN_LIMITS.md).

**Step 27: video QC robustness.**
15.5: footage context (transitions, intentional effects, static overlays and manual ignore boxes, 3:2 pulldown, cadence evidence, deliberate holds), the stricter FRAME_DUP_DROP, the episode report, the retake list (リテイク表) and 正しい / 誤検出 feedback on video flags. Done when: `tests/test_video_context.py` and `test_video_outputs.py` pass (a clean synthetic clip with every kind of intentional effect, both transitions, overlays and a deliberate hold has no flag at 0.6 or above; so does a low-bitrate copy; the context drops or caps what it should; the report and CSV have the right shape; feedback is saved, exported with crops and refused for a flag that is not in the report). The thresholds were set on one real trailer; the target of at most 3 non-real flags per trailer was met there and NOT on two held-out trailers (KNOWN_LIMITS.md).

**Step 28: plant and catch demo.**
`animecheck demo-live <cut folder or .mp4/.mov> [--count 10] [--seed 7] [--json out.json]`: plants N hidden mixed mistakes in a COPY (cels: the Section 6 injector; video: the 15.9 injector), runs the checks, and opens a page (`/live`, Japanese by default) with a big counter ("10件中10件検出 · 誤検出0件 · 34,512フレーム · 4分12秒で検査"), the planted mistakes hidden until 「答え合わせ」, planted vs found side by side with a picture of each, and a banner that says in both languages that the mistakes were planted on purpose on a copy and are not a result on a real delivery. Only flags at 0.6 or above count as found; a found flag that hits nothing planted is a false alarm and is shown as one. The original is never touched. Done when: `tests/test_live.py` passes.

**Step 28c: the studio and the demo director.**
`animecheck studio` serves `/studio`, the video workflow of the app on one screen (Japanese by default, English one click away): drop a clip (uploaded to a throwaway folder, mp4 or mov only, never modified); the check runs in the background with real progress (decode, context, analysis; `check_video(progress=...)`) shown as 「N フレーム検査中」; the problem list fills in one by one; clicking a problem plays about a second around it, zooms into the area, outlines it and shows frame n-1 against frame n with a plain sentence; 正しい (key 1) puts it into the リテイク表 panel, 誤検出 (key 2) does not, J / K move between problems; 「リテイク表を出力」 builds the list (SPEC Step 29: xlsx, html print view, pdf where a browser exists) and shows its print view; dropping the fixed version runs the retake verification (SPEC Step 30) on **the flags marked 正しい only** (a flag marked 誤検出 is not a problem to fix, and a flag present in both versions is never a new problem) and the rows turn 修正済み one by one; with nothing left unfixed the banner is a big 合格. `scripts/demo_director.py --source CLIP` records a scripted 60 to 90 second product demo of exactly this (Playwright from the tools venv, 1920x1080, encoded to MP4 with ffmpeg; the footage is the single parameter): the busiest stretch, 8 obvious mistakes in a copy (`animecheck demo-assets`, the `demo` planting profile, `video/demo_plant.py`: wrong-coloured patches of 2 to 4% of the frame, a missing element, part of the picture jumping, a black frame, each on a whole picture, each placement tried on a snippet and kept only if the checks flag it at 0.6 or above, then the finished clip checked as a whole), and the fixed version (the same stretch re-encoded without them). The director adds only a cursor, a click ripple, a stand-in for the operating system's drag ghost, short captions and an end card, and sheds the waiting of the two slow real phases by speeding them up to about six seconds each (logged). Done when: `tests/test_studio.py` and `tests/test_demo_director.py` pass.

**Step 28d: studio v2 and director v2.** The studio is now an episode of items (a clip and cel cuts offered with `animecheck studio --cut FOLDER`, never an arbitrary path) in a dark glass look; Japanese, English and Chinese. Each item has a live scan view (thumbnails stream past a scan line, a heat strip fills, counters run, problems arrive in the feed as the checks find them), a review view (zoom, before/after, for a cel: expected/found colour swatches, one key `F` applies the deterministic fixes of Section 8 into a copy, a before/after slider shows each, `Z` takes a fix back, `V` verifies) and the retake list / verification (each problem 修正済み, a big 合格 when every problem marked 正しい is fixed). The problems shown while a scan runs are candidates, before the footage context has judged them; the final list replaces them and may be shorter. Keys: J/K, 1/2, F, Z, V, E. Backend: `run_checks(on_flag=)`, `run_all(on_check=)`, `verify_cut(only=)`, `Studio.start_offered/cut_fix/cut_undo/cut_verify`. Director v2 (`scripts/demo_director.py`, `scripts/demo_sfx.py`): Chrome screencast frames joined at 60 fps (headful Chrome: the headless software renderer painted only 11-25 frames a second under load), the analysis server at the lowest priority, synthesised sound effects (numpy), optional `music.mp3` ducked under them.

**Step 28e: demo v3 and the CI fixes.** The app has a presentation mode (key `P`): one problem at a time with the player paused on the frame, then a slow zoom with a big outline, a large name and plain sentence, and frame n-1 beside frame n, readable on a phone. `animecheck demo-assets --bold` plants six mistakes (colour patch, missing element, 4-8 px jump at 320 px analysis size, no black frame) that are larger and brighter, and now fails (try another `--seed`) when a planted mistake is not found at 0.6 or above in the finished clip. Director v3 (`scripts/demo_director.py`) records chapters opened by caption cards: (1) the scan (mid-scan, as before), (2) the problems one at a time, (3) one 正しい and one 誤検出 shown, the rest marked at a fast-forward, (4) the retake list held on screen, (5) the fixed clip dropped, every problem ticks to 修正済み, 合格; then the end card for 12 seconds left for a voice-over. CI (`.github/workflows/ci.yml`): Windows and Linux on every push to main, macOS only by hand; `build.yml` builds the packaged app by hand (PyInstaller is a build-time tool only).

**Step 28f: demo v4 (motion graphics).** `tools/demo_v4/` builds the demo as a deterministic render instead of a screen recording: `prepare.py` (project Python) turns the real planted run into assets (the app's own `check_video` and `verify_video`, CIEDE2000 of the real mean colours, phase correlation for the jump in pixels, real per-frame differences for the cadence bars, Farneback optical flow on a real shot, thumbnails and crops); `scene.html` is the whole video as a pure function of time (`window.__render(t)`, no timers, no CSS animation) built on the app's own stylesheet; `render.py` (tools Python with Playwright and ffmpeg, never an app dependency) steps the clock at 60 fps, writes the frames and encodes them with the scene's own effect list (`window.__sfx`, synthesised by `scripts/demo_sfx.py`) and an optional `music.mp3`. `animecheck demo-assets --kinds ...` plants any mix of colour patch, missing element, jump, black frame and `dup` (a picture held one frame too long: the clip gets one frame longer, so the planter puts it last and shifts the truth).

**Step 32: licence keys.** `animecheck/licence.py` + `animecheck/ed25519.py` (RFC 8032 in pure Python: `hashlib` and integers only, checked against the RFC vectors and once against OpenSSL). A licence is `{"licence": {...}, "signature": base64}`; the signature covers the canonical JSON (sorted keys, no spaces), so editing a date or a studio name breaks it. The app holds only the public key; the private key is `~/Desktop/passato-data/keys/licence_private.key` (mode 600, written by `scripts/make_licence.py keygen`, never in the repository: the pre-commit hook blocks `licence_private*`, `*.key`, `*.pem`). `make_licence.py issue --studio ... --days N --out FILE` signs, `verify` checks. The file is looked for in `ANIMECHECK_LICENCE`, else the app's settings folder (`~/Library/Application Support/Passato/`, `%APPDATA%\Passato\`, `~/.config/passato/`). `serve`, `studio`, `check`, `check-video` and `batch` start with `_licence_gate()`: no licence file = allowed (demo and development; `ANIMECHECK_REQUIRE_LICENCE=1` makes it required); expired, not yet valid, damaged or forged = stopped (exit 3) with the message in Japanese, English and Chinese; ending within 30 days = a one-line notice. `animecheck licence-info` shows the state. Nothing touches the network.

**Step 33: checker UI overhaul.** First screen = one big drop area and the recent cuts (`/api/recent`, `recent.json` in the settings folder; a folder dropped on the page lives in a throwaway folder and is not offered again). Settings (`S` or the 設定 button): the sensitivity of each check in three plain steps, 控えめ / 標準（おすすめ）/ 敏感, which only move the line below which a finding is hidden (80% / 60% / 50% confidence; default standard for every check, precision over recall); stored in `settings.json`, applied by `/api/check` (`low` per flag and the summary), and the cut is checked again after a change. Keys: Space, ← →, ↑ ↓ and J K, 1 (正しい), 2 (誤検出), Home/End, O (first screen), C (check again), F (fix), R (report), S (settings), L (language), ? (the list), Esc. The page is complete in Japanese, English and Chinese (`T.zh`, `CODES.zh`, `code_zh`/`message_zh` from the server); the language button cycles ja, en, zh. `scripts/shoot_checker.py` screenshots every screen in all three languages at 1440x900 and 1280x720 (settings and recent cuts of its own, never the real ones).

**Step 34: the episode dashboard.** `animecheck episode [PATH]` (or `/episode` on any app started with it) takes an episode folder (cut folders inside) or one clip (dropped on the page, or by path) and checks it in the background, one cut at a time (light on the machine). One row per cut, or per shot for a clip, with 合格 / 要修正 and the counts of 重大 / 修正 / 確認 (the checker's sensitivity settings apply), the frames and the seconds; a column heading sorts (click again to reverse), the chips filter all / 要修正 / 合格; a progress bar with the time left (cuts: the time per frame of the finished cuts times the frames still to do, so it firms up as cuts finish; a clip: the check's own progress); a big result when it is done; a cut row opens the cut in the checker (`/#open=PATH`). A cut that cannot be loaded or checked is a row with its error and never stops the run. Japanese, English, Chinese. Backend: `animecheck/episode.py` (`EpisodeManager`, `Episode`, `Row`), routes `/api/episode/{upload,start,status}`.

**Step 35: 色指定表 import and the studio profile wizard.** `animecheck import-colour-sheet SHEET.(csv|xlsx) --out palette.json` (`io/adapters/colour_sheet.py`, standard library only: `csv`, `zipfile`, `xml.etree`). The sheet is read into a grid (CSV in UTF-8, Shift-JIS or UTF-16 with a mark, comma, tab or semicolon; .xlsx from its XML, a sheet can be chosen; a DOCTYPE or a member over 60 MB is refused; the old .xls is refused with the way out). `detect` proposes the heading row and each column's role from the headings in Japanese, English or Chinese (部位 / name, 基本色 / normal, 影 / shadow, 影2 / shadow2, ハイライト / highlight, レイヤー / layer, キャラ / character; a colour split over three columns such as 基本R 基本G 基本B), shown as a preview that can be changed (`--header-row`, `--map name=1,normal=2,...`, `--preview`). Colours may be `#RRGGBB`, `RRGGBB`, `R,G,B`, `R G B`, `R-G-B`, `R255 G200 B180`, `rgb(r,g,b)`. `build` makes the `Palette` and lists in plain words every cell it could not read and every row it left out (never guessed); a 線 row is the line colour, a 色トレス 赤/青/緑 row sets a trace colour. The page `/setup` (button 色指定表・スタジオ設定 on the first screen) does the same with a drop area, a grid with a role chooser above each column, the parsed parts with swatches and a save to a folder (a new `palette.json`; an existing one only on a second, explicit press). The second tab is the studio profile wizard: studio name, image spec (size presets, dpi, bit depth), naming rules as regular expressions tried live on example names, layers not to check, a preview of the JSON and a save of `studio_profile.json` that checks the regular expressions first and keeps every other key of an existing file (`studio_profile_io.py`). Japanese, English, Chinese.

**Step 36: cel accuracy on clean near-real cuts.** Three things a clean cel has that a mistake does not, each lowering a flag below the display line (never raising anything): (1) MISSED_PAINT 7.2: a *whole* line-enclosed cell (at least 0.9 of its cell, at least half of its edge line) that touches two or more palette parts (each at least 5% of the paint around it) is the background showing between an arm and a body (config `MISSED_WHOLE_*`); a hole in paint, or a cell inside one part, is unchanged. (2) DUST 7.3: a mark that touches the frame's edge, or that a neighbouring drawing also has where it would be after the figure's own move (the registration shift, `_has_counterpart`), is not a speck (`DUST_COUNTERPART_*`). (3) LINE_GAP 7.4: a break on the frame's edge, or the same break within 2% of the frame height on the drawing before or after is how the cel is drawn (`LINE_GAP_*`).

**Step 28b: plant and catch on real footage, review playback.**
`demo-live <clip> --busiest 60 --profile subtle --review`: the busiest N seconds of a clip are chosen by measurement (mean edge strength per second for detail, mean frame change per second with hard cuts left out for motion; the window with the best sum of standardised scores) and cut into a new file, with timecodes printed; the `subtle` profile plants small realistic mistakes (a small wrong-colour region, a tiny gap, a few specks of dust, a small element missing, a 1 to 3 px shift of part of the picture), 1 to 3 frames each, spread evenly (SPEC 15.9, `video/subtle.py`; truth codes COLOR_POP, ELEMENT_DROP, JITTER, the nearest video checks); they are below what the checks are built to flag and the score says so. `/review` plays the planted clip on a canvas: at every found problem it pauses, zooms into the area, outlines it and shows a label card (type, frame, timecode, confidence, one plain sentence, a small before/after of frames n-1 and n), holds (adjustable, 3 s by default), zooms out and plays on; a corner counter 検出 k/N and the elapsed time; a summary at the end (planted, found, false alarms, frames checked, time taken); space pauses, the right arrow skips to the next problem; the language follows the app setting (ja, en, zh, ko, vi); a button records the canvas with MediaRecorder as MP4 (WebM where the browser cannot write MP4); a banner says the mistakes were planted. Done when: `tests/test_review.py` passes.

**Step 29: retake list (リテイク表) export.**
`animecheck export-retake-list <cut folder | video report folder> --out stem --lang ja|en|zh|all --format xlsx,html,csv,pdf`: one row per problem (flags at 0.6 or above, worst first) with cut or clip, place, frame, timecode, check type, a plain description and what to do (`animecheck/i18n.py`, Japanese, English and Simplified Chinese), confidence, severity, a close-up picture and a blank 判定 column. `.xlsx` is zipped XML written with the standard library only (inline strings, the close-ups as drawing anchors; no openpyxl); `.html` is an A4 landscape print view (the browser's Save as PDF makes the PDF); `pdf` prints that view with a Chrome or Edge already on the computer (headless, a throwaway profile, a local file, nothing downloaded) and says so when there is none; `.csv` is UTF-8 with a BOM. Display only. Done when: `tests/test_retake_list.py` passes (well-formed XML in every part, pictures matched to their anchors, all three languages for every code, control characters and markup cannot break a file).

**Step 30: retake verification.**
`animecheck verify-retake <old> <new> [--report <old report>] [--out dir] [--lang ja|en|zh] [--serve]`, cut folders or clips. Every flag of the old report at 0.6 or above becomes *fixed* (a re-check of the new version no longer reports it: same code, same drawing, overlapping box; for a clip, same code within 2 frames after aligning the clips by picture) or *not fixed*, with a flag saying whether the area was edited. *New changes* are everything that differs between the versions outside the flagged areas (each box grown by 10 px or 10% of its size): changed pixels beyond a tolerance of 10 levels, a drawing added or removed, a changed timesheet, palette or canvas (for a clip: blocks whose mean grey changes by more than 14 at the analysis size, frame-count change). *New problems* are flags of the new version that the old one did not have. Output: `verify_report.json` and a self-contained `verify_report.html` with before and after pictures (Japanese, English, Chinese), also served at `/verify` by `--serve`. Neither version is ever written. Done when: `tests/test_verify.py` passes.

**Step 32 (parallel branch): input formats.**
`from-images` (PNG and TIFF sequences, 8 and 16 bit, with alpha; Section 4). `.clip` is not read (Section 4 says why). Done when: `tests/test_image_seq.py` passes (each format, depth and channel count; big-endian TIFF; naming; refusals in both languages; atomic output; a 16-bit round trip of a synthetic cut has no flag at 0.6 or above).

**Step 33 (parallel branch): colour variants.**
`palette.json` `variants`, `cut.json` `variant`, 7.17 WRONG_VARIANT (`checks/variant.py`, `variants.py`; `synthetic/variants.py` repaints a synthetic cut in a variant for tests). Done when: `tests/test_variants.py` passes (resolving, refusals, a cut judged against its own variant, a cut or one drawing in the wrong variant is one finding and not a WRONG_COLOR per region, a single wrong-coloured region stays WRONG_COLOR, shared colours, undeclared variant, a clean synthetic cut has no flag at 0.6 or above in each variant).

**Step 34 (parallel branch): reused cels.**
`cut.json` `reused`, 7.18 REUSE_MISMATCH (`checks/reuse.py`, shared pixel comparison `checks/_compare.py`). Done when: `tests/test_reuse.py` passes (identical, within tolerance, a changed patch per plane, tiny and medium changes, a plane on one side only, a different source layer and drawing, a different canvas, an unreadable original, an absolute path, a not-checked layer, the original untouched, refusal of an unknown layer, a clean synthetic cut reused from its copy has no flag at 0.6 or above and a damaged copy is found).

**Step 35 (parallel branch): held frames.**
`cut.json` `holds`, 7.19 HOLD_BROKEN (`checks/hold.py`, same comparison as 7.18). Done when: `tests/test_hold.py` passes (a change inside a hold is found on the drawing that changed, outside it is not, a renumbered identical drawing is not a change, a cel that appears or goes, a plane on one drawing only, bad holds refused at load, a clean synthetic cut with holds on its held pairs has no flag at 0.6 or above and a hold across its motion is found).

**Step 36 (parallel branch): off-model detection.**
7.20 OFF_MODEL (`checks/off_model.py`), low confidence by design (0.45; 0.65 only for a held pose with the odd drawing among two like ones on each side). Done when: `tests/test_off_model.py` passes (steady pose silent, a collapsed or swollen head found, low with one neighbour on a side and strong with two, small change, steady change, disagreeing neighbours, two odd drawings, moving or redrawn figure, paint-only change, first and last drawing, holds collapsed, no flag at 0.6 or above on production cuts). Numbers in KNOWN_LIMITS.md.

**Step 37 (parallel branch): hard materials.**
7.21: `materials.py` (classification in `load_cut`), `synthetic/materials.py` and the presets `textured`, `bg_animation`, `crowd`, `cg_mixed`. Done when: `tests/test_materials.py` passes (each kind on hand-made pictures, a cel painted in wrong colours stays a cel, every older preset and the production preset stay plain cels, a clean cut of every new preset has no flag at 0.6 or above, background and CG layers are listed and not checked, the cel layers of the same cut are still checked, the opt-out), and `animecheck eval` on `evalset50_v8` gives the same recall as before (KNOWN_LIMITS.md).

**Step 38 (parallel branch): offline updates and the support bundle.**
Section 17: `updates.py`, `support.py`, `scripts/make_update.py`, the commands `update-install`, `update-status`, `update-rollback`, `support-bundle` and the two buttons of the page. Done when: `tests/test_updates.py`, `tests/test_support.py` and `tests/test_web_updates.py` pass (a valid package installs and applies, every kind of bad package is refused with nothing written, a licence cannot pass as an update, serial and minimum version, protected and unknown settings, rollback, a tampered installed update is ignored, the bundle holds only the allowed files and no studio data, the home folder is removed from the logs, both endpoints need the token, neither module makes a network call).

**Step 39 (parallel branch): false-alarm filter v0.**
Section 18: `falsealarm.py`, `scripts/eval_filter.py`, `check --false-alarm-filter`. Done when: `tests/test_falsealarm.py` passes (features, training, the threshold never loses an injected error on its training data, a shown flag is lowered and nothing is raised or added, model file round trip, feedback rows, off by default and numpy only, the CLI option) and the on / off numbers on `evalset50_v8` and a held-out production set are in KNOWN_LIMITS.md with a recommendation.

**Step 41: one command from a delivery to the report and the retake list.**
`animecheck run <delivery> --out DIR` (`animecheck/pipeline.py`): finds out what the delivery is (our cut folder, a PaintBucket-Character folder, an OpenToonz `.tlv` or a folder with one, a PSD delivery, TGAs, PNG / TIFF files; in that order when a folder holds several), converts it into a NEW cut folder with that format's adapter (`DIR/cut/`; a cut folder of ours is checked in place), runs every check and writes `DIR/report.html`, `report.json` and the retake list (`retake_list_ja.xlsx` and `.html` by default; `--lang`, `--format` as in `export-retake-list`). A PaintBucket folder gives one report folder per clip. The delivery is never written; the output folder must be new or empty and outside the delivery; a run that fails leaves no folder it made. Every refusal says what was found and what to pass, in Japanese and English, and an unexpected error is one calm line plus the log (never a stack trace). Odd input (checked by hand-made cases in `tests/test_run.py`): empty, hidden-only or unsupported folders, empty or fake picture files, a second format in the same folder (named in the output, not silently dropped), greyscale / indexed / 1-bit / CMYK pictures (refused, with the export advice), a picture that claims an absurd size, a `palette.json` that is not a colour model, Japanese and spaced folder names, Ctrl-C, a full or read-only disk (each a message, never a stack trace, and no half-written folder), and a heads-up when the estimated memory exceeds the machine's share. Footage goes to `check-video`; `.clip` is refused with the export advice (Section 4).
Done when: `tests/test_run.py` passes (each format detected; the whole chain per format with outputs present and the delivery byte-for-byte unchanged; a clean cut says 合格 and a broken one lists problems; the refusals above, a damaged file, an unexpected error, nothing left behind).

**Step 42: the Windows package, tested on a clean machine in CI.**
`.github/workflows/build.yml` (by hand): the `windows` job builds `Passato-windows.zip` (PyInstaller, now with PSD support: `.[web,psd]`), writes `Passato-windows.zip.sha256` (so a studio's IT can allow-list the zip by its hash) and a small PSD delivery; the `windows-clean-test` job then runs on a fresh windows-latest machine with no code checkout and no Python on the PATH (`scripts/ci_windows_smoke.ps1`): it checks the hash file against the zip, unzips into a folder with Japanese and a space in its name, runs `Passato.exe run` on the committed demo cuts (`cut_flagged`: 9 problems; `cut_pass`: 0), on an empty folder (refused with a message, exit 1, no output folder) and on the PSD delivery, and fails when anything crashes or the Japanese `report.html`, `report.json` and `retake_list_ja.xlsx` / `.html` are not produced. A console that cannot show a character (Windows western code page, redirected output) now prints `?` instead of stopping with UnicodeEncodeError (`cli._safe_streams`). The install guide for a studio PC is `docs/install_ja.md` and `.pdf`. No code-signing certificate is bought (SmartScreen is handled in the guide).
Done when: `tests/test_packaging.py` passes (the workflow has the hash file and the second job, the smoke script checks what the pilot needs, the build collects `psd_tools`, a `run` finishes with a cp1252 console) and the `Build apps` workflow's `windows-clean-test` job is green.

**Step 43: タイミング違い (7.22 TIMING_MISMATCH).**
`checks/timing.py` with `io/delivered.py`: the optional `delivered` key of `cut.json`, the matching of sheet changes to delivered changes with a running offset, JA / EN / ZH / KO / VI words, config thresholds. Done when: `tests/test_timing.py` passes (the matching on plain frame lists; a delivery that follows the sheet has no flags; a drawing held a frame longer is found with the two durations; an added frame is one shift and a frame-count flag, not a flag per later boundary; missing and extra changes; a delivery that never holds a picture, and a change too small to see, are not judged; video and image-folder deliveries; a missing path refused; unreadable frames said) and the clean synthetic cut, alone and with its own frames as the delivery, has zero flags at or above 0.6.

**Step 44: カット頭尻の1コマ残り (15.4 CUT_EDGE_FRAME).**
`video/checks/edge_frame.py`, the code in `config.py` (labels, messages, severity, thresholds), `video/schemas.py`, the runner and the words in JA / EN / ZH / KO / VI. Done when: `tests/test_video_edge.py` passes (a stray head frame and a stray tail frame found; both ends two flags; two odd frames, a black leader, a flat frame, a fade-in, a dissolve, a mid-clip odd frame, a join of two cuts and a clip too short are left alone) and clean footage has zero flags at or above 0.6 from this check (`eval-video` on 3 clean synthetic clips: 0).

**Step 45: 解像度・フレームレート違い (15.4 VIDEO_SPEC).**
`video/checks/spec.py`, `load_video_spec` in `video/context.py`, the code in `config.py` and the words in five languages. Done when: `tests/test_video_spec.py` passes (a matching clip, no spec, no `video` section and a spec of other keys say nothing; a wrong resolution and a wrong frame rate are one flag each with both values; only the given keys are compared; 24 against 23.976 and 29.97 against 30 are different; a fade at the start does not hide it; bad values are left out and noted; the report and the `check-video --profile` command carry it) and a matching clean clip has zero flags at or above 0.6.

**Step 46: インターレースの残り (15.4 INTERLACE_COMB).**
`video/checks/interlace.py` and `video/fullres.py` (a sequential full-size reader of sampled frames), the code in `config.py`, the words in five languages. Done when: `tests/test_video_interlace.py` passes (progressive clip: none; a fully interlaced clip: one flag with a box; a 2-in-5 telecine pattern: one flag listing only combed frames; a single combed frame at lower confidence; combed frames far apart: two flags; still hatching, film grain, sliding stripes and a vertical pan of line art: none; a clip under 8 frames; the block measure; the sampler and reader) and clean footage has zero flags from this check (3 clean synthetic clips and their libx264 re-encodes at crf 18, crf 40 and 60 kbit/s: 0).

**Step 47: ブロックノイズ・バンディング (15.4 BLOCK_BANDING).**
`video/checks/block_band.py` (with `video/fullres.py`), the code in `config.py`, the words in five languages. Done when: `tests/test_video_block_band.py` passes (the two measures on plain pictures; a clean textured clip, a flat-colour line-art clip and a clean synthetic clip silent; block noise made by quantising 8x8 DCTs is one flag; banding on a width and on a height gradient is a flag with the banded region; one blocky frame, a clip under 24 frames and a clip narrower than 480 px are not flagged) and clean footage has zero flags from this check (3 clean synthetic clips and their crf 18, crf 40 and 60 kbit/s re-encodes: 0; DCT-quantised blocks are flagged).

**Step 48: the free check (`intake`, `review`, `export-case`, `purge`, `cases`).**
`animecheck/case.py` and five commands for the workflow promised on the site: one cut, results the same day, footage deleted after. A case is a folder under the cases root (`~/Desktop/passato-data/cases`, `PASSATO_CASES` or `--root`), named by date and number (`20261116-01`: the studio's name is never in a path) with `case.json` (studio name, dates, kind, purge-by date), `delivery/` (a copy; the original is never touched), `run/` (the draft check: every flag, nothing reviewed, never sent), `send/` and, after the purge, only `counts.json`.
1. `intake <delivery> --studio NAME`: copies the delivery, runs the check (`run` for a cut, `check-video` for a clip), writes `case.json`, prints the **purge-by date (30 days)** and the purge command, warns when the cases folder is inside a cloud-synced folder (OneDrive, Dropbox, iCloud Drive, Google Drive), and opens the app's own review screen (`serve` straight into the cut for cels, `serve-video` for footage; `--no-review` skips it). One cut or one clip per case; a delivery of several is refused. A failed intake leaves no case folder.
2. Review: the screen's 正しい / 誤検出 buttons save next to the cut (`feedback.json`) or the report (`video_feedback.json`); `review <case>` opens it again.
3. `export-case <case>`: writes `send/` with **only the flags marked 正しい**: the Japanese report (`report.html` and `.json`, or `video_report.html`) and the retake list (`retake_list_ja.xlsx`, `.html`; `--lang`, `--format` as in `export-retake-list`). Flags never reviewed stop the export unless `--skip-unreviewed` (they are then left out, never sent); a case where every flag was a false alarm exports a 合格 report.
4. `purge <case>`: shows what will be deleted, asks (`--yes` skips it), deletes everything in the case folder except `counts.json` = `{version, app_version, month, kind, shown, counts: {code: {true, false, unreviewed}}, purged}`: no studio name, no file name, no picture, no case id. Refuses a case that was never exported (`--force` overrides), a folder without a `case.json` marker, and never follows a link out of the case. `cases` lists cases with status and the purge-by date, marking an overdue one.
Done when: `tests/test_case.py` passes (intake makes a case with an exact copy, a draft and a purge date 30 days out and the original unchanged; refusals leave no case; the review screen's own `/api/feedback` verdicts are what `export-case` reads; only confirmed flags reach `send/` and no false alarm does; unreviewed flags stop the export; a clip goes through the same steps; `purge` leaves only an anonymous `counts.json`, needs an export and a yes, never touches a folder that is not a case and never follows a link; the cloud-sync warning; `cases` marks an overdue case).

**Step 16: notes mode and live reload (developer only).**
`animecheck serve --demo --notes` adds a floating 「メモ」 button: click it, click any element, type a note, save. A note stores the screen, the element's CSS selector and visible text, a PNG crop of that area (in `ui_notes/`, drawn in the browser from the page's own DOM, no library), the text and a timestamp, in `ui_notes.json` at the repo root (git-tracked: no studio data). Notes show as numbered pins and can be edited, deleted, marked done with a one-line reply. In notes mode the page reloads itself when any UI file changes. `animecheck notes` prints the open notes. The Mac app starts with `--notes`. Never on without the flag: no endpoint and no script exist otherwise.
Done when: `tests/test_notes.py` passes (saving, editing, deleting, bad input refused, token required, page script only in notes mode, live-reload version changes with a UI file, the notes command, the Mac app flag).

**Step 17: practice pack (local only, never committed).**
`animecheck practice-import <cut>` takes the plain PNGs a person drew on (`<cut>/edit/frame_NNNN.png`, one per frame, exported by `animecheck.practice.export_edit_pngs`) back into a NEW folder `<cut>_edited`; the cut is never written. Each mark's pixels are classified by its ink colour: white erases line and paint, red / blue / green (the palette's trace colours) is a trace line, dark is a line, anything else is paint (and clears the line under it). A mark's ink is the pixel that differs most from the original and only pixels covered by at least half of that are used, so a feathered dot is one mark and not a ring of paint. Nothing is drawn by Passato. The pack itself lives in `~/Desktop/passato-data/practice/` (built by a script kept next to the data, from the PaintBucket-Character cuts): `cut_A_clean` (a cut with no flag at 0.6 or more, picked, not tuned), `cut_B_secret` (a real cel with the six mistakes WRONG_COLOR, MISSED_PAINT, DUST, LINE_GAP, TRACE_LEFT and WRONG_LAYER injected and each confirmed to be flagged; its answers are in `answers_SEALED.txt`; it has a real shadow layer made by moving the exact shadow-colour pixels of the paint, because WRONG_LAYER only exists for cuts with a shadow layer), `cut_C_mine` (with `edit/`), and `TESTGUIDE.md` in Japanese and English.
Done when: `tests/test_practice.py` passes (export, nothing drawn, each kind of mark on the right layer, original untouched, feathered dot, resized PNG refused, the command).

---

## 13. What to ask studios this week

Bring: the synthetic demo video, a one-page Japanese and Chinese explanation, an NDA template, a laptop with AnimeCheck installed.

Ask:

1. Which software do your finishing staff paint in? (RETAS PaintMan, Clip Studio Paint, Toon Boom Harmony, Photoshop, something in-house?)
2. What file format do finished cuts come back as? (PSD layers, TGA sequences, PNG, CLIP files, something else?)
3. How are layers named? Can we see one folder?
4. What does the colour model look like? (PSD with swatches, PNG, printed sheet?)
5. How does the timing sheet travel? (Paper scan, Excel, XDTS, inside the software?)
6. What are the three most common mistakes that come back as retakes?
7. How many retakes per episode from overseas finishing, roughly?
8. Who checks today, and how long does it take per cut?
9. Would you give us one finished cut under NDA so we can show you what we catch?

Write every answer in a shared doc the same day. The first two studios' answers decide which adapter gets built first.

---

## 14. Definition of done for v0

- [ ] Clean synthetic cuts produce zero flags across 10 seeds.
- [ ] Core checks meet precision and recall ≥ 0.9 on the eval table.
- [ ] Report opens offline, labels in Japanese, every flag has a correct overlay.
- [ ] No outbound client calls anywhere in the code (grep for `requests`, `urllib.request`, `httpx`, `socket.connect`: none). The local web UI only listens on 127.0.0.1, and its tests connect only to their own loopback server.
- [ ] Originals never modified (test: checksum before and after `fix`).
- [ ] README has the five commands and a 60-second demo video.
- [ ] Everything committed, no secrets, no AI attribution lines.

---

## 15. Video QC on finished footage (Step 26)

The cel checks (Sections 7 to 8) stay the core of the product: they read layers, which only exist before compositing. Video checks are a **second layer for finished footage** (an .mp4 or .mov that has come back from finishing, where there are no layers, only pixels over time). The same rules hold: local only, the original is never written, precision over recall (a flag only when the change is isolated in time and the neighbours agree), nothing is drawn or repaired (video has no fixes), every check is a class with tests and JA/EN labels.

### 15.1 Input and output
`animecheck check-video <file.mp4|.mov> --out <dir>` reads the file with OpenCV (no new dependency; H.264 and mp4v inside mp4 or mov) and writes, **only into `<dir>`**: `video_report.json` (clip facts, shots with timecodes, flags), a `crops/` folder with frames n-1, n and n+1 side by side for every flag with the problem outlined, and a thumbnail strip for the player. Analysis runs on a downscaled copy (width 320, kept in a temporary file that is deleted afterwards); boxes are mapped back to the file's own size. Timecodes are `HH:MM:SS:FF` at the file's frame rate. `animecheck inject-video` plants errors into a clean clip (15.9). Clips that cannot be read, or have fewer than 3 frames, are reported in both languages and nothing is written.

### 15.2 Shots
A cut between shots is the frame where the colour histogram distance (Bhattacharyya on a 8x8x8 HSV histogram) to the previous frame exceeds 0.45 **and** exceeds 4 times the median of the distances in the previous 12 frames, **and** the frames two and three before it are far from it too and the frames two and three after it stay close to it (a single odd frame, or a flash or effect of up to three frames, is not a cut: that is a pop, a blank or an effect, and the frame after it is not a cut either). Shots shorter than 3 frames are merged into the previous shot. The report lists every shot with start and end frame and timecode. A check never looks across a shot boundary: frames n-1, n, n+1 must all be in one shot.

### 15.3 Alignment
Inside a shot each frame is aligned to its neighbours with Farneback optical flow (OpenCV, on the 320-wide grey) so that camera moves and ordinary animation do not count as errors: the flow from n to n-1 and from n to n+1 is computed, the neighbours are warped onto n (**P**, **Q**), and the checks look at what is left over. Frames that are near-identical (mean absolute difference below 0.6 of 255) are one **picture** (a drawing held on twos or threes); checks compare pictures, so a hold is judged once and a two-frame run of the same picture counts as isolated. A picture next to a blank frame is not compared (BLANK_FRAME's finding). A pixel where P and Q **agree** (their difference is below the limit of the check) and n differs is an isolated change. Where P and Q disagree, motion is real and nothing is flagged.

### 15.4 Checks
Codes: COLOR_POP (色パカ), ELEMENT_DROP (素材抜け), JITTER (ガタつき), FRAME_DUP_DROP (コマ重複・コマ落ち), BLANK_FRAME (空白フレーム), CUT_EDGE_FRAME (カット頭尻の1コマ残り), VIDEO_SPEC (解像度・フレームレート違い), INTERLACE_COMB (インターレースの残り), BLOCK_BANDING (ブロックノイズ・バンディング). Each is its own class in `animecheck/video/checks/` with `run(clip) -> list[VideoFlag]`, and is judged on three consecutive frames of one shot (n-1, n, n+1) unless stated. A change that lasts two frames (n and n+1 differ, n-1 and n+2 agree) counts as isolated for COLOR_POP and JITTER. Display threshold 0.6 as in 7.

* **COLOR_POP.** On the 3x3-block-merged grid (24 px cells at the analysis size), a region of at least 1.5% of the frame whose mean colour in n is more than 12 ΔE (CIE76 in Lab) away from both P and Q, while P and Q differ by less than 4 ΔE there, and whose **structure stays** (the region's edge strength is between 0.6 and 3 times its neighbours' (below 0.6 is ELEMENT_DROP; an element that appears or goes is not a colour change)). Confidence 0.8 (0.7 for a 2-frame run). A whole-frame change is judged the same way but capped at 0.55 (a flash is usually intended; Step 27 handles effects properly).
* **ELEMENT_DROP.** A region of at least 1.5% of the frame where P and Q agree in colour (below 6 ΔE), both have structure (edge density at least 0.05) and the weaker of the two has at least 60% of the stronger one's edges (both neighbours show the element), while n at the same place has less than 60% of that edge density: the element is gone. The mean colour is not asked to change (removing a small element leaves the mean almost as it was). Confidence 0.8.
* **JITTER.** Block-wise median flow from n to n-1 (**fp**) and from n to n+1 (**fq**): for steady motion fp is about minus fq; a picture out of place has both pointing the same way. A block counts when it has texture, |fp + fq| is at least 10 px (analysis size; a displacement of about 1.6% of the frame width), |fp - fq| is below 35% of |fp + fq| (the neighbours agree where the content really is) and, after warping, the block matches both neighbours (mean grey difference below 20): the flow must be a real correspondence. A jump is a layer displaced with its content unchanged, so the 10th percentile of that difference over the moved blocks must be under 9; a redrawn pose or a moving character reads higher and the flag is capped at 0.5, as is any jump while the picture itself moves faster than 4 px per frame. Regions of at least 1.5% of the frame are flagged, 0.8. A JITTER box that lies at least half inside a COLOR_POP or ELEMENT_DROP box (grown by 60% of its short side) on the same frames is dropped (a recoloured or emptied region confuses the flow; the other flag already explains it). When at least half of all trackable blocks moved the frame itself jumped: one whole-frame flag, 0.6.
* **FRAME_DUP_DROP.** Per shot, the cadence is the most common picture hold length; duplicates, drops and skipped steps are judged against it and only when the shot is regular (15.5). Confidence 0.65 for a duplicate or drop, 0.6 for a skipped step. Deliberate holds are never flagged.
* **BLANK_FRAME.** A frame whose grey standard deviation is below 2.0 (uniform) while both neighbours have standard deviation above 8: black (mean below 16) 0.9, any other uniform colour 0.8. First and last frames of the clip and of a shot are not judged (a fade or black leader is intended).
* **CUT_EDGE_FRAME (カット頭尻の1コマ残り), Step 44.** One frame of another picture left at the very start or end of a cut (`video/checks/edge_frame.py`). Only the first and the last frame of the clip are examined. The frame is flagged when all hold: it and the three frames after it (before it, at the tail) are pictures (grey standard deviation at least 8: a black, flat or nearly flat frame is a leader or a fade); its colour histogram is a hard cut away (Bhattacharyya distance at least 0.45) from each of those three frames; and those three frames agree with each other (distance below 0.25: one steady picture, so a fade or dissolve at the edge and fast action do not count). Two or more odd frames are not "one frame" and are left alone; a clip under 12 frames is not judged; transitions (15.5) suppress it. Confidence 0.75, severity high, no box. Inside an episode file a stray frame at a join looks like one more frame of the shot before it and is not detectable from the picture alone, so joins are not examined.
* **VIDEO_SPEC (解像度・フレームレート違い), Step 45.** The clip's resolution and frame rate against the studio's spec (`video/checks/spec.py`). The spec is `video.width`, `video.height` and `video.fps` of the `studio_profile.json` given to `check-video --profile` (or `check_video(profile=...)`); any of the three may be left out and only what is given is compared; a value that is not a positive number is left out and noted. **No spec, no flag**: there is nothing to compare against. The frame rate is compared to a relative 0.05% (`VIDEO_SPEC_FPS_TOLERANCE`): 23.976 (24000/1001) matches 23.976 and not 24, 29.97 not 30 (different standards). One flag per property, on frame 0, no box, confidence 0.95, severity high; a fade at the start does not suppress it (the footage context ignores this code).
* **INTERLACE_COMB (インターレースの残り), Step 46.** Comb-like interlace artefacts left in the frames (`video/checks/interlace.py`, `video/fullres.py`). The 320 px analysis store is too small for pixel-line artefacts, so up to `VIDEO_COMB_SAMPLES` (240) frames are read again at the file's own size, once and in order, each with its predecessor. Per block (16 px wide below 640 px frames, else 32; half as many field rows), the mean grey difference between a line and the line below it (the other field, `a`) is compared with the mean difference between a line and the next line of its own field (`w`). A block is **combed** when it moves (mean difference to the previous frame at least 4), its fields differ (`a` at least 6) and `a >= 3 * (w + 0.5)`. A frame is combed when at least 3 moving blocks are combed and they are at least 20% of the moving blocks. Combed frames within 12 frames of each other are one flag (a telecine pattern of two combed frames in five is one flag): frames = the combed sampled frames (at most 60), box = the combed blocks of the first one, confidence 0.8 for two or more combed frames and 0.7 for one, severity medium. A still picture with horizontal hatching, film grain, fine horizontal line art and a vertical pan of line art are not combed (they fail the ratio, the motion or the block count).
* **BLOCK_BANDING (ブロックノイズ・バンディング), Step 47.** Visible block noise or colour banding (`video/checks/block_band.py`), read at the file's own size from up to 120 sampled frames (`video/fullres.py`). **Block noise:** per frame, the steps between neighbouring pixels of 2 to 24 grey levels (a one-level step is a plain gradient; larger ones are picture edges) are averaged per column and per row and folded onto an 8 and a 16 pixel period; the frame has block noise when the strongest phase is at least 2.0 times the rest **and** averages at least 1.0 grey level over the frame (a smaller step cannot be seen). Clean footage on a Mac measured 1.0 to 1.2 and libx264 at crf 40 and 60 kbit/s 1.4 to 1.5 (so moderate compression is not flagged, only clear block noise: DCT-quantised blocks measure 10 and up); the default OpenCV mp4v encoder on Linux and Windows is blockier than the macOS one and must stay below the threshold. The flag says its measured ratio and step. **Banding:** a row (or column, every second one read) is a staircase when it has 4 or more steps, at most W/6 changes, none larger than 2 grey levels, at least 80% of them in one direction, and a median flat run of at least 10 pixels; a frame is banded when at least 15% of its rows or columns are. Flat colour, cel outlines, texture and film grain are not. A run of at least 4 flagged sampled frames within 12 frames of each other is one flag per kind (block noise: no box; banding: the banded rows or columns as the box), confidence 0.7, severity medium. Clips under 24 frames, and clips narrower than 480 px (`VIDEO_BLOCK_MIN_WIDTH`), are not judged: at 128 to 320 px every encoder's own 8 to 16 px grid is a large part of the picture (a clean-looking 320x180 clip written twice with OpenCV's mp4v scores like heavy compression), and studio deliveries are 720p and up.

### 15.5 Footage context (Step 27)
Finished footage is full of things that look like errors and are not: flashes, impact frames, smears, fades, title cards, logos, deliberate holds. **Precision first: a check never flags something the footage itself explains.** A `Context` is built once per clip (`animecheck/video/context.py`) and the runner uses it; a flag that falls in a context is dropped (transitions, overlays, ignore boxes) or capped below the display threshold at 0.5 with a note (effects). Thresholds were set on one trailer (Demon Slayer) only; two other trailers are held-out checks.

* **Transitions (crossfade, dissolve, fade to or from black or white).** On 32x18 grey thumbnails, frame i is a transition frame when, for some window k of 3 to 16 frames, it is within a small error of the straight blend (1-t)·A + t·B of the frames k before and k after, while A and B differ clearly (a fade is a blend with black or white and is found the same way). Flags on transition frames are dropped. BLANK_FRAME already needs the same scene on both sides, so a fade through black is never blank.
* **Intentional effects.** Effect frames: (flash, impact, lightning) the mean luminance or the share of near-white pixels jumps from the median of its neighbours, or a run of one to three frames whose whole picture is unlike both sides (by more than 25 grey levels on thumbnails) while the sides agree (an inverted or white impact frame); (strobe) three or more luminance jumps that alternate in sign; (smear) edge density falls below 70% of both neighbours while the picture moves a lot; (sparkle) small bright regions appear that are brighter than both neighbours. A frame within one frame of an effect frame is an effect context. COLOR_POP, ELEMENT_DROP and JITTER in an effect context are capped at 0.5. A COLOR_POP whose change is mostly light (the luminance part of the ΔE is at least 70% of it, for a change under 45 ΔE), whose region is brighter than both neighbours by 4 L* or more and with 6 more chroma where they are dark (L* under 35: light and colour added in the dark, a glow, a flare, a sparkle) and the change is under 45 ΔE (a larger change is a recolouring), or that happens while the whole picture moves faster than 4 px per frame (the neighbours cannot be lined up) is capped at 0.5 too, as is a flag in a frame whose own change from its neighbours is more than 4 times the shot's median (a violent frame). **Camera shake:** three or more JITTER flags within 24 frames are one shake and are all capped at 0.5.
* **Cadence (timing).** The shot's cadence is the most common hold length of its pictures. FRAME_DUP_DROP judges a shot only when there are at least 16 interior pictures and all but one (or all but 5%, if that is more) are held for the same number of frames (mixed timing is the norm in TV anime and is left alone). A picture held exactly one frame longer than the cadence is a duplicate (0.65); held one frame shorter (cadence 2 or more) is a dropped frame (0.65). **A hold of two or more frames longer than the cadence, and any picture held 5 frames or more, is a deliberate hold (held explosion, title card, logo) and is never flagged.** A skipped step in a shot on ones needs evidence against the shot's own cadence: the shot is regular, the six steps around it agree among themselves (coefficient of variation at most 0.2, each at least 1 px) and the step is 1.8 to 2.2 times their median; eased motion and fly-throughs, whose steps change smoothly, fail this and are not flagged. Anything weaker is not flagged. A duplicate in a shot on ones needs the same steady-motion evidence (a pose held for a frame looks identical to a duplicate); in shots on twos or more the cadence alone is the evidence.
* **3:2 pulldown.** At 29.97 or 30 fps, when one duplicate picture recurs with period 5 (phase fixed) over at least 80% of the 5-frame windows of a shot, those frames are pulldown duplicates: their extra frame is removed from the hold length before the cadence is judged and they are never flagged.
* **Static overlays and ignore zones.** Per shot of 12 frames or more, over up to 24 sampled frames: a pixel is a *stroke* when it lies on a strong edge of the shot's median picture and its robust temporal spread (the interquartile range divided by 1.35) stays under 2.5 grey levels; a moving picture has none, text and logos have many. Blocks with at least 4% stroke pixels, joined into lines and shapes, are a static overlay (logo, subtitle, credit), but only in a shot whose other blocks do change (median block spread of 8 or more; a calm held picture is a hold, not an overlay). Flags whose box lies at least half inside an overlay are dropped. A studio can also list `video.ignore_boxes` in `studio_profile.json`: `{"x", "y", "w", "h"}` in the file's own pixels, optionally `"from_frame"` and `"to_frame"`; `check-video --profile <studio_profile.json>` reads them. An ignored box is excluded the same way.
* **Compression.** The checks are compared on analysis-size block means and warped neighbours, never single pixels. A low-bitrate re-encode of a clean clip must stay at zero flags at or above 0.6 and keep the injected recall within 20% (tests re-encode with JPEG round trips and, where ffmpeg exists, x264 at 300 kbit/s).
* **Speed.** One decode pass; flow is computed only for pictures that have a distinct picture on both sides (near-identical frames are merged first) and only for the checks that need it. A 24-minute 1080p episode must finish in under 15 minutes on this Mac: measured per second of footage on a real trailer and extrapolated (no 24-minute run is made).
* **Output.** `check-video` also writes `video_report.html` (the episode report: clip facts, shots with timecodes, every flag with its timecode, label, confidence and crop, Japanese by default) and `retake_list.csv` (リテイク表: no., timecode, frame, shot, code, label JA and EN, confidence, severity, message, an empty 判定 column; UTF-8 with BOM so Excel opens it). `animecheck export-retakes <report folder> --out file.csv` writes it again. The player has 正しい / 誤検出 buttons on every flag, saved to `video_feedback.json` in the report folder; `export-feedback` on a report folder writes one JSONL line per judged flag with its crop.

### 15.6 Test footage
The repo never contains footage. `~/Desktop/passato-data/video/` holds **synthetic clips** made from the production cel generator (`animecheck make-clips`), with their own provenance note (`SOURCES.md`: generated by AnimeCheck, no third-party material). Morevna Project episodes (CC BY-SA 4.0, morevnaproject.org) are the planned real footage; they were unreachable on 2026-11-14 and nothing was downloaded. If they are downloaded, `SOURCES.md` records title, URL, licence and date, and `serve-video --credit "..."` shows the attribution under the player wherever a Morevna frame is shown. `~/Desktop/passato-data/video/real/` is for the owner's own real clips: internal tests only, never committed, never used in the demo; every run on it is reported separately.

### 15.7 Report and player
Shots, flags and timecodes go to `video_report.json`. The web UI has a video view: play and pause, frame stepping (left and right), a timeline with a marker per flag (colours as in 7), and a click on a marker shows frames n-1, n and n+1 side by side with the problem outlined. Japanese is the default.

### 15.8 Eval and clean test
Clean footage (synthetic clips with real camera moves and animation on ones and twos): zero flags at or above 0.6 is a required passing test. Injected eval: 20 errors per clip with an answer key; recall and precision per code. A flag hits when code matches, a frame of the flag is a frame of the error and, where the error has a box, the boxes overlap by at least 30% of the smaller.

### 15.9 Injector
`animecheck inject-video <clean> --out <file> --errors 20 --seed N` writes the damaged clip and `<file>.truth.json`. Errors: COLOR_POP (a region hue-shifted for 1 to 2 frames), ELEMENT_DROP (a busy region filled in from its surroundings, so its edges are gone), JITTER (the whole frame, or a region, moved by 3 to 5% of the frame width for the frames of one picture), FRAME_DUP_DROP (a frame duplicated over the next, or removed with the sequence closed), BLANK_FRAME (a frame replaced by black or a flat colour). Injection never touches the first or last 3 frames of a shot, and errors are at least 12 frames apart.

---

## 17. Offline updates and the support bundle (Step 38)

Both are the person's own action on their own computer. The app makes no network call for either: an update arrives as a file somebody hands over, and the support data is a file the person saves and chooses whether to send.

### 17.1 Update from file
`animecheck update-install <file.passato-update>` (and the page's 「更新ファイルから更新…」 / Update from file… button, which posts the file's bytes to `/api/update-install`) installs a signed update package (`animecheck/updates.py`). The package is a zip: `update.json` (the signed description: format, id, `serial`, `min_app_version`, issue date, notes in ja / en / zh, and every file's name, size and SHA-256) and the files it lists. The signature is Ed25519 over the canonical JSON of the description, with the prefix `passato-update-v1\n` so a licence (Section 16) can never pass as an update; the key is the issuer's, whose public half is `licence.PUBLIC_KEY_HEX`. `scripts/make_update.py` signs on the issuer's computer and refuses to sign a package the app would refuse.

Everything is checked before anything is written; a failure names the reason in Japanese and English and installs nothing: a damaged zip or bad CRC; entry names that are not plain file names (no folders, no `..`, no absolute paths, no backslashes, no duplicates); sizes (1 MB a file, 5 MB in all); the signature; the format number; that no entry is missing from or extra to the signed list; each file's size and hash; `serial` higher than every installed one (an older package cannot be installed over a newer one); `min_app_version` not above this app's; and each file's content.

An update may carry data only, so it works in the packaged app and cannot run code. Two files are allowed: `config_overrides.json` (`{"NAME": number}`: a new value for an existing upper-case numeric constant of `animecheck.config`, of the same kind (a whole number for an integer setting); `REPORT_MIN_CONFIDENCE`, `VERSION` and `DEFAULT_TOLERANCE_DELTA_E` can never be changed) and `labels.json` (new wording for entries that already exist in `CODE_LABELS` or `CODE_MESSAGES`, in a language that already exists). A new version of the program itself is not an update package: a packaged app cannot replace itself safely, so that is a new installer.

Installed updates live in `<settings>/updates/<serial>/` (the folder of the licence file; `ANIMECHECK_SETTINGS_DIR` overrides it) with `active.json` naming the one in force. At the start of every command the app applies the active update after verifying it again (signature and every file's hash); one that does not verify is ignored and logged, never fatal. `update-rollback` makes the previous update (or none) active and deletes nothing; `update-status` lists them.

### 17.2 Support bundle
`animecheck support-bundle --out file.zip` (and the page's 「サポート用データを書き出す」 / Write support data button, a download from `/api/support-bundle`) writes one zip (`animecheck/support.py`) holding only: `README.txt` (what is and is not inside, in Japanese and English), `system.json` (app version, OS, Python, library versions, CPU and memory, the names (not values) of `ANIMECHECK_*` variables that are set), `settings.json` (the licence's state, id, studio, plan, dates and features, never its signature; the active update and what it changed), `updates.json` (installed updates' ids and notes) and `logs/` (the app's rotating log, up to 5 files). Never: pictures, cut folders, drawings, timesheets, palettes, reports or any other studio file. The home folder and user name are replaced by `~` and `<user>` in everything written; cut folder names stay in the log and the README says so. The app never sends the file.

---

## 18. False-alarm filter v0 (Step 39)

A small learned filter that can lower the confidence of a flag that looks like a false alarm. **Off by default.** It is not one of the checks and `run_all` never calls it: `animecheck check --false-alarm-filter MODEL.json` turns it on for one run (`animecheck/falsealarm.py`; the module is not even imported otherwise). Numpy only: no new dependency.

- **Effect.** Only a flag that would be shown (confidence at or above 0.6) can be touched. If the model's probability that the flag is right is under the model's threshold, the flag moves to the low-confidence list (confidence at most 0.5, severity low, and its messages say it looks like a false alarm). Nothing is deleted, no confidence is ever raised, no flag is added, no pixel is read for anything but the crop.
- **Features** of one flag: its confidence; which check raised it (one-hot) and that times the confidence; whether it has a box and the box's log width, height, area and aspect; and statistics of the crop of the report's picture around the flag (box plus context, the crop `export-feedback` writes): mean brightness and its spread, ink share, not-paper share, edge density, distinct colours, saturation, crop size. The same function reads a row of a `feedback.jsonl` and a flag of a cut.
- **Model.** Logistic regression on standardised features, L2, classes balanced, full-batch gradient descent with momentum; the model is a JSON file (`Model.save`) that lists its feature names and refuses to load against a different list.
- **Threshold.** The highest value at which no injected error of the training data loses all its flags (each error's best flag keeps its probability above the threshold): a recall loss on the data the model learned from is never accepted.
- **Training data.** Synthetic evals (every flag of the broken cuts, labelled by whether it hits an injected error, `scripts/eval_filter.py build`) plus any `feedback.jsonl` (正しい = right, 誤検出 = false alarm; each row counts as its own cut).
- **Measurement and recommendation.** `scripts/eval_filter.py report V8.jsonl PROD.jsonl` prints precision and recall at the display line with the filter off and on, for (1) the first eval set by cross-validation (cuts dealt into folds, every cut judged by a model that never saw it) and (2) a held-out set judged by a model trained on the first. It recommends turning the filter on only if precision rose and recall did not fall on both. The result of the first run is in KNOWN_LIMITS.md.

---

## Appendix A: CLAUDE.md

```
# AnimeCheck

Read SPEC.md before any task. It is the source of truth. If a task conflicts with SPEC.md, stop and ask.

## Rules
- Local only. No network calls, no telemetry, no cloud SDKs. If a dependency phones home, do not add it.
- Never generate pixels. Checks flag. Fixes are deterministic and listed in SPEC.md Section 8 only. No inpainting, no ML drawing, ever.
- Never modify original files. All outputs go to a new folder.
- Precision over recall. A false alarm is worse than a miss. When unsure, lower confidence; do not flag.
- One format: the v0 cut folder in SPEC.md Section 4. Real formats come through adapters in animecheck/io/adapters/.
- Every check is a class in animecheck/checks/ with run(cut) -> list[Flag], and has unit tests on tiny hand-made images plus the synthetic cut.
- Zero flags on a clean synthetic cut is a required passing test. Never weaken it to make a check pass.
- Labels and messages exist in Japanese and English (config.py label dictionaries). Japanese is the default in the report.
- Python 3.11+, type hints everywhere, pydantic for all data shapes. Dependencies only: numpy, opencv-python-headless, Pillow, scikit-image, pydantic, typer, jinja2, pytest. Ask before adding anything else.
- Run `pytest` before saying a step is done. Report which "done when" criteria pass and which fail.
- Commit messages: one line, imperative. No AI attribution, no session links.

## Workflow
- Start each session by stating which Step of SPEC.md Section 12 we are on and listing the files you will touch.
- Build one step at a time. Do not start the next step until the current one's "done when" passes.
- When SPEC.md is wrong (a threshold, a format detail), say so and propose the change to SPEC.md first, then code.
```

---

## Appendix B: Japanese labels for the report

| Code | Label (JA) | Short message (JA) |
|---|---|---|
| WRONG_COLOR | 色違い | 色指定と異なる色が塗られています |
| MISSED_PAINT | 塗り残し | 塗られていない箇所があります |
| DUST | ゴミ | 不要な点が残っています |
| LINE_GAP | 線切れ | 線が途切れています |
| WRONG_LAYER | レイヤー違い | 別のレイヤーに塗られています |
| FRAME_ORDER | 番号違い | タイムシートと動画番号が一致しません |
| REGISTRATION | ズレ | 位置がずれています |
| FLICKER | ちらつき | 同じカット内で色が変わっています |
| TRACE_LEFT | 色トレス残り | 色トレス線が残っています |
| SEMI_TRANSPARENT | 半透明の塗り | 塗りが半透明になっています |
| LINE_COLOR | 線の色違い | 指定にない色の線があります |
| ALPHA_HOLE | 透け・はみ出し | 塗りに透けた穴、または塗りのはみ出しがあります |
| CANVAS_SPEC | 規格違い | キャンバスが納品規格と違います |
| NAMING | 命名規則違反 | 名前が命名規則に合っていません |
| LAYER_COUNT | レイヤー数の不一致 | レイヤーの数がタイムシートと合っていません |
| SHAPE_JUMP | 影・ハイライトの形飛び | 影やハイライトの形・位置がこの動画だけ前後と合っていません |
| WRONG_VARIANT | 色変え違い | このカットの色変え（指定の色セット）と違う色セットで塗られています |
| REUSE_MISMATCH | 兼用違い | 兼用セルが元のカットのセルと違います |
| HOLD_BROKEN | 止め違い | 止めのはずの間に絵が変わっています |
| OFF_MODEL | 作画崩れの疑い | キャラクターの形がこの動画だけ前後と大きく違います（線画の他の部分は一致） |
| COLOR_POP | 色パカ | 領域の色が1〜2コマだけ変わっています |
| ELEMENT_DROP | 素材抜け | 前後のコマにある素材がこのコマだけ消えています |
| JITTER | ガタつき | 画面の一部がこのコマだけ位置ずれしています |
| FRAME_DUP_DROP | コマ重複・コマ落ち | 撮影のコマ打ちと合わないコマがあります |
| BLANK_FRAME | 空白フレーム | 黒または無地のコマが挟まっています |

Confidence words: ≥ 0.9 確実, 0.7 to 0.9 おそらく, 0.6 to 0.7 要確認.

Severity words: high 要リテイク, medium 要修正, low 確認推奨.

Have your co-founder check every label before a studio sees the report.

---

*Version 0 spec, 11 November 2026. Change the spec first, then the code.*

**Step 37: video robustness round 2.** The most common false-alarm cause on the real trailers (REAL_FOOTAGE_LOG.md) is an effect (lightning, a flash, a speed-line burst, an energy glow) read as a mistake. What separates them: a planted or real slip (a colour patch, a gap, a missing element, a jump) leaves the rest of the picture alone, an effect changes it too. `Triplet.disturbance(box)` is the 90th percentile of the smaller ΔE to the two neighbours over the valid blocks outside the finding's box (grown by 2 blocks); measured 0.6 to 3.5 on planted mistakes, 8.9 to 51 on effects. A COLOR_POP, ELEMENT_DROP or JITTER finding above `VIDEO_DISTURBANCE_MAX` (6.0) is capped at `VIDEO_EFFECT_CAP` (below the display line, severity low, with the note 演出の可能性). Whole-frame findings are not touched.
**Step 38: TV-vs-BD harness (15.10).** `animecheck tvbd TV BD --out dir` (or a folder of `name_tv.mp4` / `name_bd.mp4` pairs): two versions of the same footage give the answer key for free, since every place they differ beyond encoding noise is a fix somebody made. (1) The BD frames are matched to the TV frames by a constant offset (thumbnails, up to 48 frames) refined by one frame either way, never backwards. (2) Per pair the BD frame is moved onto the TV frame by phase correlation (up to 6 px) and the blocks whose Lab ΔE exceeds `TVBD_DE` (14, encoding noise stays below about 6) are found. (3) The same place on consecutive frames, and the pieces of one mistake that lie within 60 px of each other, are merged into one *fix*. (4) `check-video` runs on the TV version and each shown flag (0.6 or above) is matched to a fix (within one frame, box overlap 0.3 of the smaller box). The result is `tvbd_report.json`: fixes, how many a flag lies on (by code), the missed fixes, and flags on no fix (not necessarily false: the studio may have left that one). Not handled: a different frame rate, a different cut of the film, a different crop beyond 6 px.
**Step 39: timesheet importers.** `animecheck import-timesheet SRC --out <cut folder or file>` reads a timesheet from `.csv`, `.tsv`, `.xlsx` (standard library only, via the colour-sheet reader) or the text `.xdts` / `.tdts` and writes `timesheet.csv` (`io/adapters/timesheet_import.py`). Column mapping is flexible: the header row is the first one with a frame heading (フレーム, コマ, frame, No., 帧) or, failing that, the first with two or more non-number headings; every other headed column is a layer, and `A`, `Aセル`, `A 原画` or `Layer A` become the layer `A` (other headings are kept and reported). Cells: `12` becomes `0012`; hold marks (`-`, `|`, `↓`, `〃`, `ー`, `=`) repeat the drawing above; `×`, `x`, `空` are empty; a blank cell is empty on a sheet that repeats numbers on every frame (our own format) and a hold on a traditional sheet that writes a number only where it changes (decided from the sheet, or `--blank empty|hold`). The mapping, the blank rule and every odd cell, repeated or skipped frame are returned as warnings; `frame_col` and `layer_cols` override the detection in code. A TDTS is read only when it is the text format (the XDTS first-line string); anything else is refused.
**Step 40: version compare view.** `animecheck compare A B` (or the page `/compare`, `#a=…&b=…` preloads it) shows two versions of the same cut (two v0 cut folders) or shot (two video files) frame by frame: side by side, overlaid with an A-to-B slider, blinking (650 ms), or as a difference picture (A in grey, the differing pixels in red); `←` `→` step through the changed frames, `S` `O` `B` `D` switch mode, Japanese / English / Chinese. A difference is a pixel whose Lab ΔE between the two pictures exceeds `COMPARE_DE` (10); differences are closed up, boxed if they cover at least 0.04% of the picture and listed per frame with their share. Frames are compared by number (a cut: the camera view of that frame; the second picture is resized onto the first); a frame only one version has is listed as "only in A / B". A cut is never compared with a video. `--list` prints the changed frames and stops. Both versions are only read. Routes: `/api/compare/open`, `/api/compare/frame` (token required).
