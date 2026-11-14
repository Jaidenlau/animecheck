"""色指定表 (the colour model sheet a studio sends) -> palette.json, from a CSV or an .xlsx, with the standard library only (SPEC 18).

The sheet is read into a grid of text (``read_table``). ``detect`` proposes which column is the part name, the normal colour, the shadow (影), the second shadow (影2), the highlight and so on, from the
headings in Japanese, English or Chinese; the proposal is shown as a preview and can be changed (``Mapping``). ``build`` turns the rows into a ``Palette`` and says, in a list of warnings, every cell it
could not read and every row it left out: nothing is guessed silently. Colours may be written ``#RRGGBB``, ``RRGGBB``, ``R,G,B``, ``R G B``, ``R-G-B``, ``R255 G200 B180`` or ``rgb(r, g, b)``, or in three
columns (``基本R`` ``基本G`` ``基本B``). The sheet is only read.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from pydantic import BaseModel, Field

from animecheck import config
from animecheck.io.adapters.palette_image import DEFAULT_LINE_COLOR, DEFAULT_TRACE_COLORS
from animecheck.schemas import RGB, Palette, PalettePart

MAX_MEMBER_BYTES = 60 * 1024 * 1024  # an .xlsx member that unpacks to more than this is refused (a zip bomb, not a colour sheet)
ENCODINGS = ("utf-8-sig", "cp932", "euc-jp")  # UTF-16 only with its byte order mark (cp932 bytes can look like UTF-16 without one)
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}

ROLES = ("name", "name_ja", "layer", "character", "normal", "shadow", "shadow2", "highlight")
# heading words per role (compared after normalising: width, case, spaces). The longest matching word decides, so 影2 beats 影.
WORDS: dict[str, tuple[str, ...]] = {
    "shadow2": ("影2", "2影", "影２", "二段影", "2段影", "濃い影", "シャドウ2", "シャドー2", "shadow2", "shadow 2", "2nd shadow", "第二影", "第2影", "阴影2", "二影"),
    "shadow": ("影1", "1影", "影", "シャドウ", "シャドー", "陰影", "shadow", "阴影", "一影", "第一影"),
    "highlight": ("ハイライト", "光", "照り", "highlight", "高光", "高亮"),
    "normal": ("基本色", "基本", "通常", "ベース", "ノーマル", "地色", "固有色", "本体", "塗り", "normal", "base", "main", "基础色", "基础", "底色", "标准色"),
    "layer": ("レイヤー", "レイヤ", "層", "layer", "图层", "セル層"),
    "character": ("キャラクター", "キャラ", "character", "chara", "角色"),
    "name_ja": ("日本語名", "和名", "表示名", "name_ja", "name ja", "日文名"),
    "name": ("部位", "パーツ名", "パーツ", "部分", "名前", "名称", "part", "name", "零件", "部件", "名字"),
}
CHANNEL = re.compile(r"^(.*?)[\s_\-]*([rgb]|赤|緑|青)$")
CHANNEL_INDEX = {"r": 0, "赤": 0, "g": 1, "緑": 1, "b": 2, "青": 2}


class SheetError(ValueError):
    """Bilingual message."""


class Table(BaseModel):
    sheets: list[str] = Field(default_factory=list)
    sheet: str = ""
    rows: list[list[str]] = Field(default_factory=list)


class Mapping(BaseModel):
    """Which column means what. ``columns`` maps a column index to a role, or to ``role.r`` / ``role.g`` / ``role.b`` for a colour split over three columns; a column left out is ignored."""

    header_row: int = 0
    columns: dict[int, str] = Field(default_factory=dict)


class Built(BaseModel):
    palette: Palette | None = None
    warnings: list[str] = Field(default_factory=list)
    used: int = 0
    skipped: int = 0


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip().lower().replace(" ", "").replace("　", "")


# ---------------------------------------------------------------------------------------------------------------- reading
def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    for enc in ENCODINGS:
        try:
            return data.decode(enc)
        except UnicodeError:
            continue
    raise SheetError("文字コードを判別できません。UTF-8のCSVとして保存し直してください / Cannot tell the text encoding. Save the sheet again as a UTF-8 CSV")


def _read_csv(data: bytes) -> Table:
    text = _decode(data)
    head = "\n".join(text.splitlines()[:8])
    delim = max((",", "\t", ";"), key=head.count) if any(d in head for d in (",", "\t", ";")) else ","
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]
    return Table(sheets=["CSV"], sheet="CSV", rows=_trim(rows))


def _trim(rows: list[list[str]]) -> list[list[str]]:
    out = []
    for r in rows:
        while r and not r[-1].strip():
            r = r[:-1]
        out.append(r)
    while out and not out[-1]:
        out.pop()
    return out


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):  # type: ignore[union-attr]
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element | None:
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_MEMBER_BYTES or name.startswith("/") or ".." in name:
        raise SheetError("このExcelファイルは大きすぎるか、正しくありません / This Excel file is too large or not valid")
    data = z.read(name)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise SheetError("このExcelファイルは正しくありません / This Excel file is not valid")
    return ET.fromstring(data)


def _read_xlsx(data: bytes, sheet: str | None) -> Table:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise SheetError("Excel（.xlsx）として開けません / Cannot open this as an Excel (.xlsx) file") from e
    wb = _xml(z, "xl/workbook.xml")
    if wb is None:
        raise SheetError("Excel（.xlsx）として開けません / Cannot open this as an Excel (.xlsx) file")
    rels = _xml(z, "xl/_rels/workbook.xml.rels")
    target = {r.get("Id"): r.get("Target", "") for r in (rels if rels is not None else [])}
    sheets = []
    for s in wb.findall(".//m:sheets/m:sheet", NS):
        path = target.get(s.get(f"{{{NS['r']}}}id"), "")
        path = path.lstrip("/")
        sheets.append((s.get("name", ""), path if path.startswith("xl/") else "xl/" + path))
    if not sheets:
        raise SheetError("シートがありません / The workbook has no sheet")
    names = [n for n, _ in sheets]
    chosen = sheet if sheet in names else names[0]
    shared: list[str] = []
    ss = _xml(z, "xl/sharedStrings.xml")
    if ss is not None:
        for si in ss.findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    ws = _xml(z, dict(sheets)[chosen])
    if ws is None:
        raise SheetError("シートを読み込めません / Cannot read the sheet")
    grid: dict[int, dict[int, str]] = {}
    for rn, row in enumerate(ws.findall(".//m:sheetData/m:row", NS)):
        r_idx = int(row.get("r", rn + 1)) - 1
        for c in row.findall("m:c", NS):
            col = _col(c.get("r", "A1"))
            t = c.get("t")
            v = c.find("m:v", NS)
            if t == "s" and v is not None and v.text is not None:
                text = shared[int(v.text)] if int(v.text) < len(shared) else ""
            elif t == "inlineStr":
                text = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
            elif v is not None and v.text is not None:
                text = v.text
                if t in (None, "n") and re.fullmatch(r"-?\d+\.0+", text):
                    text = text.split(".")[0]
            else:
                text = ""
            grid.setdefault(r_idx, {})[col] = text.strip()
    rows = []
    for r in range(max(grid) + 1 if grid else 0):
        cells = grid.get(r, {})
        rows.append([cells.get(c, "") for c in range(max(cells) + 1)] if cells else [])
    return Table(sheets=names, sheet=chosen, rows=_trim(rows))


def read_table(path_or_name: str | Path, data: bytes | None = None, sheet: str | None = None) -> Table:
    """The sheet as a grid of text. ``data`` are the bytes when the file is not on disk (an upload); the name decides the format."""
    name = str(path_or_name)
    suffix = Path(name).suffix.lower()
    if data is None:
        data = Path(name).read_bytes()
    if suffix in (".csv", ".tsv", ".txt"):
        return _read_csv(data)
    if suffix == ".xlsx":
        return _read_xlsx(data, sheet)
    if suffix == ".xls":
        raise SheetError("古い形式（.xls）は読み込めません。Excelで .xlsx か CSV に保存し直してください / The old .xls format is not supported. Save it again as .xlsx or CSV")
    raise SheetError("CSV か Excel（.xlsx）のファイルを指定してください / Give a CSV or Excel (.xlsx) file")


# ---------------------------------------------------------------------------------------------------------------- colours
def parse_colour(text: str) -> RGB | None:
    """``#RRGGBB``, ``RRGGBB``, ``#RGB``, ``R,G,B``, ``R G B``, ``R-G-B``, ``R255 G200 B180``, ``rgb(r,g,b)`` -> (r, g, b); None when it is not a colour."""
    t = unicodedata.normalize("NFKC", text).strip()
    if not t:
        return None
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", t)
    if m and (t.startswith("#") or re.search(r"[a-fA-F]", t) or len(t) == 6):
        h = m.group(1)
        if t.startswith("#") or re.search(r"[a-fA-F]", t) or not re.fullmatch(r"\d{1,3}", t):
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.fullmatch(r"#([0-9a-fA-F]{3})", t)
    if m:
        return tuple(int(c * 2, 16) for c in m.group(1))  # type: ignore[return-value]
    tagged = re.findall(r"[RrGgBb赤緑青]\s*[:=：]?\s*(\d{1,3})", t)
    if len(tagged) == 3 and re.fullmatch(r"(?:[RrGgBb赤緑青]\s*[:=：]?\s*\d{1,3}[\s,/]*){3}", t):
        nums = [int(x) for x in tagged]
    else:
        nums = [int(x) for x in re.findall(r"\d+", t)] if re.fullmatch(r"(?:rgb\()?\s*\d{1,3}\s*(?:[,\s\-/]\s*\d{1,3}\s*){2}\)?", t, re.I) else []
    if len(nums) == 3 and all(0 <= n <= 255 for n in nums):
        return nums[0], nums[1], nums[2]
    return None


