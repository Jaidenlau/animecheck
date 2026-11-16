# Known limits

Things the checks do not do well on the synthetic evalset (`animecheck make-evalset --seeds 50 --errors 20 --presets rotate`,
then `animecheck eval`) and on real-looking input, left as they are on purpose. **All of them need real studio cels before they can be
tuned honestly:** tuning further on synthetic art would fit the generator, not anime. Order of the sections: what real
screenshots showed, then the numbers per check.

## Real-screenshot test findings (DUST, LINE_GAP, MISSED_PAINT)

What was tried: 11 real anime screenshots (local test data, never committed) were turned into approximate one-drawing cuts with
`animecheck from-frame` (lines and flat paint are extracted from the picture) and run through the checks. These are not studio
cels and the conversion is itself an approximation, so read the numbers as "what real texture does", not as a score.

* **DUST fires on soft texture.** On three converted frames with injected errors: 1,091 DUST false alarms, and 1,133 flags at or
  above 0.6 on the three clean frames (114, 165 and 854). Over all 11 frames the checks raised 11,592 flags at any confidence,
  11,000 of them DUST. Film grain, brush texture, soft shading and anti-aliasing leave many small isolated marks that look like
  specks, far from any line a speck must keep clear of.
* **LINE_GAP fires on soft texture.** 42 false alarms on those three frames (592 flags at any confidence over all 11): broken
  thin edges and texture strokes look like a line cut in two. One of the three injected gaps was found.
* **MISSED_PAINT needs closed shapes.** 0 of 3 injected holes were found. The check looks for unpainted areas fully enclosed by
  line art; a screenshot has few closed outlines (lines fade out, shapes are bounded by colour change, not ink), so there is
  almost nothing enclosed to judge.

What it means: on real cels the display threshold will not keep these checks quiet by itself. Studio line art is cleaner than a
screenshot, but how much cleaner is exactly what real cels will show. Needs real studio cels (PSD or TGA layers with real line
art) to set DUST's and LINE_GAP's limits and to learn whether closed shapes are the norm.

## MISSED_PAINT without transparent-region masks

Numbers: with masks precision 0.97, recall 0.90, 0 flags at or above 0.6 on clean cuts. `eval --no-masks` (the heuristic of
SPEC 7.2 step 5 alone): precision 0.92, recall 0.82, 8 false alarms, 8 flags at or above 0.6 on clean cuts (cut_010: 2,
cut_020: 3, cut_032, cut_042, cut_050: 1 each), 21 below it.

Why: an enclosed unpainted area bordered by one part is a hole (0.95); one bordered by two or more parts is probably background
showing through (0.5). The border rule cannot tell a hair-and-shoulder pocket from a genuinely missed region that happens to
sit between two parts, so it misses real ones (recall) and still calls some pockets holes (false alarms).

Reason it stays: **needs real studio files.** The authoritative answer is the transparent-region mask (SPEC 4), which in a studio
comes from the 色指定 or a painted reference frame. Tuning the border rule further on synthetic art would fit the generator, not
anime.

## REGISTRATION

Numbers: precision 0.92, recall 0.11 (12 of 113 injected shifts found), 1 false alarm, 0 on clean cuts. On the 10-cut evals of
the gradients, aa_lines and resized presets recall is 0.19, 0.18 and 0.18 (4 of about 21 each), precision 1.00. Expect recall of
about 0.11 to 0.19 until it is tuned on real registration errors.

Why: the jump-and-jump-back rule (SPEC 7.7) is built to stay silent on real motion. The injector's 3 to 12 px shifts are far
below what it can separate from smooth movement, and shifts on the first or last drawing, or on a bouncing ball's y axis, cannot
be seen at all (SPEC 7.7 says so).

Reason it stays: **needs real studio files.** Real registration errors (punch-hole misalignment, a drawing scanned crooked) look
different from an injected translation, and real cuts show what normal motion does to the rule.

## LINE_GAP

Numbers: precision 1.00, recall 0.47 (52 of 111 injected gaps found), 0 false alarms, 0 flags at or above 0.6 on clean cuts,
3 below it.

Why: a gap shows at display confidence only when the paint shows it (0.9) or when both ends are blunt and in line (0.75, SPEC 7.4
steps 5 and 6). Only 34 of the 111 injected gaps leak paint, and the blunt rule is limited to ends within 0.5 px of one line,
because the nearest look-alike in clean art, a hair edge cut by a tip opening, sits at 0.7 px. Gaps with tapering or offset ends
stay at 0.4. Loosening the limit finds more injected gaps and flags that clean cut.

Reason it stays: **needs real line art.** Telling a tapered tip that stops short from a real break is a drawing judgement the
generator's strand edges cannot teach; real cuts will show how often each really happens.

### LINE_GAP on resized art (recall 0.10) and one open-tip false alarm

* **Recall 0.10 on `resized` cuts** (2 of 21 injected gaps found), against 0.33 on a plain 10-cut set and 0.29 on `aa_lines`.
  Precision 1.00 and 0 flags at or above 0.6 on clean cuts. The gap candidates are found on resized art; they stay at 0.4 because
  the blunt-ends rule (0.75, ends within 0.5 px of one line) never fires: soft lines make the skeleton ends wobble by 1.5 to 3.6 px.
  Loosening that limit is the same trade as above (it finds more gaps and flags the clean tip look-alikes). Not changed.
* **Open tip, `resized` + `hair_strands`: a 0.9 false alarm, fixed for seed 1 (Step 13), not for seed 6.** Seeds 1 and 6 at 1280x720 (drawing A_0004 of four; the
  other three drawings are clean) each give one LINE_GAP at 0.9. A tapering strand tip sits next to a long outline; the resize
  merges the strand's two edges into one skeleton end and leaves a short skeleton spur on the outline, the two ends face each
  other, and the paint shows a break (consequence, 0.9). In plain art the two edges stay apart and the tip is recognised as open.
  Tried, within the rule "only lower confidence for open tapering tips": a tapering end (width ratio under 0.8) more than 4 px
  out of line with the other end scores 0.4. It fixed seed 1 but not seed 6 (whose merged-edge ends measure as not tapering,
  ratios 1.3 and 1.6), and it turned two of the 52 injected gaps found on `evalset50_v8` into misses, so it was reverted.
  `resized` and `aa_lines` alone, and `aa_lines` + `hair_strands`, are clean. Two tests mark the two seeds as expected failures,
  so a fix is noticed. (Step 13's "the paint on both sides of the line must differ" test removed seed 1's flag; seed 6 is still an expected failure.)

Reason it stays: **needs real studio cels.** Real art is anti-aliased and resized in ways a 0.75x bilinear round trip only
imitates; fix the tip look-alike and the blunt rule against real strokes, not against this generator.

## DUST at 540p and 720p (fixed in Step 11; what is left)

A clean `gradients` + `aa_lines` cut used to raise 8 DUST flags at 0.85 at 960x540 and at 1280x720 (none at 1920x1080). The cause was
not soft edges: it was the paint layer's fixed 100 px speck limit. The hair highlight is a hard-edged painted region that is 136 px
at 1080p, 73 at 720p and 34 at 540p, so it fell under the limit once the frame got smaller. Fix: from 540 to 1080 lines the paint-layer
speck limits shrink with the frame height (area with its square, `config.DUST_REFERENCE_HEIGHT_PX`); the line layer and frames of 1080
lines or more are unchanged.

What it costs: at 540p and 720p a paint-layer speck between the scaled limit and the 1080p limit is no longer called dust (at 720p a
speck of 44 to 99 px, at 540p of 25 to 99 px), the same trade as the rest of the check (precision over recall). The injector still sizes
its specks in pixels (2 to 10 px), so `eval` can only be read at 1080p. Frames under 540 lines keep the 1080p limits (test images, not a
working resolution). All of it is tuned on synthetic art; real cels at 720p are still needed to confirm the highlight-sized limit.

## Real-cel test: OpenToonz official sample (DWANGO, CC BY-NC 4.0; testing only, kept outside the repo)

What the sample holds (`opentoonz_sample`, 87 MB): `dwanko/tga/` six aliased TGAs `A_0001`..`A_0006` (1738x1100, RGB, **four colours
only**: black ink and pure blue and red colour-trace guide lines on white), i.e. the line cels *before* ink and paint; `A_colormodel.png`
and `A_colormodel_night.png` (900x800 RGBA, the painted colour model with 13 flat swatches); `dwanko/scan/` six raw TIF scans (1756x1115
grey) and `A.cln`; `dwanko/*.tlv` (`A_painted`, `A_erased`, `A_colormodel`, `A_converted`) which are the only **painted cels**, in
OpenToonz's own TLV format; `BG/` seven TIF backgrounds (up to 5315x1240); two `.pli` vector files; three `.tnz` scenes. TLV was not
read: it needs a TLV parser (no Python package is a project dependency for it), so the painted frames could not be tested. **So there
are no readable painted cels in this sample, six frames of line art, and one painted colour model.**

What was run (`~/Desktop/passato-data`, nothing committed): the TGAs and the scans became line-only cuts (paper made transparent, ink
kept), the palette is the colour model's 13 swatches named by hand from its labels (`palette-from-image` asks questions, so it was filled
in directly), and the colour model became a one-drawing painted cut with `from-frame`. Every check, 1738x1100: **0.15 to 0.16 s per
drawing**.

Flags at or above 0.6 on the unchanged cuts: `dwanko_lineart` 74 (TRACE_LEFT 54, DUST 8, FRAME_ORDER 6, LINE_GAP 6), `dwanko_scan` 7
(FRAME_ORDER 6, LINE_GAP 1), `dwanko_model` 17 (all DUST). What they are:

