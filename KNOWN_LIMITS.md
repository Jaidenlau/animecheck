# Known limits

Things the checks do not do well on the synthetic evalset (`animecheck make-evalset --seeds 50 --errors 20 --presets rotate`,
then `animecheck eval`), left as they are on purpose. Both need real studio files before they can be tuned honestly.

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

Numbers: precision 0.92, recall 0.11 (12 of 113 injected shifts found), 1 false alarm, 0 on clean cuts.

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