# ---------------------------------------------------------------------------------------------------------------- the mapping
def classify(heading: str) -> tuple[str, int | None] | None:
    """(role, channel index or None) for a heading, or None when it means nothing to us."""
    h = _norm(heading)
    if not h:
        return None
    chan: int | None = None
    m = CHANNEL.match(h)
    base = h
    if m and m.group(1):
        base, chan = m.group(1), CHANNEL_INDEX[m.group(2)]
    best: tuple[int, str] | None = None
    for role in ROLES:
        for w in WORDS.get(role, ()):
            if _norm(w) in base and (best is None or len(_norm(w)) > best[0]):
                best = (len(_norm(w)), role)
    if best is None:
        return None
    return best[1], chan


def detect(table: Table) -> Mapping:
    """The most likely heading row (among the first 15) and the role of each column under it."""
    best_row, best_score, best_cols = 0, -1, {}
    for i, row in enumerate(table.rows[:15]):
        cols: dict[int, str] = {}
        taken: set[str] = set()
        for j, cell in enumerate(row):
            c = classify(cell)
            if c is None:
                continue
            role, chan = c
            key = role if chan is None else f"{role}.{'rgb'[chan]}"
            if key in taken:
                continue
            taken.add(key)
            cols[j] = key
        score = len(cols) + (3 if "name" in cols.values() else 0) + (3 if "normal" in cols.values() or any(v.startswith("normal.") for v in cols.values()) else 0)
        if score > best_score:
            best_row, best_score, best_cols = i, score, cols
    return Mapping(header_row=best_row, columns=best_cols)