* **TRACE_LEFT 54: correct, not a false alarm.** The blue and red lines are the colour-trace guides of an unpainted cel; a finished cel
  must not have them.
* **FRAME_ORDER 6 per cut: a false alarm caused by a line-only cut.** "A_0001 referenced on frame 1 but not found (paint file)": the check
  wants a paint file for every drawing even when the cut has no paint layer at all.
* **LINE_GAP on the line cel (5 at 0.8, 1 at 0.7): a false alarm.** A colour-trace line crosses a black stroke, so the black stroke looks
  cut in two (about 11 px apart) although the line is continuous in the drawing.
* **DUST on the line cel (8, all 1 px at the top border rows) is probably real:** the source file has those specks on its border; not
  verified by anyone who knows the cel.
* **DUST on the colour model (17): not a cel.** The flagged marks are the letters of the sheet's "Dwanko" logo and labels, which the
  conversion turned into line art. It says nothing about checking real cels.
* **`dwanko_scan` LINE_GAP 1 (4 px gap at 0.8)** is on a raw scan; the scans are grey and noisy and the injector cannot place errors on them
  ("too small"), so only the clean run is usable there.

Injected errors (3 per frame, the codes a cut can take; the injector writes a paint layer, so the line-only cuts were given an empty one;
5 seeds): WRONG_COLOR 3 of 3 found, DUST 35 of 35, TRACE_LEFT 32 of 32, **LINE_GAP 3 of 33 (recall 0.09)**, MISSED_PAINT 0 of 2 (the colour
model has few enclosed regions). Precision, ignoring flags the clean cut already raised at the same place: 1.00 for WRONG_COLOR, DUST and
LINE_GAP, 0.82 for TRACE_LEFT; as measured (those flags counted as false alarms) DUST is 0.55 and TRACE_LEFT 0.13. These are small
numbers on one character; read them as findings, not as a score.

## PaintBucket-Character (3D-rendered cel-like frames; non-commercial test data, kept outside the repo)

What it is: the BasicPBC dataset's test split, 1024x1024 aliased cels with a real colour book per character (`gt` painted frames, `line`
frames, `colorbook.yml`); 6 characters were readable from the first part of the download, 5 used (`from-pbc`). 30 cuts of 8 consecutive
frames = 240 frames. Every check: **0.10 to 0.20 s per drawing**.

Clean cuts (flags at or above 0.6; no change was made to any check for the first column):

| check | before Step 13 | after Step 13 |
|---|---|---|
| DUST | 187 (25 cuts) | 61 |
| MISSED_PAINT | 97 (21 cuts) | 51 |
| LINE_GAP | 81 (23 cuts) | 9 |
| everything else (WRONG_COLOR, FLICKER, ...) | 0 | 0 |
| **total, cuts with no flag at all** | **365, 0 of 30** | **121, 4 of 30** |

The palette checks, flicker, wrong layer and frame order raised nothing on a real colour book: no false alarm on colour.

The causes, and what was done (each lowers confidence or skips; none raises it; `evalset50_v8` is identical before and after):

* **DUST (187): fragments of thin broken lines.** The 3D renderer breaks 1 px lines into dashes and leaves 1 to 3 px marks at line tips.
  The margin to real line art went from 6 to 12 px and a mark under 2 x 2 px is no longer dust (SPEC 7.3). Every injected speck is at
  least 14.7 px from a line, so none is lost (`evalset50_v8`: 109 of 109 either way).
* **LINE_GAP (81): the line colour baked into the paint layer** (the ink is a paint colour in `gt`) read as a second paint value, so a
  gap in a dash looked like a paint leak; and **decorative strokes inside one region near a colour edge** read as a leak. Fixed by
  ignoring baked line colour and requiring different paint on the two sides of a facing pair (SPEC 7.4). The sealed-gap route does
  not get the second rule: with it, 4 of the 52 injected gaps on `evalset50_v8` were lost.
* **MISSED_PAINT (97): openings that are part of the drawing** (the gap between an arm and the body is unpainted and enclosed by
  ink on every drawing). One that is found on two other drawings at the same place goes below the display threshold (SPEC 7.2).

What is left (121 flags, 4 clean cuts of 30; the rule "zero flags at or above 0.6 on every clean cut" is **not met on real cels**):

* **DUST 61:** isolated small dark marks that are part of the art (a button, a pupil, a shading spot, line tips between strokes). They
  look exactly like a speck. Not solvable by size or distance on this art without losing the injected specks.
* **MISSED_PAINT 51:** unpainted openings that appear on fewer than three drawings of the clip, and partly unpainted areas bounded by
  paint rather than ink. The only reliable answer is a transparent-region mask (SPEC 4), which a studio has and this dataset does not
  ship; the check cannot tell such an opening from a missed fill without one.
* **LINE_GAP 9:** dashes of thin lines with different paint on the two sides.

Injected errors (3 per frame for WRONG_COLOR, MISSED_PAINT, DUST, LINE_GAP, TRACE_LEFT, 130 each except DUST 104; FRAME_ORDER,
REGISTRATION, FLICKER 3 per cut = 30 each; precision as measured, i.e. flags the clean cut already raised count against it):

| code | recall before | recall after | precision before | precision after |
|---|---|---|---|---|
| WRONG_COLOR | 0.92 | 0.92 | 1.00 | 1.00 |
| MISSED_PAINT | 0.37 | 0.36 | 0.41 | 0.53 |
| DUST | 1.00 | 1.00 | 0.72 | 0.88 |
| LINE_GAP | 0.42 | 0.45 | 0.43 | 0.88 |
| TRACE_LEFT | 1.00 | 1.00 | 1.00 | 1.00 |
| FRAME_ORDER | n/a | 1.00 | n/a | 1.00 |
| REGISTRATION | n/a | 0.00 | n/a | n/a |
| FLICKER | n/a | 0.20 | n/a | 1.00 |

MISSED_PAINT recall lost one injected error (48 to 47 of 130) to the persistence rule; `evalset50_v8` lost none. REGISTRATION found
0 of 30 and FLICKER 6 of 30 on this art (the clips are 3D-rendered motion, smooth enough that a shifted or recoloured drawing does
not stand out against its neighbours): the same limit as on the synthetic set, not better.

## Demo and practice-pack notes (Steps 14 and 17)

- **Fix does not fill a missed patch on the demo art.** A missed patch is filled only at confidence 0.95 or more (a whole enclosed cell). The `cel` demo character's skin is one connected colour, so an unpainted patch inside it is reported at 0.75 and left for a person. The demo's Fix button removes the injected dust; the tour says that Fix repairs dust, and a missed cell only when it is certain.
- **WRONG_LAYER only exists for cuts with a separate shadow layer.** The converted PaintBucket cuts keep shadows on the paint layer, so the check does not run on them. With a shadow layer made by moving the exact shadow-colour pixels, a clean real cut stays at zero flags; with an empty shadow layer and the converter's palette it raised WRONG_LAYER at 0.9 on every drawing (the palette's shadow colour was a colour that is really painted), which is why practice cut B was built the first way.
- **Practice import is a test aid.** Ink colour decides the layer (white erases, dark is line, red / blue / green is trace, anything else is paint). A mark drawn in a colour near black counts as line; a drawing held for two frames takes the edits of both frames; edits to layers other than the first are not supported.

## TLV: the OpenToonz sample's painted cels (Step 18; DWANGO, CC BY-NC 4.0, testing only, kept outside the repo)

What now reads: `animecheck from-tlv <file.tlv> --out <cut>` (`io/adapters/tlv.py`, pure Python, no new dependency; the LZO1X unpacker is
about 90 lines written from the public format). It reads TLV versions 13 to 15 and the `.tpl` palette next to it, maps ink ids to the
**line** plane (the ink style's colour, alpha from the tone) and paint ids to the **paint** plane, and writes the palette's **real style
names** (`body`, `clothes_dark`, `scarf`, ...) into `palette.json`: the first real 色指定 we have had. Checked against the sample's own TGAs:
`A_converted.tlv` (1738x1100) flipped to top-down overlaps its TGA line art on 13,564 of 13,602 ink pixels (Toonz rasters run bottom to
top; without the flip the overlap is 591). Decoding is fast (the whole level in well under a second).

The sample's four levels (converted into `~/Desktop/passato-data/cuts_tlv/`, 6 drawings each):

* `A_painted` (1237x807): **the real finished cel**, 12 paint styles. `A_colormodel`: frame 1 is the same painting and frames 2 to 6 are
  unpainted line cels. `A_erased` and `A_converted`: unpainted line cels with blue and red colour-trace guide lines (no paint styles).
* Colour-model facts from the TPL: 19 styles; the finished cel's ink uses **eight ink styles** (a black `solid_line` plus per-part coloured
  lines: `mouth`, `tail_ear`, `eye`, `cheek`, `nose_hl`, `clothes_dark`, `clothes_back_d`), which is ordinary practice (coloured lines).
  `palette.json` has one `line_color` (the most used ink), so the other line colours stay in the picture as they are. Shadows are just
  more paint styles (`clothes_dark`), and Toonz has no shadow layer, so `shadow_on_paint_layer` is set and WRONG_LAYER does not run.
  Three style names repeat in the palette (`color`, `_1 color`); a repeated name gets `#<id>` so the model stays unambiguous.

Clean-cut test, flags at or above 0.6 (every check; 0.14 s per drawing on the painted cel, 0.26 to 0.45 on the line cels):

