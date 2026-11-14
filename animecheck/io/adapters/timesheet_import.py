"""Timesheet importers (SPEC Section 4, Step 39): a timesheet from a CSV or Excel file with flexible column mapping, or from a TDTS / XDTS (OpenToonz, Clip Studio, Toei) file,
into our TimeSheet (``timesheet.csv``).

* ``.xdts`` / ``.tdts``: the text timesheet (first line ``exchangeDigitalTimeSheet Save Data``, then JSON) goes through the XDTS importer (``xdts.py``). Only that variant is read; a ``.tdts``
  that does not start with the string is refused with a message (no other TDTS layout was available to check against).
* ``.csv`` / ``.tsv`` / ``.xlsx``: the header row is found by looking for a frame column (フレーム, コマ, frame, No., 帧 ...); every other headed column is a layer. A header such as
  ``A``, ``Aセル``, ``A 原画`` or ``Layer A`` becomes the layer ``A``; any other heading stays as written (and is reported). The mapping is returned with the result so a person
  can see it and override it (``frame_col``, ``layer_cols``).
* Cells: ``12`` -> ``0012``. A hold mark (``-``, ``|``, ``↓``, ``〃``, ``ー``, ``=``, ``‥``) repeats the cell above. ``×``, ``x`` and ``空`` are an empty cell. A blank cell is empty on a
  sheet that writes a number on every frame (our own format), and a hold on a traditional sheet that writes a number only where it changes: decided from the sheet unless ``blank`` is given.
Nothing is read from outside the file; nothing is guessed silently: every decision is in ``warnings``."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from pydantic import BaseModel, Field

from animecheck.io.adapters.colour_sheet import SheetError, Table, read_table
from animecheck.schemas import TimeSheet

HOLD = {"-", "|", "↓", "〃", "ー", "−", "―", "=", "‥", "…", "''", '"', "↑"}
EMPTY = {"×", "x", "空", "empty", "-x-", "無し", "なし"}
FRAME_WORDS = ("frame", "frames", "フレーム", "コマ", "駒", "no", "no.", "#", "帧", "幀", "f", "fr")


class TimesheetImport(BaseModel):
    sheet: TimeSheet
    frame_col: int | None = None  # None: the row number is the frame
    layer_cols: dict[str, int] = Field(default_factory=dict)  # layer name -> column index
    blank: str = "empty"  # what a blank cell meant: "empty" or "hold"
    warnings: list[str] = Field(default_factory=list)


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip().lower()


def _is_frame_header(s: str) -> bool:
    return _norm(s).rstrip(".") in {w.rstrip(".") for w in FRAME_WORDS}


def _layer_name(heading: str) -> str:
    h = unicodedata.normalize("NFKC", heading).strip()
    m = re.match(r"^(?:layer|lay|layer\s*|レイヤー?|層)?\s*([A-Za-z])(?:\s|$|セル|原画|cel|[-_:：])", h, re.I)
    return m.group(1).upper() if m else h


def _drawing(token: str) -> str | None:
    t = unicodedata.normalize("NFKC", token).strip()
    t = t.strip("()（）[]【】")
    m = re.fullmatch(r"0*(\d{1,4})[a-zA-Z]?", t)
    if not m:
        return None
    return f"{int(m.group(1)):04d}"


def _find_header(rows: list[list[str]]) -> tuple[int, int | None]:
    """(header row, frame column or None). The first row with a frame heading; failing that, the first row with two or more non-numeric headings."""
    for i, row in enumerate(rows[:30]):
        for j, c in enumerate(row):
            if _is_frame_header(c):
                return i, j
    for i, row in enumerate(rows[:30]):
        cells = [c for c in row if c.strip()]
        if len(cells) >= 2 and all(_drawing(c) is None for c in cells):
            return i, None
    raise SheetError("見出し行（フレーム、コマ、A、B…）が見つかりません / No heading row (frame, コマ, A, B ...) found")


def _decide_blank(cols: list[list[str]]) -> str:
    """A column that repeats the same number on consecutive rows writes every frame (blank = empty); one that never repeats but has blanks between numbers writes changes only (blank = hold)."""
    repeats = blanks_between = 0
    for col in cols:
        last = None
        seen_blank_after = False
        for c in col:
            t = c.strip()
            if _drawing(t) is not None:
                if last is not None and _drawing(t) == last:
                    repeats += 1
                if seen_blank_after and last is not None:
                    blanks_between += 1
                last, seen_blank_after = _drawing(t), False
            elif not t and last is not None:
                seen_blank_after = True
    return "hold" if repeats == 0 and blanks_between > 0 else "empty"


def from_table(table: Table, frame_col: int | None = None, layer_cols: dict[str, int] | None = None, blank: str | None = None) -> TimesheetImport:
    rows = [r for r in table.rows]
    head_i, auto_frame = _find_header(rows)
    head = rows[head_i]
    warnings: list[str] = []
    fcol = frame_col if frame_col is not None else auto_frame
    if layer_cols is None:
        layer_cols = {}
        for j, c in enumerate(head):
            if j == fcol or not c.strip():
                continue
            name = _layer_name(c)
            if name == c.strip() and not re.fullmatch(r"[A-Z]", name):
                warnings.append(f"列{j + 1}「{c.strip()}」はそのままレイヤー名にしました / column {j + 1} '{c.strip()}' kept as the layer name")
            if name in layer_cols:
                warnings.append(f"レイヤー名「{name}」が重複: 列{j + 1}は使いません / layer '{name}' appears twice: column {j + 1} is not used")
                continue
            layer_cols[name] = j
    if not layer_cols:
        raise SheetError("レイヤーの列が見つかりません / No layer columns found")
    body = rows[head_i + 1:]
    cols = [[(r[j] if j < len(r) else "") for r in body] for j in layer_cols.values()]
    mode = blank or _decide_blank(cols)
    if blank is None:
        warnings.append("空白のセルは" + ("直前の絵の継続" if mode == "hold" else "空（そのレイヤーは表示なし）") + "として読みました / blank cells were read as " + ("a hold of the drawing above" if mode == "hold" else "empty (the layer is not shown)"))
    layers = list(layer_cols)
    out: dict[int, dict[str, str | None]] = {}
    last: dict[str, str | None] = {n: None for n in layers}
    for k, r in enumerate(body):
        if fcol is None:
            frame = k + 1
        else:
            cell = r[fcol].strip() if fcol < len(r) else ""
            m = re.search(r"\d+", unicodedata.normalize("NFKC", cell))
            if not m:
                if any(c.strip() for c in r):
                    warnings.append(f"フレーム番号のない行{head_i + 2 + k}は読みません / row {head_i + 2 + k} has no frame number and was skipped")
                continue
            frame = int(m.group(0))
        if frame in out:
            warnings.append(f"フレーム{frame}が重複: 最初の行を使いました / frame {frame} appears twice: the first row was used")
            continue
        row: dict[str, str | None] = {}
        for name, j in layer_cols.items():
            raw = unicodedata.normalize("NFKC", r[j] if j < len(r) else "").strip()
            if raw in HOLD or raw in {unicodedata.normalize("NFKC", h) for h in HOLD}:
                val = last[name]
            elif raw.lower() in EMPTY or raw in EMPTY:
                val = None
            elif raw == "":
                val = last[name] if mode == "hold" else None
            else:
                d = _drawing(raw)
                if d is None:
                    warnings.append(f"フレーム{frame} {name}: 「{raw}」は絵の番号として読めません（空として扱います） / frame {frame} {name}: '{raw}' is not a drawing number (read as empty)")
                    val = None
                else:
                    val = d
            row[name] = val
            last[name] = val
        out[frame] = row
    if not out:
        raise SheetError("フレームの行がありません / No frame rows")
    frames = sorted(out)
    if frames[0] != 1:
        warnings.append(f"最初のフレームは{frames[0]}です（1ではありません） / the first frame is {frames[0]}, not 1")
    gaps = [f for a, f in zip(frames, frames[1:], strict=False) if f != a + 1]
    if gaps:
        warnings.append(f"フレーム番号が飛んでいます（{gaps[0]}の前など） / frame numbers skip (before frame {gaps[0]})")
    return TimesheetImport(sheet=TimeSheet(layers=layers, rows=out), frame_col=fcol, layer_cols=layer_cols, blank=mode, warnings=warnings)


def import_timesheet(path: str | Path, data: bytes | None = None, sheet: str | None = None, frame_col: int | None = None, layer_cols: dict[str, int] | None = None,
                     blank: str | None = None) -> TimesheetImport:
    name = str(path)
    suffix = Path(name).suffix.lower()
    if suffix in (".xdts", ".tdts"):
        from animecheck.io.adapters.xdts import XdtsError, parse_xdts_text

        text = (data if data is not None else Path(name).read_bytes()).decode("utf-8-sig", errors="replace")
        if not text.lstrip().startswith("exchangeDigitalTimeSheet Save Data"):
            raise SheetError("このTDTS/XDTSはテキスト形式（exchangeDigitalTimeSheet Save Data）ではありません。対応していません / This TDTS/XDTS is not the text format (exchangeDigitalTimeSheet Save Data); it is not supported")
        try:
            imp = parse_xdts_text(text)
        except XdtsError as e:
            raise SheetError(str(e)) from e
        return TimesheetImport(sheet=imp.timesheet, warnings=[f"{len(imp.ignored)}件を読み飛ばしました / {len(imp.ignored)} item(s) ignored"] if imp.ignored else [])
    table = read_table(name, data, sheet)
    return from_table(table, frame_col, layer_cols, blank)
