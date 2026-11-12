# Performance

SPEC 11 target: under 0.5 s per 1080p drawing with all checks. Measured on a 12-core Apple Silicon laptop, 4 worker processes at most.
Times are per drawing with every check run; before = the commit before the Palette/Flicker work (`e28bf53`), after = the final code.
Before and after were run back to back, because this machine's speed drifts by 10 to 40% over an hour; the unchanged checks
(MissedPaint, Dust, TraceLines, LineGap) agree within 3% between the two runs, which is the control.

What changed (no threshold or rule was touched): the colour-region finder shared by Palette, Flicker and WrongLayer uses a packed
colour key and per-colour bounding boxes; `nearest()` is looked up once per colour; a drawing's line layer is read and dilated once
for its paint and shadow images; Flicker's blurred line alpha is kept between neighbouring pairs. `tests/test_speedups_unchanged.py`
keeps the original brute-force logic as a yardstick.

The earlier LINE_GAP and DUST speed-up (no whole-frame work per gap and per speck) is already in the "before" below, so it does not
show in these tables. Its own measurement, on the same real frames 02 and 04: LINE_GAP 1,519 to 183 ms per drawing, DUST 294 to 108 ms.

### Synthetic clean evalset (evalset50_v8, 50 cuts, 1920x1080) (1161 drawings)

| check | before ms/drawing | after ms/drawing | speed-up |
|---|---|---|---|
| Palette | 66.8 | 29.0 | 2.31x |
| MissedPaint | 35.8 | 34.8 | 1.03x |
| Dust | 33.2 | 32.2 | 1.03x |
| FrameOrder | 12.4 | 11.7 | 1.05x |
| Flicker | 89.5 | 61.7 | 1.45x |
| WrongLayer | 66.3 | 37.8 | 1.75x |
| TraceLines | 17.9 | 17.3 | 1.03x |
| LineGap | 33.4 | 33.0 | 1.01x |
| Registration | 0.1 | 0.1 | - |
| **All checks** | **355.3** | **257.6** | **1.38x** |

### Real frames 02 and 04 (about 3000x1700, converted screenshots) (2 drawings)

| check | before ms/drawing | after ms/drawing | speed-up |
|---|---|---|---|
| Palette | 227.0 | 136.5 | 1.66x |
| MissedPaint | 85.9 | 84.5 | 1.02x |
| Dust | 102.3 | 104.3 | 0.98x |
| FrameOrder | 34.3 | 34.7 | 0.99x |
| Flicker | 222.5 | 135.2 | 1.65x |
| WrongLayer | 0.0 | 0.0 | - |
| TraceLines | 51.9 | 52.3 | 0.99x |
| LineGap | 175.1 | 176.2 | 0.99x |
| Registration | 0.0 | 0.0 | - |
| **All checks** | **898.9** | **723.8** | **1.24x** |

## 4K (3840x2160, 40 drawings, one process)

| | before | after |
|---|---|---|
| all checks, seconds per drawing | 1.12 | 0.86 |
| peak memory | 1199 MB | 1273 MB |

Target for 4K was under 2 s per drawing. The peak is about 6% higher after the change because the two most recent blurred line
arrays are kept for Flicker.

## Episode batch (50 generated cuts: 13 at 720p, 27 at 1080p, 6 at 1440p, 4 at 4K; 1,080 drawings; 4 workers)

| | before | after (`--memory-gb 4.8`, a 60% share of an 8 GB machine) |
|---|---|---|
| wall time | 122 s | 111 s |
| peak memory, batch plus all workers | 5.3 GB | 3.2 GB |

`animecheck batch` now plans memory: each cut's peak is estimated from its frame size and drawing count, cuts start only while the
running estimates fit the budget (60% of RAM by default, `--memory-gb` to change it), biggest first, and each worker handles one cut
and exits, because an idle worker keeps the memory its last cut grew to. All 50 reports have identical flags before and after.

An earlier measurement on a 300-cut episode (mixed sizes up to 4K), taken before the last registration fix and with 12 workers:
before 446 s and a 9.7 GB peak (over an 8 GB machine); after, on the 4.8 GB plan, 501 s and a 4.9 GB peak.
That run was not repeated on the final code.

## Flags are unchanged

Every flag (code, layer, drawing, frames, box, confidence to 3 decimals, messages) was compared in order, old code against the final
code: 1,280 flags on the 100 evalset cuts (clean and broken), 11,592 on the 11 real frames, 1 on the 4K cut, and every flag in the
50 batch reports: 0 differences. The 50 clean evalset cuts have 0 flags at or above 0.6 (3 below it).
