"""XDTS importer: Toei's open digital timesheet format -> our TimeSheet (SPEC.md Section 4).

XDTS is a text file. The first line is the string ``exchangeDigitalTimeSheet Save Data``; the rest
is JSON. Clip Studio Paint EX, OpenToonz and Toei Animation's Digital Exposure Sheet read and write it.

Sources (the field names below are facts taken from these, nothing is copied):
* Celsys, "XDTS file format", document dated 2022/12/06, a JSON Schema for versions 5 and 10:
  https://www.celsys.com/en/xdts/ (PDF: XDTSFileFormat_ver10_en.pdf). The official spec.
* OpenToonz, ``toonz/sources/toonz/xdtsio.cpp`` and ``xdtsio.h``, a working reader and writer. It is
  where the spec is silent: how holds are written and which markers an importer should expect.

What the importer does
----------------------
* ``timeTables[i].fields[]`` with ``fieldId`` 0 (cells) are read. Each ``tracks[]`` entry is one
  column; its layer name is ``timeTableHeaders[]`` (``fieldId`` 0) ``names[trackNo]``.
* ``frame`` is 0-based and our frames are 1-based, so frame ``n`` becomes row ``n + 1``. ``duration``
  is the number of rows.
* A cell number such as ``"12"`` becomes the 4-digit drawing number ``"0012"``.
* Holds are not repeated in the file (OpenToonz writes an entry only where the cell changes): a cell
  stays on screen until the next entry in its track. The importer fills the gaps.
* Special strings: ``SYMBOL_NULL_CELL`` is an empty cell. ``SYMBOL_HYPHEN`` ("continue the previous
  instruction") and ``SYMBOL_TICK_1`` / ``SYMBOL_TICK_2`` (in-between and reverse-sheet marks, drawn
  on a cell that keeps showing) all hold the previous cell. Rows before a track's first entry, and
  an empty ``values`` array, are empty cells.
* A ``SYMBOL_NULL_CELL`` entry at or after ``duration`` is the end-of-column marker OpenToonz writes
  and is dropped silently.

What is ignored, on purpose (each is also reported in ``XdtsImport.ignored``)
-----------------------------------------------------------------------------
* ``fieldId`` 3 (dialog) and 5 (camerawork) tracks and their headers: nothing to check there.
* Every timetable after the one selected (default: the first, as OpenToonz does).
* ``header.cut`` and ``header.scene`` are returned but not used by any check.
* ``subversion`` (``"p1"``, an extension) and ``data[].options`` (keyframe / reference-frame marks).
* ``data[]`` entries whose ``id`` is not 0 (the spec supports only 0) and values after the first in a
  cell entry (cells carry one value).
* ``name`` is returned, not used.

What is refused, because guessing would give a wrong timesheet (and false FRAME_ORDER flags)
-------------------------------------------------------------------------------------------
* A file without the first-line string, bad JSON, a ``version`` other than 5 or 10.
* Cell numbers with a letter suffix (``"12A"``): our drawing numbers are four digits.
* Unknown special strings, a negative ``frame`` (the spec requires 0 or more; OpenToonz carries a
  workaround for one Clip Studio export quirk that is not documented, so it is not guessed at here),
  two entries on the same frame, and entries past ``duration`` other than the end marker.
* Layer names that are not a single letter, unless you pass ``layer_map`` (for example
  ``{"cel1": "A"}``), because our files are named ``A_0001.png``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from animecheck.schemas import TimeSheet

IDENTIFIER = "exchangeDigitalTimeSheet Save Data"
SUPPORTED_VERSIONS = (5, 10)
FIELD_CELL, FIELD_DIALOG, FIELD_CAMERAWORK = 0, 3, 5
NULL_CELL = "SYMBOL_NULL_CELL"
HOLD_MARKS = ("SYMBOL_HYPHEN", "SYMBOL_TICK_1", "SYMBOL_TICK_2")
MAX_DRAWING = 9999

_DIGITS = re.compile(r"^\d+$")
_NUMBER_WITH_SUFFIX = re.compile(r"^\d+[A-Za-z]+$")
_LAYER = re.compile(r"^[A-Za-z]$")


class XdtsError(ValueError):
    """The file is not a usable XDTS timesheet."""


class XdtsImport(BaseModel):
    timesheet: TimeSheet
    name: str
    duration: int
    version: int
    cut: str | None = None
    scene: str | None = None
    ignored: list[str] = Field(default_factory=list)


def _load_json(text: str) -> dict:
    first, _, rest = text.lstrip("﻿").partition("\n")
    if first.strip() != IDENTIFIER:
        raise XdtsError(f"not an XDTS file: the first line must be {IDENTIFIER!r}")
    try:
        data = json.loads(rest)
    except json.JSONDecodeError as e:
        raise XdtsError(f"XDTS JSON is not valid: {e}") from e
    if not isinstance(data, dict):
        raise XdtsError("XDTS JSON must be an object")
    return data


def _need(obj: dict, key: str, where: str):  # type: ignore[no-untyped-def]
    if key not in obj:
        raise XdtsError(f"missing {key!r} in {where}")
    return obj[key]


def _cell_token(entry: dict, where: str) -> str | None:
    """The cell string of one frame entry, or None for an empty ``values`` list."""
    data = entry.get("data")
    if not isinstance(data, list):
        raise XdtsError(f"{where}: 'data' must be a list")
    chosen = [d for d in data if isinstance(d, dict) and d.get("id", 0) == 0]
    if not chosen:
        return None
    values = chosen[0].get("values")
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise XdtsError(f"{where}: 'values' must be a list of strings")
    return values[0].strip() if values else None


def _drawing(token: str, where: str) -> str:
    if _DIGITS.match(token):
        n = int(token)
        if n > MAX_DRAWING:
            raise XdtsError(f"{where}: drawing number {token} does not fit four digits")
        return f"{n:04d}"
    if _NUMBER_WITH_SUFFIX.match(token):
        raise XdtsError(f"{where}: cell {token!r} has a letter suffix; drawing numbers here are four digits")
    raise XdtsError(f"{where}: unknown cell value {token!r}")


def _track_cells(track: dict, duration: int, where: str) -> list[str | None]:
    """One drawing number (or None) per row 0..duration-1, holds filled in."""
    entries: dict[int, str | None] = {}
    for fr in _need(track, "frames", where):
        frame = _need(fr, "frame", where)
        if not isinstance(frame, int) or isinstance(frame, bool):
            raise XdtsError(f"{where}: 'frame' must be an integer")
        if frame < 0:
            raise XdtsError(f"{where}: negative frame {frame} is not allowed by the XDTS spec")
        token = _cell_token(fr, f"{where} frame {frame}")
        if frame >= duration:
            if token == NULL_CELL:
                continue  # end-of-column marker
            raise XdtsError(f"{where}: entry on frame {frame}, past the duration of {duration}")
        if frame in entries:
            raise XdtsError(f"{where}: two entries on frame {frame}")
        entries[frame] = token

    cells: list[str | None] = []
    current: str | None = None
    for frame in range(duration):
        if frame in entries:
            token = entries[frame]
            if token is None or token == NULL_CELL:
                current = None
            elif token in HOLD_MARKS:
                pass  # keep the previous cell (None if there is none)
            else:
                current = _drawing(token, f"{where} frame {frame}")
        cells.append(current)
    return cells


def parse_xdts_text(
    text: str, *, layer_map: dict[str, str] | None = None, timetable: int = 0
) -> XdtsImport:
    data = _load_json(text)
    version = _need(data, "version", "the file")
    if version not in SUPPORTED_VERSIONS:
        raise XdtsError(f"XDTS version {version!r} is not supported (supported: {list(SUPPORTED_VERSIONS)})")
    tables = _need(data, "timeTables", "the file")
    if not isinstance(tables, list) or not tables:
        raise XdtsError("'timeTables' must be a non-empty list")
    if not 0 <= timetable < len(tables):
        raise XdtsError(f"timetable {timetable} does not exist; the file has {len(tables)}")
    table = tables[timetable]
    where = f"timeTables[{timetable}]"

    duration = _need(table, "duration", where)
    if not isinstance(duration, int) or isinstance(duration, bool) or duration < 1:
        raise XdtsError(f"{where}: 'duration' must be an integer of at least 1")
    name = str(_need(table, "name", where))

    ignored: list[str] = []
    if len(tables) > 1:
        ignored.append(f"{len(tables) - 1} other timetable(s) not imported")
    if "subversion" in data:
        ignored.append(f"subversion {data['subversion']!r} and any keyframe / reference-frame options")

    names: list[str] = []
    for h in _need(table, "timeTableHeaders", where):
        if h.get("fieldId") == FIELD_CELL:
            names = [str(n).strip() for n in _need(h, "names", f"{where} header")]
            break
    if not names:
        raise XdtsError(f"{where}: no layer names (a timeTableHeaders entry with fieldId 0)")

    tracks: list[dict] = []
    for field in table.get("fields", []):
        fid = field.get("fieldId")
        if fid == FIELD_CELL:
            tracks += list(_need(field, "tracks", f"{where} cell field"))
        elif fid in (FIELD_DIALOG, FIELD_CAMERAWORK):
            label = "dialog" if fid == FIELD_DIALOG else "camerawork"
            ignored.append(f"fieldId {fid} ({label}): {len(field.get('tracks', []))} track(s) not imported")
        else:
            raise XdtsError(f"{where}: unknown fieldId {fid!r}")

    layer_map = layer_map or {}
    by_track: dict[int, list[str | None]] = {}
    layer_of: dict[int, str] = {}
    for track in tracks:
        no = _need(track, "trackNo", where)
        if not isinstance(no, int) or isinstance(no, bool) or no < 0:
            raise XdtsError(f"{where}: 'trackNo' must be an integer of 0 or more")
        if no in by_track:
            raise XdtsError(f"{where}: trackNo {no} appears twice")
        cells = _track_cells(track, duration, f"{where} track {no}")
        raw = names[no] if no < len(names) else ""
        if not raw:
            if any(c is not None for c in cells):
                raise XdtsError(f"{where}: track {no} has cells but no layer name")
            ignored.append(f"track {no}: empty and unnamed")
            continue
        layer = layer_map.get(raw, raw)
        if not _LAYER.match(layer):
            raise XdtsError(
                f"layer name {raw!r} is not a single letter, which our file names (A_0001.png) need; "
                f"pass layer_map, for example {{{raw!r}: 'A'}}"
            )
        if layer in layer_of.values():
            raise XdtsError(f"two tracks map to layer {layer!r}")
        by_track[no] = cells
        layer_of[no] = layer
    if not by_track:
        raise XdtsError(f"{where}: no cell tracks")

    order = sorted(by_track)
    layers = [layer_of[no] for no in order]
    rows = {f + 1: {layer_of[no]: by_track[no][f] for no in order} for f in range(duration)}
    header = data.get("header") or {}
    return XdtsImport(
        timesheet=TimeSheet(layers=layers, rows=rows),
        name=name,
        duration=duration,
        version=version,
        cut=header.get("cut"),
        scene=header.get("scene"),
        ignored=ignored,
    )


def parse_xdts(
    path: str | Path, *, layer_map: dict[str, str] | None = None, timetable: int = 0
) -> XdtsImport:
    """Read an XDTS file. See the module docstring for what is read, ignored and refused."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise XdtsError(f"cannot read {path}: {e}") from e
    return parse_xdts_text(text, layer_map=layer_map, timetable=timetable)


def timesheet_csv(sheet: TimeSheet) -> str:
    """The timesheet in our timesheet.csv format (SPEC Section 4), ready to drop into a cut folder."""
    lines = ["frame," + ",".join(sheet.layers)]
    for frame in sheet.frames:
        lines.append(f"{frame}," + ",".join(sheet.rows[frame].get(layer) or "" for layer in sheet.layers))
    return "\n".join(lines) + "\n"
