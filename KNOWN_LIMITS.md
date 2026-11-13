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
* **Open tip, `resized` + `hair_strands`: a 0.9 false alarm, not fixed.** Seeds 1 and 6 at 1280x720 (drawing A_0004 of four; the
  other three drawings are clean) each give one LINE_GAP at 0.9. A tapering strand tip sits next to a long outline; the resize
  merges the strand's two edges into one skeleton end and leaves a short skeleton spur on the outline, the two ends face each
  other, and the paint shows a break (consequence, 0.9). In plain art the two edges stay apart and the tip is recognised as open.
  Tried, within the rule "only lower confidence for open tapering tips": a tapering end (width ratio under 0.8) more than 4 px
  out of line with the other end scores 0.4. It fixed seed 1 but not seed 6 (whose merged-edge ends measure as not tapering,
  ratios 1.3 and 1.6), and it turned two of the 52 injected gaps found on `evalset50_v8` into misses, so it was reverted.
  `resized` and `aa_lines` alone, and `aa_lines` + `hair_strands`, are clean. Two tests mark the two seeds as expected failures,
  so a fix is noticed.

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
