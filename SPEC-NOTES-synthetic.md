# SPEC notes from the synthetic generator and injector (Steps 2 and 3)

Written by the synthetic session. SPEC.md is owned by the `checks` branch tonight, so these are
proposals and recorded decisions, not edits. Each point says where Section 6 (injector) and
Section 7 (checks) disagree, what we decided, and which side changes.

| # | Conflict | Decision | Side that changes |
|---|----------|----------|-------------------|
| 1 | **DUST size.** 6 makes specks 2 to 10 px wide (up to about 78 px in area). 7.3 only flags components under 12 px in area, which misses nearly every speck 4 px or wider. | 7.3 threshold becomes area under 100 px. Injector keeps 2 to 10 px specks. | checks, after merge |
| 2 | **MISSED_PAINT blobs.** 6 erases blobs of 50 to 2000 px. 7.2 only flags an enclosed area when more than half of it is unpainted, so a blob inside a large region is never flagged. | 7.2 also flags any unpainted blob of at least 30 px inside an enclosed area (already agreed with the checks branch). Injector keeps its blobs. | checks |
| 3 | **WRONG_COLOR with another part's colour.** 6 recolours half of the cases to another part's valid palette colour. 7.1 accepts any colour within delta E 2 of a palette colour, so these are invisible to it. | WRONG_COLOR uses off-palette colours only (delta E 4 to 12 from the original and at least 4 from every palette colour). The "another part's colour on a single held drawing" case is a FLICKER injection. | injector (done) |
| 4 | **FRAME_ORDER swap.** 6 swaps two drawing numbers. The injector swaps them on the timesheet. None of the five rules in 7.6 catches that. | Add a low-confidence 7.6 rule, "drawing numbers not ascending in sheet order". Injector keeps its swap. | checks, after merge |
| 5 | **REGISTRATION shift.** 6 injects 3 to 12 px shifts. 7.7 only flags shifts over 15 percent of frame width (about 288 px at 1920). | Stays best effort (Section 10). 7.7's jump-and-jump-back rule is the path. Injector keeps 3 to 12 px. | none now |
| 6 | **WRONG_LAYER and 7.1.** A shadow blob moved onto the paint layer is a region whose colour matches a shadow entry. 7.1 compares paint regions against normal colours only, so it will also raise WRONG_COLOR on it, which eval counts as a false alarm. | 7.1 must skip colours that match a shadow entry within tolerance, leaving them to 7.5. | checks |
| 7 | **truth.json shape.** `bbox` is `[x0, y0, x1, y1]` with x1, y1 exclusive (the SPEC 6 example format), while `Flag.bbox` is `(x, y, w, h)`, so eval must convert. The injector adds optional fields `plane`, `frames`, `drawings` and `boxes` (one box per speck, since DUST `bbox` is their union), all omitted from the JSON when empty. | Confirmed. Model lives in `animecheck/synthetic/truth.py`. | none |

## Where the numbers live
Every Section 6 number the injector uses is a named constant at the top of
`animecheck/synthetic/inject.py` (`OFF_COLOR_DE`, `MISSED_BLOB_AREA`, `DUST_SIZE`, `DUST_COUNT`,
`GAP_LENGTH`, `SHIFT_RANGE`, `TRACE_RADIUS`, `WRONG_LAYER_BLOB_AREA`), so a future SPEC change is a
one-line edit.