# ---------------------------------------------------------------------------------------------------------------- building
def _slug(text: str, used: set[str], n: int) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", unicodedata.normalize("NFKC", text)).strip("_").lower()
    base = s if s else f"part{n:02d}"
    name, k = base, 2
    while name in used:
        name, k = f"{base}_{k}", k + 1
    used.add(name)
    return name


def _cell(row: list[str], j: int) -> str:
    return row[j].strip() if j < len(row) else ""


def build(table: Table, mapping: Mapping, character: str | None = None, line_color: RGB | None = None, tolerance_delta_e: float = config.DEFAULT_TOLERANCE_DELTA_E, source_name: str = "") -> Built:
    out = Built()
    cols = mapping.columns
    role_col: dict[str, int] = {}
    split: dict[str, dict[int, int]] = {}  # role -> channel -> column
    for j, key in cols.items():
        if "." in key:
            role, ch = key.split(".")
            split.setdefault(role, {})["rgb".index(ch)] = j
        else:
            role_col.setdefault(key, j)
    if "name" not in role_col:
        out.warnings.append("部位の名前の列がありません / No column for the part name")
        return out
    if not any(r in role_col or r in split for r in ("normal",)):
        out.warnings.append("基本色の列がありません / No column for the normal colour")
        return out
    parts: list[PalettePart] = []
    used: set[str] = set()
    trace: dict[str, RGB] = {}
    line = line_color
    chara = character or ""
    if not chara and "character" not in role_col:  # a title row above the headings: "キャラ  ユイ"
        for row in table.rows[: mapping.header_row]:
            if len(row) > 1 and (classify(row[0]) or ("", None))[0] == "character" and row[1].strip():
                chara = row[1].strip()
                break
    for i, row in enumerate(table.rows[mapping.header_row + 1:], start=mapping.header_row + 2):
        if not any(c.strip() for c in row):
            continue
        name_ja = _cell(row, role_col["name"])
        if "character" in role_col and not chara:
            chara = _cell(row, role_col["character"])
        if not name_ja:
            out.skipped += 1
            out.warnings.append(f"{i}行目: 部位の名前が空なので飛ばしました / row {i}: no part name, left out")
            continue

        def colour(role: str) -> RGB | None:
            if role in role_col:
                text = _cell(row, role_col[role])
                if not text:
                    return None
                c = parse_colour(text)
                if c is None:
                    out.warnings.append(f"{i}行目「{name_ja}」{role}: 「{text}」は色として読めません / row {i} “{name_ja}” {role}: “{text}” is not a colour")
                return c
            if role in split and len(split[role]) == 3:
                vals = [_cell(row, split[role][k]) for k in range(3)]
                if not any(vals):
                    return None
                if all(v.isdigit() and 0 <= int(v) <= 255 for v in vals):
                    return int(vals[0]), int(vals[1]), int(vals[2])
                out.warnings.append(f"{i}行目「{name_ja}」{role}: 「{'/'.join(vals)}」は色として読めません / row {i} “{name_ja}” {role}: “{'/'.join(vals)}” is not a colour")
            return None

        normal = colour("normal")
        low = _norm(name_ja)
        is_trace = bool(re.search(r"(色トレス|色描|trace|描线)", low))
        if normal is not None and not is_trace and re.search(r"(線|line|线)", low):
            if line is None:  # the sheet's own line-colour row
                line = normal
            continue
        if is_trace:  # a coloured-line (色トレス) row: red, blue or green
            for key, words in (("red", ("赤", "red", "红")), ("blue", ("青", "blue", "蓝")), ("green", ("緑", "green", "绿"))):
                if normal is not None and any(w in low for w in words):
                    trace[key] = normal
                    break
            continue
        if normal is None:
            out.skipped += 1
            out.warnings.append(f"{i}行目「{name_ja}」: 基本色が読めないので飛ばしました / row {i} “{name_ja}”: no usable normal colour, left out")
            continue
        layer = _cell(row, role_col["layer"]) if "layer" in role_col else ""
        base = _slug(name_ja, used, len(parts) + 1)  # the id comes from the name cell (an English id, or a number for a Japanese-only name)
        if layer and re.fullmatch(r"[A-Za-z]", layer.strip()):
            base = f"{layer.strip().lower()}_{base}" if not base.startswith(f"{layer.strip().lower()}_") else base
            used.add(base)
        display = (_cell(row, role_col["name_ja"]) if "name_ja" in role_col else "") or name_ja  # a separate Japanese-name column wins for what is shown
        shown = f"{chara}・{display}" if chara and not display.startswith(chara) else display
        parts.append(PalettePart(name=base, name_ja=shown, normal=normal, shadow=colour("shadow"), highlight=colour("highlight"), shadow2=colour("shadow2")))
        out.used += 1
    if not parts:
        out.warnings.append("使える部位が1つもありません / No usable part in the sheet")
        return out
    if line is None:
        line = DEFAULT_LINE_COLOR
        out.warnings.append("線の色の行がないので、既定の線色を使いました / No line-colour row: the default line colour was used")
    traces = dict(DEFAULT_TRACE_COLORS)
    traces.update(trace)
    out.palette = Palette(character=chara or character or Path(source_name).stem or "unnamed", parts=parts, line_color=line, trace_colors=traces, tolerance_delta_e=tolerance_delta_e)
    return out