| cut | drawings | flags >= 0.6 | which |
|---|---|---|---|
| `dwanko_painted` | 6 | **1** | LINE_GAP 1 (0.9, a 4x2 px gap at the sole of a foot outline); 5 more below 0.6 (MISSED_PAINT 2, LINE_GAP 3) |
| `dwanko_colormodel` | 6 | 57 | TRACE_LEFT 44, MISSED_PAINT 13: frames 2 to 6 are unpainted line cels, so these are **correct** |
| `dwanko_erased` | 6 | 67 | TRACE_LEFT 53, MISSED_PAINT 14: unpainted, **correct** |
| `dwanko_converted` | 6 | 62 | TRACE_LEFT 53, MISSED_PAINT 9: unpainted, **correct** |

So on the one finished real cel the rule "zero flags at or above 0.6" is **missed by one**: DUST, WRONG_COLOR, MISSED_PAINT, FLICKER,
REGISTRATION and FRAME_ORDER raised nothing (the paint is exactly the palette's colours; nothing is dust). The worst five flags on it, with
crops in `~/Desktop/passato-data/out_tlv/` (`worst1_*.png` ...): (1) the LINE_GAP above, a hand-drawn stroke that stops about 4 px short of
the next one; the paint is closed there, so it is probably an open stroke end, not a mistake that matters (a likely false alarm, not
confirmed by anyone who knows the cel); (2) and (3) MISSED_PAINT at 0.5, a white opening between the green trousers and the body: real
background showing through, correctly kept below the display line; (4) and (5) LINE_GAP at 0.4, 3 to 4 px, below the line.

Injected errors on `dwanko_painted` (3 per frame, 18 per seed, 5 seeds, 90 in all):

| code | injected | found | recall | precision |
|---|---|---|---|---|
| WRONG_COLOR | 18 | 18 | 1.00 | 1.00 |
| MISSED_PAINT | 17 | 14 | 0.82 | 1.00 |
| DUST | 20 | 20 | 1.00 | 1.00 |
| LINE_GAP | 18 | 5 | **0.28** | 1.00 |
| TRACE_LEFT | 17 | 17 | 1.00 | 1.00 |

Precision is baseline-aware (the one LINE_GAP the clean cut already raises is not counted again; as measured it would be 0.50 for LINE_GAP).
LINE_GAP recall is low on a real cel with 3 to 4 px soft ink lines, the same weakness as on resized art. These are numbers for one character of
six drawings, read as findings, not a score. No check was changed in this step.

What is not covered: TLV versions below 13, frames with a letter suffix (`1a`), style types other than a plain colour (refused only when the
style is used), and the TLV's own timing (a TLV has none, so the timesheet is one frame per drawing number).

## Production preset: anime-level synthetic cels (Step 19)

`generate --preset production` (`synthetic/production.py`): one to three characters (a layer each), 16 to 48 frames on mixed holds, 1920x1080
or 3840x2160. 33 named colour-model parts per character (99 for three; each with normal, 影 and 影2 and ハイライト colours, so about 130
named colours per character), **two shadow levels as separate layers** (`shadow`, `shadow2`: a new optional plane and `PalettePart.shadow2`;
files without it are byte-identical), a highlight layer, coloured line art (near-black outline, inner lines in the dark version of the
part's colour, free strokes for hair strands and folds), many hair locks, accessories (clip, glasses, bag, watch), a walk-in-place cycle with
hair and skirt lag, blinks and talking. The demo is built from it (one character, 16 frames, about 1.5 MB per cut).

How it honestly compares with real TV-anime cels (screenshots in `docs/ui/`, close-up in the session notes): the ingredients are right, the
drawing is not. It has the big eyes with glints, blush, lashes, separate hair locks with shine bands, two-tone shadows and coloured lines that a
real cel has, but the pose is a stiff front view, the neck is a tube, the mouth is a smudge at 1080p, line weight is uniform, there is no
perspective or foreshortening, and the folds are a few strokes. It reads as stylised stock art at thumbnail size and not as a key
animator's cel. It is a harder test for the checks than the plain presets (many small regions, tiny highlight shapes, soft AA edges), not a
substitute for real cels.

Clean-cut test (10 seeds, 1920x1080, 1 to 3 characters, 24 to 48 frames, 33 to 99 parts): **0 flags at 0.6 or above, 0 below**. Two false
alarms were found on the way and are not check bugs: a nose mark of 8x7 px is flagged as DUST (0.9), as a real nose tick that small would be
(the generator now draws it 16 px long; DUST cannot tell a tick from a speck), and 12-frame cuts (a whole motion cycle in five drawings) raised
REGISTRATION on the large jumps, so the generator now refuses fewer than 16 frames. **One real false alarm remains at 3840x2160: a two-character
24-frame cut raises REGISTRATION at 0.85 (a 4 px residual on B_0009);** the check's 3 px floor is not scaled with frame size (Step 22).

Injected eval (9 cuts that could take 18 errors each; two per code per cut):

| code | injected | found | recall | precision |
|---|---|---|---|---|
| WRONG_COLOR | 18 | 18 | 1.00 | 1.00 |
| MISSED_PAINT | 18 | 17 | 0.94 | 0.59 |
| DUST | 18 | 18 | 1.00 | 1.00 |
| LINE_GAP | 18 | 10 | **0.56** | 1.00 |
| WRONG_LAYER | 18 | 17 | 0.94 | 1.00 |
| FRAME_ORDER | 18 | 18 | 1.00 | 1.00 |
| REGISTRATION | 18 | 8 | **0.44** | 1.00 |
| FLICKER | 18 | 17 | 0.94 | 0.74 |
| TRACE_LEFT | 18 | 18 | 1.00 | 1.00 |

The 13 MISSED_PAINT and 6 FLICKER "false alarms" are extra flags the other injected errors cause in the same cut (a shifted drawing leaves
unpainted slivers; a recoloured region also reads as a colour jump on its neighbours), not flags on clean art. REGISTRATION recall is low
because a walking character legitimately moves several pixels per drawing, which the check must not call a shift; LINE_GAP recall is low as on
every soft-line cel. No check was changed in this step.

## Flipbook player (Step 20)

Play / pause (Space), frame steps (left and right arrows), 8 / 12 / 24 fps, onion skin (the nearest earlier and later drawings that differ from
this one, in red and blue, tinted in the browser so the white paper stays transparent), and a timeline with a marker on every frame that has a
problem, coloured by its most serious problem (red 要リテイク, orange 要修正, blue 確認推奨; a number when there are several). A marker jumps to the
frame and opens that problem. Arrow keys changed: left and right now step frames, up and down step problems (Shift is no longer needed).
Playback fetches a lighter 960 px picture of every frame first (a "loading n/N" label on the button), so it runs from memory; it has no
sound and plays at the chosen rate, not at the cut's own timing. A very long cut (hundreds of frames) would hold all its frames in the page.

## Morevna sources (Step 21): blocked

`morevnaproject.org` could not be reached from the shell (the TLS handshake stalls) or from the web-fetch agent (connection reset). Nothing was
downloaded and nothing is claimed about its formats or licence. Step 21 stays open until the host is reachable.

## Accuracy on real cels (Step 22): causes, fixes, and the target that was not met

Data: the 30 PaintBucket-Character cuts, the OpenToonz TLV painted cel, and the production preset (10 cuts at 1080p, 2 at 4K). A cut counts as
"clean" when no check raises a flag at 0.6 or above. Every change below only lowers a confidence (never raises one or adds a flag), and
`evalset50_v8` is **identical** before and after (every code's injected / found counts unchanged, 0 flags on the 50 clean cuts; the five
`evalset_s6_*` sets and the 1080p production cuts stay at 0).

| dataset | clean before | clean after | flags >= 0.6 before | after |
|---|---|---|---|---|
| PaintBucket-Character (30 cuts) | 4 (13%) | 7 (23%) | DUST 61, MISSED_PAINT 51, LINE_GAP 9 | DUST 25, MISSED_PAINT 19, LINE_GAP 9 |
| OpenToonz TLV painted cel (1 cut) | 0 | 0 | LINE_GAP 1 | LINE_GAP 1 |
| production preset, 1080p (10 cuts) | 10 | 10 | 0 | 0 |
| production preset, 4K (2 cuts of 24 frames) | 1 | 2 | REGISTRATION 1 | 0 |
| real cels together (PaintBucket + TLV) | 4 of 31 (13%) | 7 of 31 (23%) | 122 | 54 |

**The 80% target is not met (23%).** What was fixed, in order of flags removed:

1. **MISSED_PAINT, 32 flags: an opening in the silhouette that leaks past a missing piece of outline** (the gap between two hair tails and a
   shoulder, between two legs, between fingers; the converted 3D art omits some outlines). The unpainted patch lies in a cell that is also
   painted ("partly unpainted"), and it is edged 50 to 95% by outline. An injected missed patch is a disc inside paint (no outline around it) and
   an injected unpainted region is edged 98 to 100% by outline and is nearly the whole of its cell, so the rule is: partly unpainted, edged
   by line between 50 and 95%, under 99% of its cell, under 1.5% of the frame: confidence 0.5. A first version without the cell-share and size
   limits cost 8 injected misses; the window above costs none.
2. **DUST, 36 flags.** (a) A mark much longer than wide (3 times) is a short piece of line, not a speck (injected specks are round); (b) a speck
   that has a twin within 4% of the frame height on two or more other drawings is part of the design that moves with the figure. A looser
   version (one twin, 7%) removed more real-cel flags and cost 2 injected dust marks, so it was not kept.
3. **REGISTRATION at 4K:** the 3 px floor and the smoothness limit were for 1080 p; they now scale with the frame height above 1080.
   A 4 px residual on a legitimately moving 4K figure is no longer a shift. (Injected shifts at 1080 p are unaffected.)

What is left, and why it stays: the remaining flags are mostly **correct reads of marks the check cannot tell from a mistake** without knowing
the character: 25 compact marks (a button, a nose tick, a tiny glyph, a fold tick on a sleeve: real drawn details of 4 to 53 px that happen
not to repeat near the same place on two other drawings), 19 openings that are edged by outline all round (indistinguishable from a cell
nobody painted), and 10 LINE_GAP (2 to 11 px gaps between stroke ends that are open stroke ends in the drawing; the paint is closed there).
Closing the gap to 80% would need either transparent-region masks (SPEC 4: with a mask the cell is declared, and these cuts have none),
or a rule that lowers real-looking flags and also real injected ones, which the rules forbid. Cuts with a mask already pass (the production
and synthetic sets). Camera dust that sits at one fixed pixel on every drawing is the one case the DUST recurrence rule could hide
(real dust moves with nothing; the rule needs the twins to lie within 4% of each other, which includes an identical position).

## LINE_GAP and REGISTRATION recall (Step 23): targets not met, and how close

Targets: LINE_GAP recall 0.8 and REGISTRATION 0.6 on `evalset50_v8` and the production preset, with no new false alarm on a clean cut and no
loosened precision rule. **Neither is met. No check was changed in this step**, because every route to the target loosens a rule that exists to
keep real and synthetic clean cuts at zero flags. Measured (`evalset50_v8`, 50 broken cuts; production: 9 cuts, 18 errors each):

| | evalset50_v8 | production |
|---|---|---|
| LINE_GAP recall | 52 of 111 = **0.47** | 10 of 18 = 0.56 |
| REGISTRATION recall | 12 of 113 = **0.11** | 8 of 18 = 0.44 |

**LINE_GAP.** Where the injected gap let paint leak through ("paint leaked through": the gap that matters to a cel) recall is **31 of 36 =
0.86**; the 4 leaks that are missed are 3 to 9 px gaps in soft-line art. Where nothing leaks it is 21 of 75 = 0.28. A gap with no paint
consequence is found by the detector (facing stroke ends) but held below the display line: 40 of the 111 injected gaps are detected at
confidence under 0.6 and 19 are not detected at all (15 of those 19 are non-leaking gaps in anti-aliased art). Showing the 40 would give
recall 0.83. It is not done because that detection is the one that fires on real cels as an **open stroke end** (10 flags on the PaintBucket
and TLV cels, 2 to 11 px, the paint closed there), and the synthetic clean sets raise it too (3 low-confidence flags in 50 clean cuts: raising
them would break the zero-flag rule). A broken line with no consequence and an artist's open stroke end are the same picture.

**REGISTRATION.** Two limits, both by design. (1) **54% of the injected shifts cannot be judged**: the check (SPEC 7.8) judges only drawings
with two neighbours on each side and needs five drawings, because a one-sided cubic cannot tell the shifted drawing from its neighbour; the
first two, the last two and cuts of fewer than five drawings are out, and injection picks drawings uniformly. So 0.54 is the ceiling.
(2) Among the judgeable ones recall is **12 of 61 = 20%**: the shift is estimated by phase correlation of the whole figure, and a figure with
swinging arms and hair moves its parts independently, so a 3 to 12 px shift sits inside the 5 to 13 px noise of the estimate (clean cuts' own
residuals reach that size). The explained-share (0.85) and the echo test stay as they are because they are what keeps clean art silent.
What would raise it without a false alarm: a measurement that ignores the moving parts (registration pegs, or the background, which real
cels have and these do not), not a change of threshold.

## Six new checks (Step 24): SEMI_TRANSPARENT, LINE_COLOR, ALPHA_HOLE, CANVAS_SPEC, NAMING, LAYER_COUNT

Each is its own class (`checks/alpha_checks.py`, `line_color.py`, `studio_spec.py`, `layer_count.py`) with tests (`tests/test_step24_checks.py`),
JA/EN labels, SPEC.md 7.10 to 7.15 and Appendix B rows. The spec checks (CANVAS_SPEC, NAMING, LAYER_COUNT) run only when the cut folder has a
`studio_profile.json`; without one they are silent.

Measured with `inject_extra.py` (the checks' own injector): evalset cuts, 2 injections per code, and 8 production cuts, 8 injections per code.
Recall 1.00 and precision 1.00 for all six codes on both. All clean sets (evalset50_v8, production, TLV, PaintBucket, and clean production cuts
carrying a matching profile): **0 flags >= 0.6** from the new codes. evalset50_v8 recall unchanged.

**Read these numbers with care.** Recall is measured against injection shapes I wrote, and the same person wrote the detectors, so 1.00 says the
checks find what they were built to find, not that they find what a studio will produce. Real delivery specs (profile fields, naming rules) were not
available; the profile schema is my reading of the Step 24 message.

Things that changed or were found:
- Spill into other colours was first judged on every paint pixel near a line and false-alarmed on open-outline hair; it is now only an isolated paint island with no line nearby.
- A drawing of the wrong size crashed the other checks; `_regions.load` now crops or pads odd-size drawings (CANVAS_SPEC reports it).
- Pinhole size limits are absolute pixels, not scaled by height.
- Fixtures `semi_transparent` and `minor_hole` used to count as clean; they now correctly belong in the broken list.
- Cuts too small to place every injection (e.g. LAYER_COUNT needs several layers) are skipped by the injector, not counted as misses.

## SHAPE_JUMP (Step 25, SPEC 7.16)

Own class `checks/shape_jump.py`, tests `tests/test_shape_jump.py`. Injected with `synthetic/inject_shape.py` (one plane file of one drawing: moved 14 to 30 px, a blob
erased, or a 28 px disc added; line and paint untouched) and scored with `scripts/eval_shape_jump.py`. Production preset, 960-1080p, 24 drawings, 1 to 3 characters.

| set | clean cuts: flags >= 0.6 / below | injected | on a judgeable drawing | found at >= 0.6 (recall, precision) | found at any confidence (recall, precision) |
|---|---|---|---|---|---|
| production seeds 1 to 8 (used to set the thresholds) | 0 / 22 | 48 | 40 | 13 (0.27, 1.00) | 25 (0.52, 0.82) |
| production seeds 9 to 12 (held out) | 0 / 6 | 24 | 14 | 3 (0.12, 1.00) | 8 (0.33, 0.85) |
| `evalset50_v8`, 29 cuts | 0 / 0 | 116 | 0 | 0 | 0 |
| `evalset50_v8`, all 50 clean cuts | 0 / 0 | | | | |

How to read it:
* **Recall is low on purpose.** A flag is 0.5 (low-confidence list) unless the shifts are at most 3 px, line coverage is at least 90%, the neighbours agree at 95% and the
  change is three times the minimum area (then 0.7). Looser evidence limits (4 px / 85% / 90%, or twice the area) found more (recall 0.33) but put 2 to 3 false alarms at
  0.6 or above on the clean production cuts, which the zero-flag rule forbids, so they were not kept.
* **Precision 0.82 to 0.85 at any confidence** is the 0.5 flags: a shadow that changes in one drawing and is the same in both neighbours is also what a deliberate in-between
  looks like, and the production generator's hair lag raises 3 to 4 such low flags per cut. They stay in the low-confidence list.
* **`evalset50_v8` is never judged**: its character moves 15 to 30 px a drawing and its ball 200 px, far over the 4 px line-steady limit, so nothing is flagged and nothing can be
  found. Only cels whose figure holds still while the shading changes (production preset, real cels with small movement) are judgeable.
* Not covered: two odd drawings in a row, the first and last drawing of a layer, drawings where the figure moves more than 4 px, and shadows that live on the paint layer
  (`shadow_on_paint_layer`, PaintBucket and TLV cels have no shadow plane, so the check does not run on them).
* Everything is tuned on synthetic art; real cels with shadow layers are needed before the thresholds mean anything for a studio.

## Video QC (Step 26, SPEC 15): what was measured and what was not

Built and tested on **synthetic clips only** (`make-clips`: the production cel generator over a procedural background with a camera move; three
shots, cadence on ones, twos or threes). Small runs only, on purpose.

Measured:
* Unit tests on hand-made and rendered clips: every check finds what it is built to find and stays silent on a steady pan, a smooth
  acceleration, a change that stays, a cut, a fade through black, a held shot on mixed timing.
* Clean test: the tiny test clip (2 shots, 144 frames) and one 216-frame clip raise 0 flags at 0.6 or above.
* One small injected run (10 errors, 2 of each code, one 216-frame clip): every error found, 0 false alarms. **Two per code is far too few to
  quote a recall or a precision**; read it as "the plumbing works". The full 20-errors-per-clip eval and the real trailers were **not** run on this Mac.

What the limits are, from the design and from what was seen while building it:
* **The animation's own cadence is invisible under a moving camera.** Every frame is a new picture then, so FRAME_DUP_DROP can only use the skipped-step rule
  (a pan step twice its neighbours); a duplicated frame under a pan is not found. Step 27 (cadence inference on the character, not the frame) is the answer.
* **Whole-frame jitter is the same picture as a camera jolt.** It is flagged at 0.6, the lowest it can be and still show. Intentional camera shake, flashes,
  impact frames, strobes, smears, transitions and static overlays (logos, subtitles) are NOT recognised yet (Step 27): trailers are full of them and will raise
  false alarms. The real-trailer run is there to count them.
* **ELEMENT_DROP is an edge-loss test.** An element that is replaced by something with edges is not seen; one removed cleanly (a cel layer missing) is. Its
  threshold (edges drop below 60%) was set on an injection that leaves a soft seam, so real drops may be a stronger signal than the test.
* **Everything is tuned on synthetic frames** (flat colours, clean edges, no film grain, no compression noise worse than the default encoder's). H.264 at low
  bitrate, grain and motion blur are Step 27. Thresholds will need real footage.
* Frame seeking for crops and the player uses OpenCV's frame positioning, which is exact for normal mp4/mov files and can be off by a frame in odd containers.
  Crops are checked against the analysed frame and fall back to reading from the start.
* Windows: OpenCV's pip build may have no H.264 encoder, so `make-clips` and `inject-video` fall back to MPEG-4 (mp4v) there. Reading H.264 works.

## Video QC robustness (Step 27, SPEC 15.5): numbers, and the target that was NOT met

What was added: footage context (transitions, intentional effects, static overlays and manual ignore boxes, 3:2 pulldown, cadence evidence, deliberate
holds), a stricter FRAME_DUP_DROP, region-level COLOR_POP structure test, a global-motion validity mask, the episode report (`video_report.html`),
the retake list (`retake_list.csv`, リテイク表) and 正しい / 誤検出 feedback with `export-feedback`. Tests: `tests/test_video_context.py`,
`test_video_outputs.py` (plus the Step 26 files). Synthetic clean footage that carries every intentional effect, both transitions, burned-in
overlays and a deliberate hold, and re-encoded low-bitrate copies (JPEG round trip; x264 at 300 kbit/s when ffmpeg is installed), have **0 flags at 0.6 or above**.

**Demon Slayer trailer (the only footage the thresholds were set on), clean test, flags at 0.6 or above:** 35 before Step 27 (every one a non-error, viewed in
the crops), **0 after** (13 capped below 0.6 and kept in the low-confidence list). Shots found: 35 before, 27 after (a flash is no longer a cut).

**Injected eval, Demon Slayer trailer, 20 errors (4 per code, seed 7), flags at 0.6 or above, same injected clip scored by both versions:**

| code | injected | found before | found after | false alarms before | false alarms after |
|---|---|---|---|---|---|
| COLOR_POP | 4 | 1 | 2 | 7 | 0 |
| ELEMENT_DROP | 4 | 2 | 2 | 1 | 0 |
| JITTER | 4 | 1 | 1 | 6 | 0 |
| FRAME_DUP_DROP | 4 | 2 | **0** | 16 | 0 |
| BLANK_FRAME | 4 | 3 | 3 | 0 | 0 |
| **all** | 20 | 9 (0.45) | 8 (0.40) | 30 | 0 |

Precision at 0.6 or above: 0.23 before, **1.00 after**. Recall did not collapse (9 to 8 of 20) but **FRAME_DUP_DROP lost its two finds**: in real footage the shots are
mixed timing or under a moving, uneven camera, so there is no regular cadence to judge a duplicate or skipped frame against, and the rule now says so instead of guessing.
Three of the 12 misses are errors that landed inside a fade or dissolve (nothing can be judged there, by design); the rest are partial edge loss, fast motion and
jumps whose content is not identical.

**Held-out trailers (never used to set a threshold), flags at 0.6 or above, every flag viewed in its crops:**

| trailer | shots | flags >= 0.6 | real problems | not real |
|---|---|---|---|---|
| Demon Slayer (tuned on) | 27 | 0 | 0 | 0 |
| JJK | 39 | 9 | 0 | **9** |
| Black Clover | 65 | 5 | 0 | **5** |

**The target (at most 3 non-real flags at 0.6 or above per trailer) is met on Demon Slayer and NOT on the two held-out trailers.** What the held-out flags are:
JJK: lightning and energy effects (4: frames 580, 636 twice, 677), a motion-blur smear frame (1: 658) and a radial speed-line burst (4: 852 and 853).
Black Clover: a film-grain title card (20), a fire beam (820), mist drifting round a sword (1094), a purple energy portal (1118) and an inverted black-and-white
**impact frame** (1307; the impact rule needs the frames on both sides of an odd run to agree and these alternate polarity). So the rules generalise partly: every
category the Demon Slayer tuning handled (title cards, logos, fades, deliberate holds, ordinary eased motion, glows) stayed quiet on both trailers; what got through
are effect types that trailer does not contain (lightning, speed lines, mist, film grain, alternating-polarity impact frames). Closing that gap means tuning on these
two trailers, which then stop being held-out: that is a decision for the owner, not made here.

**Speed (one process; "max 2 workers" is never exceeded):** Demon Slayer 22 s for 90 s of 1080p (0.25 s per second), JJK 19 s for 50 s, Black Clover 45 s for 101 s
(0.45 s per second, 65 shots, the slowest). A 24-minute episode extrapolates to about 6 to 11 minutes, under the 15-minute target; **no 24-minute run was made.**

Not done or not proven: 3:2 pulldown is only tested on a synthetic telecined clip (no real 29.97 footage); the manual ignore boxes are tested on synthetic clips; static
overlays are found only in shots whose other blocks move (a still shot with a logo has nothing to separate it from); a fade longer than 16 frames is not recognised.

## Retake list export (Step 29)

The .xlsx is built by hand (zip + XML). It was checked structurally in tests (a valid zip, every part well-formed XML, the pictures matched to their drawing
anchors and relationships, rows and header read back) but **was not opened in Excel, Numbers or LibreOffice** (none is on the build Mac); Excel is stricter than
a parser, so if it complains, the cause is in `retake_list.write_xlsx`. The PDF needs a Chrome or Edge on the computer (it is the browser that prints); without one the
command says so and the .html print view with the browser's own Save as PDF does the same job. The Chinese texts are mine and have not been reviewed by a native reader.

## Plant and catch on real footage (Step 28b)

Demon Slayer trailer, busiest 60 s (00:00:13:00 to 00:01:13:00, measured): the **subtle** profile (40x40 px wrong colour, 55x5 px gaps, 2-4 px dust, 29-45 px missing elements, 1-3 px shifts, 1 to 3 frames each)
scores **0 of 10 found, 1 false alarm**; the standard profile on the same 60 s scores 5 of 10 with the same false alarm. The video checks are built to need a region of 1.5% of the frame and a shift of
about 1.6% of its width, so subtle mistakes are below them by design (a precision-first choice); catching them would need much more sensitive checks and many more false alarms on real footage, which Step 27
showed are already the main problem. The review playback is therefore honest but not impressive on the subtle profile. The one false alarm (a COLOR_POP beside a fire flash) does not occur on the original trailer: it
appears after the cut-out segment is re-encoded, i.e. the checks are sensitive to a second encode (logged for Step 37). The recorder saves MP4 where the browser can (Chrome does), WebM otherwise; it records the canvas only (no sound).

## The studio, the demo planting profile and the demo director (Step 28c)

* **Subtle mistakes on compressed footage: 5 of 10 with the standard injector, 0 of 10 with the subtle one** (the same 60 s of the Demon Slayer trailer, 00:00:13:00 to 00:01:13:00,
  one false alarm either way). The checks are built to need a region of 1.5% of the frame and a shift of about 1.6% of its width (precision first), so small mistakes are below them.
* **The `demo` planting profile is a presentation tool, not a measurement.** It plants obvious mistakes (2 to 4% of the frame, whole pictures) and keeps a placement only if the checks flag it,
  so the demo reliably catches 8 of 8 **by construction**; its fallback to another kind of mistake for a stretch where one kind is never caught is part of that. Do not quote it as a recall.
* **The demo shows one real false alarm and marks it 誤検出**: a COLOR_POP beside a fire flash at 00:00:32:17 (frame 785 of the segment). It is not raised on the original trailer; it appears after the
  segment's re-encode (the first sign that the checks react to a second encode: Step 37). The verification judges only what was marked 正しい, so it does not count against the retake.
* **In the recording, the cursor, the click ripple, the drag ghost, the captions and the end card are the director's, not the app's**; the file "drop" is the app's real change handler
  fed through the file input (the drag ghost and the drop zone's hover are shown, the OS drag itself cannot be). The check (about 16 s) and the verification (about 25 s) are real and are sped up (x2.8 and x4.1) in the final encode.
* **The studio page** is Japanese and English only so far (Chinese, Korean and Vietnamese: Step 33); the export preview in the app is the print view as a table (the real PDF is written by a Chrome
  or Edge on the computer, never in the page); uploads live in a temporary folder until the app stops; frames are read back with OpenCV's frame seeking (exact for normal mp4/mov, may be off by one in odd containers).
* **Studio v2 / director v2 (Step 28d).** The problems that appear while a scan runs are candidates before the footage context judges them: the final list can be shorter (in the demo 9 live, 9 final). The cel's auto-fix applies only what SPEC Section 8 lists (in the demo cut 2 of 9 problems; the rest go to the retake list), so a cel verification honestly reads "2 fixed, the rest not fixed". Headless Chrome painted only 11-25 frames a second under load, so the recording uses a visible Chrome window (GPU): about 89 painted frames a second, joined at a constant 60 fps; it needs a display and the window must not be covered. The demo video has no audio from the footage (it is a recording of the app; the footage appears only as silent frames); the sound is synthesised effects, plus music only if `music.mp3` is placed next to the output. The video is internal only: it shows frames of real footage and is never committed.

* **Demo v3.** The "bold" jumps are 4-8 px at the 320 px analysis size (about 24-50 px of a 1920 px frame); two of the three are subtle to the eye in a single still (the before/after in the app shows them). The sentences under a problem are the app's own generic plain sentences (「画面の一部の色が、1〜2コマだけ変わっています」), not object-specific ones like "the hair" or "the sword": the app does not know what is in the picture. A planted colour patch is sometimes also flagged as a missing element (two flags on one patch); the director shows only the planted kind and the second flag stays unmarked. The bulk marking in chapter 3 is shown at a fast-forward and says so in its caption. The recording has no audio from the footage; with no `music.mp3` it is effects only.
* **Windows tests (Step 31).** The git hook tests, the Mac app bundle tests and one test with a folder name that is not a valid Windows file name are skipped on Windows; the committed demo is compared byte for byte only on the Mac that built it (PNG bytes differ on other platforms); the pinned pixel hash test ignores the platform's line ending.
* **Demo v4.** Everything shown is the app's real output on the planted clip, but the video is a rendering of that data, not a recording of the running app (that is the point: a constant 60 fps). The planted mistakes are bold (a vivid colour patch, an element removed by inpainting, a 40 px jump = 7 px at the 320 px analysis size, a duplicated and a black frame) and each placement is verified to be caught at 0.6 or above; the one real false alarm of this footage (a colour change at frame 785) is not shown. The planted duplicate is one frame inserted, so the planted clip is one frame longer than the fixed one. No `music.mp3` exists, so the video has effects only and no beat to lock to (the scene is built on a 120 BPM grid: cuts every 2.5 s). The thumbnails, crops and the MP4 are frames of real footage: internal only, never committed.
* **Licence keys (Step 32).** Offline only, so the only clock is the computer's date: setting it back keeps an expired licence alive (a limit of every offline licence; a licence server would close it, and is out of scope). With no licence file the app runs unlicensed unless `ANIMECHECK_REQUIRE_LICENCE=1`, so a studio build that must be locked has to set that variable (the packaged app does not yet). The pure-Python Ed25519 is the reference algorithm, not constant-time: it verifies in about 5 ms and signing happens only on the issuer's computer. The public key in `animecheck/licence.py` belongs to the key in `~/Desktop/passato-data/keys/`: losing that key means issuing a new public key and new licences.
* **Checker UI (Step 33).** The full report (the iframe that `render_html` writes, and its PDF) is still Japanese and English only; the Chinese UI shows the Chinese problem names and one plain sentence per check, while the technical sentence under it (measured numbers, layer names) stays Japanese or English. Sensitivity applies to the cel checker only (the clip studio keeps the 0.6 line, whose own sentences are separate). "Recent cuts" lists folders checked by path; folders dropped on the page are not remembered, because they live in a throwaway copy.
* **Episode dashboard (Step 34).** A dropped episode *folder* cannot be read by the browser as a path: an episode folder is given by path (typed, picked with the page's folder browser, or on the command line); only a clip can be dropped. Cuts run one at a time, so a big episode takes the sum of its cuts; the time left is an estimate that is unknown until the first cut finishes and moves as cuts of different sizes finish. A clip is shown shot by shot only after its check finishes (before that the bar is the check's own progress). The progress numbers are of this run only: nothing is saved between runs.
* **Colour sheet import and profile wizard (Step 35).** Tested on hand-made sheets only (no real studio's 色指定表 was available): real sheets are often merged cells, several characters on one sheet, colours as filled cells (no text) or as CMYK; none of those are read (a coloured fill is not read at all; CMYK text is "not a colour" and listed). Merged cells in an .xlsx read as their first cell only. Part ids are made from the name cell: an English name gives a readable id, a Japanese-only name a numbered one (`part03`), prefixed by the layer letter when the sheet has a layer column; the check does not need the id to mean anything. The importer writes `palette.json` into the folder the user names (a cut's own folder is where the checker looks for it); it adds a file there and never touches a drawing, and replaces an existing `palette.json` only after a second press. The wizard's regular expressions are tried in the browser (JavaScript syntax) and checked on save in Python: a pattern that is valid in one and not the other is refused on save.

## Step 36: cel accuracy on clean near-real cuts

The 30 clean PaintBucket-Character cuts (3D-rendered cel-like frames, a real colour book; kept outside the repo), flags at or above 0.6, and the same cuts with injected mistakes:

| | before | after |
|---|---|---|
| clean cuts with no flag at all | **7 of 30 (23%)** | **24 of 30 (80%)** |
| flags at or above 0.6 on the 30 clean cuts | 53 (DUST 25, MISSED_PAINT 19, LINE_GAP 9) | 6 (MISSED_PAINT 1, LINE_GAP 5) |
| injected, recall: WRONG_COLOR / MISSED_PAINT / DUST / LINE_GAP / TRACE_LEFT (130, 130, 104, 130, 130 each) | 0.92 / 0.28 / 0.86 / 0.45 / 1.00 | 0.92 / 0.28 / 0.86 / 0.45 / 1.00 (identical: the same errors found) |
| injected, LINE_GAP false alarms | 8 | 4 |
| `evalset50_v8` (synthetic, 51 cuts), every code | identical before and after (LINE_GAP 52/111, MISSED_PAINT 98/109, DUST 109/109, 0 flags on 50 clean cuts) | |

What the flags were (by crops): MISSED_PAINT 0.95 on whole openings between a sleeve and a body (the 3D render leaves the background showing; bordered by 2 to 6 palette parts, 0.57 to 0.66 of the edge is line, against injected holes whose edge is almost all paint); DUST on line fragments (creases, a 3 x 3 mark on a cheek) that the neighbouring drawing has too, and on strokes cut by the frame's edge (9 of the 25); LINE_GAP on 1 to 15 px breaks of a render's dashed outlines.

**What was not met.** The goal also asked to *raise* LINE_GAP and REGISTRATION recall; neither was raised: (a) LINE_GAP: of 55 injected gaps in the first 25 synthetic cuts, 30 are shown, 18 are found but have no paint on either side that differs (confidence 0.4 by design: a break that leaks nothing is not a finishing mistake, SPEC 7.4) and 7 are not found; showing the 18 would show the near-real cuts' natural breaks too (9 shown on 30 clean cuts before, 4 now). (b) REGISTRATION: 33 of 40 injected shifts (1 to 8 px of the whole drawing) are not flagged at all: the jump-and-jump-back rule (SPEC 7.7) is built to stay silent on smooth motion, and the shifts are below what it can separate from motion. Both need real studio errors to tune against. MISSED_PAINT: the 8 injected whole-cell holes that sit between two parts look exactly like the real openings (the same border parts, the same edge share): they are the recall this costs, none at 0.6 or above was lost on either injected set. The 5 flags left on the clean cuts: a 87 x 205 px opening (Bocchi_0040) and 4 breaks of 1 to 15 px at colour edges.

(Step 36 note: a rule hiding gaps of 2 px or less was tried and dropped: it removed 1 clean flag but lost 7 of 111 injected synthetic gaps, so recall would have fallen.)

## Step 37: video robustness round 2 (effects read as mistakes)

Flags at or above 0.6 on the three real trailers (internal testing only), before vs after the disturbance cap: Demon Slayer 0 -> 0, Jujutsu Kaisen 9 -> 1 (the 1 left: a JITTER at f580, a lightning frame whose rest of the frame stays calm), Black Clover 5 -> 0. Nothing lost: the planted demo clip still finds all 6 of 6 planted mistakes and its one old false alarm (COLOR_POP f785) is gone; the injected video eval on clean_011 and clean_012 is identical before and after (COLOR_POP 6/8, ELEMENT_DROP 6/8, JITTER 5/8, BLANK_FRAME 8/8).

Limits: the threshold was set on these three trailers, so JJK and Black Clover are no longer held out. An effect that stays inside one small area (the last JJK flag) is still shown. A real mistake that happens during an effect would now be hidden (precision over recall). Not fixed: clean_011 f368 JITTER 0.80 (a clean-footage false alarm that was already there) and FRAME_DUP_DROP 0 of 8 on the injected clips.
## Step 38: TV-vs-BD harness

Built and tested on hand-made pairs and on one stand-in pair from the demo material (planted.mp4 as the "TV" version, fixed.mp4 as the "BD": 1440 frames, 6 fixes found = the 6 planted mistakes, all 6 caught, 1 flag on no fix). No real TV/BD pair was available (`~/Desktop/passato-data/video/tvbd/` does not exist), so no real recall number exists yet: drop `name_tv.mp4` and `name_bd.mp4` there and run `animecheck tvbd ~/Desktop/passato-data/video/tvbd --out ...`.

Limits: a re-grade (BD colour different everywhere) or a different crop beyond 6 px makes the whole frame a difference, and no fix is meaningful (a frame with more than half its blocks different should be read as "the versions are not comparable"; the harness reports the fixes it finds and does not guess). Different frame rates and re-cut footage are not handled. A fix a studio made that Passato cannot see (a redrawn shape with the same colour) counts as missed, which is the honest number. A flag on no fix is shown separately and is not counted as a false alarm.
## Step 39: timesheet importers

Tested on hand-made samples only (CSV, a hold-mark traditional sheet, an in-memory xlsx, XDTS text in a `.tdts` file); no real studio timesheet or real binary TDTS was available. Not read: merged cells, a frame given as seconds + frame in two columns, sheets with several cuts on one worksheet, a layer split over two columns, the old `.xls`, and any TDTS that is not the XDTS text format (refused with a message, not guessed). The blank-cell rule is decided from the sheet and can be wrong on a short sheet (no repeated number and no blank between numbers falls back to "empty"); `--blank` overrides it, and the chosen rule is always printed.
## Step 40: version compare view

Frames are compared by number only: a re-timed version (frames inserted or dropped) shows every later frame as different; no alignment is attempted (the TV-vs-BD harness, Step 38, aligns video). A cut is compared as the camera sees it (all layers stacked), so a change inside one layer that is hidden by another is not seen. A re-graded or differently cropped version differs everywhere. Videos are scanned at 480 px, so a change smaller than about 0.04% of the picture is not boxed; a long clip takes as long as reading it twice. The page is checked in a browser on a synthetic cut pair (screenshots of all four modes, Japanese and English), not on real studio versions.
## Parallel branch: input formats, colour variants, reused cels, held frames, off-model (Steps 32 to 36)

Everything here was built and tested on **synthetic and hand-made art only**: no studio cut with colour variants, 兼用 or 止め declarations was available,
and the declaration formats (`variants`, `variant`, `reused`, `holds` in `palette.json` / `cut.json`) are my reading of the request, not a studio's.

* **`.clip` is not read (Step 32).** CLIP STUDIO PAINT files are a proprietary container (a chunked file with an embedded SQLite database and compressed tile
  data) with no public specification, and there was no sample on this Mac to build or test a parser against. A guessed parser would be unverified code on the path of
  studio deliveries, so none was written. Export from CLIP STUDIO as a PNG or TIFF sequence (`from-images`) or a layered PSD (the PSD adapter). A real `.clip`
  sample would let a reader be built and checked.
* **Image sequences.** 16-bit channels are scaled to 8 bits, so the checks see 8-bit paint (a colour managed at 16 bits loses its lowest 8 bits). Greyscale, indexed and
  CMYK files are refused rather than guessed. A line plane saved without alpha is imported as it is (the paper is opaque) and the notes say so; the adapter does not
  decide which pixels are paper. The web upload does not yet accept PNG / TIFF sequences (only the TGA and PSD folders); the command line does.
* **Colour variants (7.17).** Judged on flat regions only, like 7.1: soft edges and gradients that blend a variant's colours are not counted. A variant whose colours
  are within ΔE 6 of the cut's own tells nothing and a cut that differs only in such colours is not flagged. A drawing is judged wrong only when most of the
  discriminating paint is the other variant (60%); a drawing half in each variant is left to WRONG_COLOR. `synthetic/variants.py` repaints by exact colour, so the
  test cuts are flat.
* **Reused cels (7.18).** Compares files, not intent: a cel that was legitimately touched up (a new highlight) is a difference. The original is found by the path in
  `cut.json`; a moved folder gives a low "cannot be verified" flag. 1 to 3 differing pixels stay below the display line.
* **Held frames (7.19).** Holds come only from `cut.json` (`holds`). The XDTS adapter and the timesheet CSV do not keep hold marks (they collapse them into repeated
  drawing numbers), and a drawing held under one number cannot change, so without a declaration the check has nothing to judge. Wiring the XDTS hold symbols
  into `holds` is a small adapter change that needs a real timesheet to check.
* **Off-model (7.20): low recall by design, not validated on real art.** `scripts/eval_off_model.py` on 6 clean production cuts (960x540, 24 frames, seeds 1 to 6):
  **0 flags** (none at 0.6 or above, none below). The same cuts with one drawing's head squeezed to 55% width (`synthetic/inject_offmodel.py`): found on **5 of 6** at
  0.45 (the low-confidence list), **0 of 6 at 0.6 or above**, 0 flags on other drawings. The strong confidence (0.65) needs a held pose with two like drawings on each side,
  and a walking figure never holds one, so on the production preset it never fires; the hand-made held-pose figures in `tests/test_off_model.py` show it can. One miss (seed 3) is a
  drawing the check could not judge (the figure moved or the neighbours disagreed). Expect a blink, a smear or an intended pose between two like drawings to be flagged
  at 0.45 as well: that is why it is low. Thresholds were set on synthetic figures; real cels are needed before they mean anything for a studio.

## Hard materials (Step 37, SPEC 7.21): what was measured

Four synthetic presets (`textured`, `bg_animation`, `crowd`, `cg_mixed`) and a classifier of layers (`materials.py`, run by `load_cut`). All numbers are on synthetic art.

* **Clean cuts of every new preset: 0 flags at 0.6 or above** (2 seeds each, 960x540 and, for textured and crowd, 1920x1080). Without detection the background and CG presets raised
  20 to 29 and about 637 WRONG_COLOR flags per cut plus 6 FRAME_ORDER ("line file not found") flags; with it they raise none and the layers are listed under 未検査レイヤー.
* **`evalset50_v8` is identical before and after** (`animecheck eval`, 50 cuts: every code's injected / found / missed / false-alarm counts, 0 flags on the 50 clean cuts, 3 low-confidence
  flags on them), so recall is unchanged: WRONG_COLOR 110/110, MISSED_PAINT 98/109, DUST 109/109, LINE_GAP 52/111, WRONG_LAYER 110/111, FRAME_ORDER 110/110, REGISTRATION 12/113, FLICKER 100/117, TRACE_LEFT 110/110.
* **Textured and crowd need no handling on synthetic art.** The pencil-textured preset (stroke alpha dips under the line threshold in places, graphite grain near strokes) raises only 1 to 3 LINE_GAP flags at 0.4,
  and a 72-figure crowd none, because the existing checks already stay quiet on them (palette regions need identical colours; dust has a long guard distance). They are noticed (`Cut.materials`) and still
  checked. A real brush texture or a real crowd of 50 figures at 40 px may do worse: that needs real cels.
* **Classification on the real data at hand** (OpenToonz sample, PaintBucket-Character, the practice pack): no layer is called background, CG or textured. "crowd" fires on the colour-model sheet
  (22 pieces: its labels) and on one PaintBucket frame (24 pieces of 3D-render line dashes), which does nothing because crowd is only noted.
* **The risk of the skip.** A layer is skipped only when it is mostly outside the colour model AND either covers 60% of the frame or is shaded rather than flat. A converted real screenshot (`from-frame`)
  or a cel whose `palette.json` is far from its paint could meet that and be listed as not checked instead of checked; the report always lists it, and `cut.json` `"detect_materials": false` checks it as a cel.
  Real 背景動画 and 3DCG layers were not available; the thresholds are set on synthetic ones.

## Offline updates and the support bundle (Step 38, SPEC 17)

* **An update carries thresholds and wording, not code.** A packaged (PyInstaller) app cannot replace its own code safely, and an overlay of Python modules would not even be loaded by the frozen importer, so a code
  change is a new installer. The update format has a signed file list, so a third kind of file could be added later.
* **Only settings that code reads as `config.NAME` take effect.** `DEFAULT_TOLERANCE_DELTA_E` is copied at import time and is refused; a test fails if another module starts importing a setting by name. A constant that other constants
  in `config.py` were computed from (derived at import) would change only itself.
* **The signature key is the licence key** (domain-separated, so a licence is never an update). One leaked private key would sign both. No key rotation or revocation exists: a bad package can only be undone with `update-rollback`.
  The check of `serial` is against what is installed on this computer, so deleting the updates folder allows an old package again.
* **Not tried in a real browser:** the buttons use a file input and a blob download from the page. The endpoints and the page text are tested against a real server; the click path (file chooser, the download of the zip under the page's
  `default-src 'none'` policy) was not driven with Playwright here.
* **The support bundle keeps cut folder names and the studio name of the licence** (support needs them); the README says so. Home folder and user name are removed by text replacement, so a user name of fewer than 3 characters is not
  replaced by name (the home path still is). A traceback line from a studio's own scripts, if any, is not recognised as private.

## False-alarm filter v0 (Step 39, SPEC 18): measured, NOT recommended

Off by default (`check --false-alarm-filter MODEL.json`). Trained on every flag of the 50 broken cuts of `evalset50_v8` (plus nothing from `feedback.jsonl`: none exists yet), judged at the display line (0.6):

| set | filter | shown flags | false alarms | found / injected | precision | recall |
|---|---|---|---|---|---|---|
| `evalset50_v8`, 5-fold cross-validation (50 cuts; each cut judged by a model that never saw it) | off | 1229 | 8 | 811 / 1000 | 0.9935 | 0.8110 |
| | **on** | 1214 | 6 | 798 / 1000 | 0.9951 | **0.7980** |
| production preset, 8 held-out cuts (960x540, 24 frames, 12 injected errors each, seeds 101 to 108), model trained on all of v8 | off | 158 | 7 | 84 / 96 | 0.9557 | 0.8750 |
| | **on** | 124 | 4 | 61 / 96 | 0.9677 | **0.6354** |

**Verdict: do not turn it on.** Precision rises a little (by 0.002 and 0.012) but recall falls on both (by 1.3 and 24 points): on the production set the filter lowers 3 false alarms and 23 findings that were right.
The "no recall loss" threshold rule holds on the data the model learned from (tested) and does not carry over to other cuts, which is the whole difficulty.

Why, and what would change it:
* **There is almost nothing to filter on synthetic art.** 8 false alarms in 1229 shown flags on v8 (0.65%). A filter that must keep every injected error cannot gain much from 8 examples, and it does not generalise from them. The checks are already tuned for precision on this art.
* **The features are weak for what makes a flag wrong.** A flag is wrong because of drawing knowledge (is this mark part of the character?). Brightness, edge density and box size of a crop say little about that; the check's own confidence carries most of the information already.
* **Real false alarms are not in the data.** The false alarms that matter (DUST on grain, MISSED_PAINT openings, LINE_GAP on open strokes on real cels, see the sections above) have no ground truth here. Judged flags from real cels (正しい / 誤検出 in the app, `export-feedback`, then `eval_filter.py report ... --feedback FILE`) are the data this needs; with a few hundred of them the same script re-measures it and prints the same recommendation.
* The model, threshold and features are one fixed v0: no tuning of regularisation or features was done against the held-out set (it was run once).

## `animecheck run` (Step 41)

* **One cut per run** (except PaintBucket-Character, which gives one report folder per clip). A folder with several TLV levels is refused with the advice to pass them one at a time: a TLV is one level, and the adapter writes one cel letter per cut, so merging several into one cut would be a guess. An episode of cut folders is still `batch` / `episode`.
* **Format detection is by file extension and folder layout, not by looking inside.** A folder that mixes kinds is read as the first of: our cut, PaintBucket-Character, TLV, PSD, TGA, PNG / TIFF. A PNG sequence that sits beside PSDs is therefore never seen. A delivery of our kind with a wrong `cut.json` is refused by the cut loader's message.
* **PSD deliveries still need the studio's `studio_profile.json` and a `palette.json`** (a colour model image goes through `import --palette-image`, which asks questions, so `run` does not take it). No real studio PSD has been through this command yet; the PSD, TGA, PNG and TLV paths are tested on hand-made files and the synthetic cut only.
* **`.clip`, RETAS PaintMan files and Harmony projects are not read** (Section 4). `run` says so and points to the export.
* **The output folder is the report, the converted cut and the retake list together** and can be large for big TGA sequences (the converted cut is PNG). It is kept so the report's close-ups and `fix` keep working.
* **Hardening findings (Step 41).** Measured on this Mac: one 9000x9000 frame peaks at 3.5 GB (about 44 bytes per pixel) and 12 drawings at 4K (two planes each) at 1.8 GB in 13 s. `run` is not memory-aware like `batch`: it only warns when `batch.estimate_folder_mb` exceeds 60% of the RAM, and that estimate is deliberately high (about 5 times the measured peak for a single huge frame), so the warning can appear on a run that would have fit. Pictures over Pillow's limit (about 179 million pixels) are refused by Pillow, as a message. Not tested: Windows paths longer than 260 characters, network drives, a file being written while it is read.
* **False alarms are not changed by this step.** The share of clean real cels that still show a flag at or above 0.6 (13% in the table above) is unchanged; `run` shows the count and the low-confidence count, nothing more.

## The Windows package (Step 42)

* **The CI machine is not a studio PC.** It is an English windows-latest image with Python and developer tools installed (the script takes Python off the PATH and uses no checkout, so the exe is shown to be self-contained, but nothing else is "plain"). It has no antivirus beyond Defender, no Japanese locale, no SmartScreen reputation prompt (a CI run has no browser-downloaded zip), no company policy and no firewall prompt. So the install guide's advice about SmartScreen, antivirus and firewall is from how Windows is documented to behave, **not tested on a real studio PC**.
* **Unsigned.** No code-signing certificate (none bought). The hash file is the allow-listing route for IT.
* **The package is a zip with a console exe, not an installer.** A double-click opens a black console window that must stay open.
* **PSD support in the package** is checked on a PSD delivery made by our own test fixture, not on a real studio PSD.

## TIMING_MISMATCH (Step 43)

* **Needs the delivered frames, which a cut folder does not normally have.** `cut.json` `delivered` must name a video or a folder of frames of the finished cut. Nothing in the converters (`run`, `from-tga`, ...) fills it in, so today it is set by hand. A studio that delivers only the per-drawing cels cannot be checked for timing.
* **Tested on hand-made cuts only** (160x90, solid shapes) and a synthetic cut rendered from itself: no real studio delivery, no real compression of a real finished cut. The thresholds (0.4 same, 1.0 change on 96x54 grey thumbnails) are chosen to sit well above lossless noise and mp4v noise on those; H.264 at low bitrates on real footage may need a larger dead band. Not measured.
* **A delivery that moves all the time is not judged** (a camera move or a pan over every frame): it gets no change flags, so a timing error inside such a shot is missed. A frame-count difference is still reported.
* **Cannot tell which side is wrong.** It says the delivery and the sheet disagree and gives both durations; whether the sheet or the render is right is for a person to decide. A drawing held one frame longer is two flags (that drawing is a frame too long, the next a frame too short).
* **Changes too close together can be matched to the wrong partner** (sheet changes every frame or two with a shift of two frames); the tolerance drops to one frame there, which turns a two-frame shift into a missing and an extra change.

## CUT_EDGE_FRAME (Step 44)

* **Only the first and last frame of a clip.** A stray frame inside an episode file (at the join of two cuts) looks like one more frame of the neighbouring cut, which the picture cannot tell from correct timing, so joins are not examined. Use it on one cut per file.
* **Needs a hard difference.** A stray frame from a similar scene (same location, a different angle, similar colours) can stay under the 0.45 histogram distance and is missed. Two stray frames are not flagged (they may be a deliberate 2-frame flash).
* **No injector and no recall measurement on real footage.** The video injector plants errors inside pictures only, never on the first or last pictures, so `eval-video` shows 0 injected. Tested on hand-made 128x96 clips and on three clean synthetic clips (0 flags). Not tested: real episodes with slates, colour bars or audio tones at the head.
* A clip that opens on a deliberate single-frame flash or title card of a different picture (rare) is flagged; the remedy is the 誤検出 button.

## VIDEO_SPEC (Step 45)

* **No spec, no flag.** The check only runs when the studio profile has `video.width`, `video.height` or `video.fps`; the app has no built-in spec and no screen for entering one yet (the studio profile wizard covers the cel `canvas` only). A studio's spec must be written into `studio_profile.json` by hand.
* **The frame rate is the one the container states** (OpenCV's reading of the file), not measured from the frame timestamps: a variable-frame-rate file reports an average, and a file whose pictures were retimed without rewriting the container is not caught. Cadence problems inside the footage are FRAME_DUP_DROP's.
* **Resolution only, not pixel shape.** Anamorphic or rotated metadata, interlaced field order, colour range and bit depth are not compared.
* Tested on hand-made 128x96 clips written by OpenCV (24, 23.976 and 29.97 fps); not on real studio exports.

## INTERLACE_COMB (Step 46)

* **Measured on synthetic and hand-made pictures only.** The thresholds (activity 6, ratio 3, motion 4, 3 blocks, 20%) come from hand-made line-art scenes woven from two moments and from three clean synthetic clips; no real interlaced anime footage was available. Real combing on soft, blurred or low-contrast footage may be too weak to pass (a textured picture woven the same way produced only 1 combed block in the prototype) and is missed on purpose.
* **Sampled, not every frame.** At most 240 frames are read; a combed frame between samples in a long clip can be missed, though a telecine pattern (two in five) is hit many times. Flags list combed sampled frames only (at most 60 per flag).
* **Needs motion.** Combing exists only where the picture moves; a combed frame whose previous frame looks the same (a hold) shows nothing. A still frame cut from interlaced footage with no motion is not flagged.
* **Dense horizontal patterns that move** (some screen tones, window blinds, scan-line overlays that scroll) can look like a comb and are flagged; the 誤検出 button is the remedy. Not seen in the clean clips.
* The 4:2:0 chroma of an interlaced source (the colour combing) is not examined; only grey levels are.

## BLOCK_BANDING (Step 47)

* **Thresholds are from synthetic and re-encoded clips, not from real studio exports, and are set to flag clear block noise only.** Block noise: clean clips 1.0 to 1.2, libx264 crf 18 up to 1.33 on a single frame, crf 40 and 60 kbit/s about 1.4 to 1.5 (3 clips, one source), DCT-quantised blocks 10 and up. The threshold is 2.0, so **moderate compression (crf 40) is not flagged**. It was first 1.35; on the Linux and Windows CI runners the default OpenCV mp4v encoder made the plain clean test clips (and the studio demo clips) score above that, which the macOS encoder does not, so it was raised. A real episode with grain, a heavy texture or an unusual encoder may sit elsewhere; not measured.
* **Banding is judged on one-level staircases only.** A gradient that has banded *and* been compressed (so its steps are no longer one level) is not seen as banding, and one that has been dithered is not banded. The check says nothing about whether a staircase is wanted: a deliberately posterised background with long one-level steps would be flagged.
* **The encoder's own block noise on smooth gradients counts.** The test encoder (OpenCV mp4v at its default quality) puts block noise on a smooth gradient at every keyframe, and the check flags that, correctly; a smooth gradient therefore cannot be used as clean test content.
* **Not judged below 480 px wide.** The existing 128x96 and 320x180 test clips scored as heavily compressed (a clip encoded twice with mp4v at 320x180 reaches 1.4); below 480 px the check stays silent rather than flag every small encode. A low-resolution proxy of an episode therefore gets no block-noise or banding verdict.
* **Sampled, not every frame** (120 frames; at most 60 listed per flag), and **one frame is never enough** (a run of 4 sampled frames within 12 frames of each other): a single bad frame, such as a keyframe pumping in a long GOP, can be missed.
* Grey levels only: chroma blocking and colour banding in a single channel are not examined.

## The free check (Step 48)

* **Only what is inside the case folder is purged.** The case holds a copy of the delivery; the studio's original (a download, an email attachment, a USB stick) is the operator's to delete (the intake and the purge both say so). Backups of the folder (Time Machine, a cloud sync that the warning does not recognise) keep their own copies. The sync warning looks at folder names (OneDrive, Dropbox, iCloud, Google Drive, ...) and at iCloud Desktop and Documents sync on macOS; it does not know every service.
* **Deletion is ordinary file deletion, not secure erasure.** On an SSD or with snapshots the bytes may remain until overwritten. Full-disk encryption is the real protection.
* **One cut or one clip per case.** A delivery of several cuts (a PaintBucket folder, two clips) is refused. Episode-level free checks are not supported.
* **The review screen is the app's regular one.** A cel case opens the web UI straight into the cut (the same page as the demo mode, so it also shows the guided-demo button); footage opens the video player. There is no single page that shows both a case's status and its flags, and the page does not stop by itself: Ctrl+C in the terminal ends the review.
* **"Confirmed" means a person clicked 正しい.** The export trusts those clicks; it does not re-check the flag. A flag whose clicks were made, then changed on another run of the same cut, uses the last click. Flags below the display line are only sent if a person marked them.
* **The anonymous counts are anonymous by content, not by the folder.** `counts.json` has no name, file or id, but its folder is named by date and number, and the month of intake is in it; whoever knows the date can guess the case.
* The purge-by reminder is printed and listed (`cases`); nothing runs on a schedule, so an overdue case is only noticed when someone runs `cases`.

