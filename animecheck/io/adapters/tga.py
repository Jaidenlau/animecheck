"""TGA adapter: folders of numbered TGA files -> our v0 cut folder.

Many studios export cels as numbered TGA files (``A0001.tga``, ``A_0001.tga``, ``A-001.tga``, ``0001.tga`` in a folder named ``A``).
This adapter reads them with Pillow only (no new dependency) and writes the v0 cut folder of SPEC 4. The TGAs are only ever read.

Layout it understands (anywhere under the source folder, to a depth of four folders)
-----------------------------------------------------------------------------------
* **Layer.** The cel letter is the single letter in the file name (``A0001``, ``A_0001``, ``a-001``), or, when the name is only a
  number, the single-letter folder the file sits in (``A/0001.tga``). A letter in both must agree.
* **Number.** One to four digits, kept as the drawing number (zero-padded to four): ``A-001`` is drawing ``A_0001``. Numbers are never
  renumbered, so a gap in the numbering stays a gap (it is noted here, and check 7.6 reports it).
* **Kind.** A TGA is one plane. If a folder on its path is named for a kind (``line``, ``paint``, ``shadow``, ``highlight`` or the Japanese
  線, 塗り, 影, ハイライト) the file is that kind; otherwise it is ``default_kind`` (paint). A studio that exports line art and paint as
  separate sequences keeps them in ``line/`` and ``paint/`` folders.
* **Timing.** A TGA sequence has no timesheet. Pass one (``timesheet.csv``) or the adapter writes a plain one: one frame per drawing
  number that exists, a layer holding its latest drawing until the next one, and says so in the notes.
* **Colour model.** ``palette.json`` is passed in or found in the source folder; without one the import is refused.

What it reads (anything else is refused with a message that names the file, in Japanese and English)
-----------------------------------------------------------------------------------------------------
8 bits per channel truecolour: 24-bit RGB and 32-bit RGBA, uncompressed (type 2) or RLE (type 10), with any origin flag (top or bottom,
left or right: the image always comes out the right way up). Refused: colour-mapped, greyscale and 15/16-bit files, an empty image,
a file shorter than its header says, damaged RLE data, a size that differs from the rest of the sequence, and a file that is not a
TGA at all. ``str(error)`` is the Japanese line, then the English line, each starting with the file name.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import struct
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from animecheck.schemas import CutMeta, Palette

KINDS: tuple[str, ...] = ("line", "paint", "shadow", "highlight")
KIND_FOLDERS: dict[str, str] = {
    **{k: k for k in KINDS},
    "lines": "line", "lineart": "line", "線": "line", "せん": "line",
    "color": "paint", "colour": "paint", "flat": "paint", "塗り": "paint", "ぬり": "paint",
    "かげ": "shadow", "影": "shadow",
    "hilite": "highlight", "ハイライト": "highlight",
}
NAME = re.compile(r"^(?P<cel>[A-Za-z])?[_\- ]?(?P<number>\d{1,4})$")
MAX_DEPTH = 4  # folders below the source folder that are searched
MAX_SIDE = 16384
_HEADER = struct.Struct("<BBBHHBHHHHBB")  # id length, colour-map type, image type, map start/length/bits, x/y origin, width, height, depth, descriptor


class TgaError(ValueError):
    """A TGA (or the folder of them) cannot be used. ``ja`` and ``en`` each name the file; ``str(error)`` is both, Japanese first."""

    def __init__(self, ja: str, en: str) -> None:
        super().__init__(f"{ja}\n{en}")
        self.ja, self.en = ja, en


def _bad(name: str, ja: str, en: str) -> TgaError:
    return TgaError(f"{name}: {ja}", f"{name}: {en}")


class TgaHeader(BaseModel):
    width: int
    height: int
    depth: int  # bits per pixel: 24 or 32
    rle: bool
    origin: str  # "top-left", "bottom-left", "top-right" or "bottom-right"


class TgaConversion(BaseModel):
    out: Path
    cut_id: str
    size: tuple[int, int]
    drawings: int  # PNG files written per kind, summed over kinds
    layers: list[str]
    frames: int
    notes: list[str] = Field(default_factory=list)  # "日本語 / English"


# ---------------------------------------------------------------- one file

def read_header(data: bytes, name: str) -> TgaHeader:
    """Check the 18-byte header and the size of the file against what it promises. Raises TgaError naming ``name``."""
    if len(data) < _HEADER.size:
        raise _bad(name, f"TGAファイルとして短すぎます（{len(data)}バイト）", f"too short to be a TGA file ({len(data)} bytes)")
    id_len, map_type, image_type, map_start, map_len, map_bits, _x0, _y0, w, h, depth, desc = _HEADER.unpack_from(data)
    if map_type not in (0, 1) or image_type not in (0, 1, 2, 3, 9, 10, 11):
        raise _bad(name, "TGAファイルではないか、ファイルが壊れています", "not a TGA file, or the file is damaged")
    if image_type == 0:
        raise _bad(name, "画像データのないTGAです", "this TGA holds no image data")
    if image_type in (1, 9) or map_type == 1 and image_type not in (2, 10):
        raise _bad(name, "インデックスカラー（カラーマップ）のTGAには対応していません。24/32ビットで書き出してください",
                   "colour-mapped (indexed) TGA is not supported; export 24-bit RGB or 32-bit RGBA")
    if image_type in (3, 11):
        raise _bad(name, "グレースケールのTGAには対応していません。24/32ビットで書き出してください",
                   "greyscale TGA is not supported; export 24-bit RGB or 32-bit RGBA")
    if depth not in (24, 32):
        raise _bad(name, f"{depth}ビットのTGAには対応していません（24ビットRGBか32ビットRGBAのみ）",
                   f"{depth}-bit TGA is not supported (only 24-bit RGB or 32-bit RGBA)")
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
        raise _bad(name, f"画像サイズが不正です（{w}x{h}）", f"invalid image size ({w}x{h})")
    rle = image_type == 10
    if not rle:  # uncompressed: the pixel data must all be there (a footer or extension area after it is fine)
        map_bytes = map_len * ((map_bits + 7) // 8) if map_type == 1 else 0
        need = _HEADER.size + id_len + map_bytes + w * h * depth // 8
        if len(data) < need:
            raise _bad(name, f"ファイルが途中で切れています（{need - len(data)}バイト不足）", f"the file is truncated ({need - len(data)} bytes missing)")
    top = bool(desc & 0x20)
    right = bool(desc & 0x10)
    return TgaHeader(width=w, height=h, depth=depth, rle=rle, origin=f"{'top' if top else 'bottom'}-{'right' if right else 'left'}")


def read_tga(path: Path) -> np.ndarray:
    """One TGA as (H, W, 4) uint8 RGBA, upright whatever its origin flag says. Raises TgaError naming the file."""
    name = path.name
    try:
        data = path.read_bytes()
    except OSError as e:
        raise _bad(name, f"読み込めません（{e.strerror or e}）", f"cannot be read ({e.strerror or e})") from e
    head = read_header(data, name)
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()  # decodes, applies the origin flag (rows and columns), and raises on damaged RLE data
            pixels = np.asarray(im.convert("RGBA")).copy()
    except Exception as e:  # noqa: BLE001 - whatever Pillow says about a damaged file becomes a message about this file
        pixels = _decode_rle_across_rows(data, head) if head.rle else None
        if pixels is None:
            why = " ".join(str(e).split()) or type(e).__name__
            raise _bad(name, f"画像データが壊れています（{why}）", f"the image data is damaged ({why})") from e
    if pixels.shape[:2] != (head.height, head.width):
        raise _bad(name, "画像データがヘッダーの大きさと合いません", "the image data does not match the size in the header")
    return pixels


def _decode_rle_across_rows(data: bytes, head: TgaHeader) -> np.ndarray | None:
    """Pillow refuses RLE whose packets run on past the end of a row, which some encoders write. Read those here: the same
    packets, filled in one stream. Returns None unless the stream is exactly the image (no overrun, no missing pixels)."""
    n, bpp = head.width * head.height, head.depth // 8
    pos = _HEADER.size + data[0]
    flat = np.empty((n, bpp), np.uint8)
    done, end = 0, len(data)
    while done < n:
        if pos >= end:
            return None
        packet = data[pos]
        count = (packet & 0x7F) + 1
        pos += 1
        if done + count > n:
            return None
        if packet & 0x80:
            if pos + bpp > end:
                return None
            flat[done : done + count] = np.frombuffer(data, np.uint8, bpp, pos)
            pos += bpp
        else:
            if pos + count * bpp > end:
                return None
            flat[done : done + count] = np.frombuffer(data, np.uint8, count * bpp, pos).reshape(count, bpp)
            pos += count * bpp
        done += count
    img = flat.reshape(head.height, head.width, bpp)
    if head.origin.startswith("bottom"):
        img = img[::-1]
    if head.origin.endswith("right"):
        img = img[:, ::-1]
    out = np.empty((head.height, head.width, 4), np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = img[..., 2], img[..., 1], img[..., 0]  # stored B, G, R
    out[..., 3] = img[..., 3] if bpp == 4 else 255
    return out


# ---------------------------------------------------------------- finding and naming the files

class _Found(BaseModel):
    path: Path
    kind: str
    layer: str
    number: int


def _kind_of(parts: tuple[str, ...], default_kind: str) -> str:
    for folder in reversed(parts):  # the folder nearest the file wins
        hit = KIND_FOLDERS.get(folder.casefold()) or KIND_FOLDERS.get(folder)
        if hit:
            return hit
    return default_kind


def find_tgas(src: Path, default_kind: str = "paint") -> tuple[list[_Found], int]:
    """Every TGA under ``src`` with its kind, layer and number, and how many other files were passed over."""
    found: list[_Found] = []
    other = 0
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if not path.is_file() or any(p.startswith(".") for p in rel.parts):
            continue
        if path.suffix.lower() != ".tga":
            other += 1
            continue
        if len(rel.parts) - 1 > MAX_DEPTH:
            raise _bad(str(rel), f"フォルダが深すぎます（{MAX_DEPTH}階層まで）", f"nested too deep (at most {MAX_DEPTH} folders)")
        m = NAME.match(path.stem)
        if not m:
            raise _bad(path.name, "ファイル名から層と番号が読めません（例: A0001.tga, A_0001.tga, A-001.tga, または A/0001.tga）",
                       "cannot read the layer and number from the file name (for example A0001.tga, A_0001.tga, A-001.tga, or A/0001.tga)")
        folder_letter = next((p.upper() for p in reversed(rel.parts[:-1]) if re.fullmatch(r"[A-Za-z]", p)), None)
        letter = (m.group("cel") or "").upper() or None
        if letter and folder_letter and letter != folder_letter:
            raise _bad(path.name, f"ファイル名の層（{letter}）とフォルダの層（{folder_letter}）が違います",
                       f"the layer in the file name ({letter}) and in the folder ({folder_letter}) differ")
        layer = letter or folder_letter
        if not layer:
            raise _bad(path.name, "どの層のファイルか分かりません（ファイル名に英字を付けるか、A/ のような1文字のフォルダに入れてください）",
                       "cannot tell which layer this is (put a letter in the file name, or put it in a one-letter folder such as A/)")
        found.append(_Found(path=path, kind=_kind_of(rel.parts[:-1], default_kind), layer=layer, number=int(m.group("number"))))
    return found, other


# ---------------------------------------------------------------- the sheet

def sheet_rows(numbers: dict[str, list[int]]) -> list[dict[str, str]]:
    """One frame per drawing number that exists; a layer holds its latest drawing until it has a newer one (blank before its first)."""
    frames = sorted({n for ns in numbers.values() for n in ns})
    rows = []
    for n in frames:
        row = {}
        for layer, ns in sorted(numbers.items()):
            last = max((m for m in ns if m <= n), default=None)
            row[layer] = "" if last is None else f"{last:04d}"
        rows.append(row)
    return rows


def _gaps(numbers: list[int]) -> list[tuple[int, int]]:
    ordered = sorted(set(numbers))
    return [(a, b) for a, b in zip(ordered, ordered[1:]) if b > a + 1]


# ---------------------------------------------------------------- the conversion

def convert_tga_folder(
    src: str | Path, out: str | Path, *, palette: str | Path | Palette | None = None, default_kind: str = "paint",
    fps: int = 24, cut_id: str | None = None, timesheet: str | Path | None = None,
) -> TgaConversion:
    """Convert a folder of numbered TGAs into a new v0 cut folder at ``out``. ``src`` is never modified.

    Every file's header is checked before anything is written, then each file is decoded and written into a work folder that becomes
    ``out`` only when all of them are good, so a bad file leaves no half-made cut behind.
    """
    src, out = Path(src), Path(out)
    if default_kind not in KINDS:
        raise TgaError(f"種類は {', '.join(KINDS)} のいずれかです", f"the kind must be one of {', '.join(KINDS)}")
    if not src.is_dir():
        raise _bad(str(src), "フォルダではありません", "is not a folder")
    if out.resolve() == src.resolve() or src.resolve() in out.resolve().parents:
        raise _bad(str(out), "出力先は元のフォルダの外にしてください", "the output folder must be outside the source folder")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise _bad(str(out), "すでに存在し、空ではありません。上書きしません", "already exists and is not empty; refusing to overwrite")
    colour_model = _load_palette(src, palette)

    found, other = find_tgas(src, default_kind)
    if not found:
        raise _bad(str(src), "TGAファイルが見つかりません", "no .tga files found")
    seen: dict[tuple[str, str, int], Path] = {}
    for f in found:
        key = (f.kind, f.layer, f.number)
        if key in seen:
            raise _bad(f.path.name, f"{seen[key].name} と同じ層・番号（{f.layer}_{f.number:04d}）です", f"is the same drawing ({f.layer}_{f.number:04d}) as {seen[key].name}")
        seen[key] = f.path

    sizes: dict[tuple[int, int], Path] = {}
    for f in found:
        try:
            head = read_header(f.path.read_bytes(), f.path.name)
        except OSError as e:
            raise _bad(f.path.name, f"読み込めません（{e.strerror or e}）", f"cannot be read ({e.strerror or e})") from e
        sizes.setdefault((head.width, head.height), f.path)
    if len(sizes) > 1:
        (w1, h1), first = next(iter(sizes.items()))
        (w2, h2), second = list(sizes.items())[1]
        raise _bad(second.name, f"画像サイズ（{w2}x{h2}）が他のファイル（{first.name}: {w1}x{h1}）と違います",
                   f"image size ({w2}x{h2}) differs from the rest of the sequence ({first.name}: {w1}x{h1})")
    (width, height), _ = next(iter(sizes.items()))

    notes: list[str] = []
    if other:
        notes.append(f"TGA以外のファイル{other}件は無視しました / {other} file(s) that are not TGAs were ignored")
    numbers: dict[str, set[int]] = defaultdict(set)
    by_plane: dict[tuple[str, str], list[int]] = defaultdict(list)
    for f in found:
        numbers[f.layer].add(f.number)
        by_plane[(f.layer, f.kind)].append(f.number)
    for (layer, kind), ns in sorted(by_plane.items()):
        for a, b in _gaps(ns):
            notes.append(f"{layer}（{kind}）: 番号が{a:04d}から{b:04d}に飛んでいます。そのまま取り込みました（番号の検査が報告します） / "
                         f"{layer} ({kind}): numbering jumps from {a:04d} to {b:04d}; kept as it is (the numbering check will report it)")
    for layer in sorted(numbers):
        have = {k for (la, k) in by_plane if la == layer}
        for kind in ("line", "paint"):
            if kind not in have:
                notes.append(f"{layer}: {kind} の連番がありません / {layer}: no {kind} sequence")
    has_shadow = any(k == "shadow" for _, k in by_plane)
    if not has_shadow:
        notes.append("影の連番がないため shadow_on_paint_layer を設定し、レイヤー違いの検査は行いません / no shadow sequence: shadow_on_paint_layer is set, "
                     "so the wrong-layer check is skipped")

    layers = sorted(numbers)
    if timesheet is not None:
        sheet_text = Path(timesheet).read_text(encoding="utf-8")
        notes.append("指定のタイムシートを使いました / used the timesheet you gave")
        frames = max(sheet_text.count("\n") - 1, 0)
    else:
        rows = sheet_rows({la: sorted(ns) for la, ns in numbers.items()})
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=["frame", *layers], lineterminator="\n")
        writer.writeheader()
        for i, row in enumerate(rows, start=1):
            writer.writerow({"frame": i, **row})
        sheet_text, frames = buf.getvalue(), len(rows)
        notes.append("TGA連番にタイミングはないため、描画番号ごとに1コマのタイムシートを作りました（--timesheet で指定できます） / a TGA sequence has "
                     "no timing: wrote a sheet with one frame per drawing number (pass --timesheet to use the real one)")

    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out.name}.importing-", dir=out.parent))
    try:
        for f in found:
            pixels = read_tga(f.path)  # one file in memory at a time
            target = work / f.kind / f"{f.layer}_{f.number:04d}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(pixels, "RGBA").save(target)
        name = cut_id or src.resolve().name
        meta = CutMeta(cut_id=name, width=width, height=height, fps=fps, layers=layers, shadow_on_paint_layer=not has_shadow)
        (work / "cut.json").write_text(meta.model_dump_json(), encoding="utf-8")
        (work / "palette.json").write_text(colour_model.model_dump_json(indent=2), encoding="utf-8")
        (work / "timesheet.csv").write_text(sheet_text, encoding="utf-8")
        if out.exists():
            out.rmdir()
        work.rename(out)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return TgaConversion(out=out, cut_id=name, size=(width, height), drawings=len(found), layers=layers, frames=frames, notes=notes)


def _load_palette(src: Path, palette: str | Path | Palette | None) -> Palette:
    if isinstance(palette, Palette):
        return palette
    path = Path(palette) if palette is not None else src / "palette.json"
    if not path.is_file():
        raise _bad(str(path), "色指定（palette.json）が見つかりません。--palette で指定するか、元のフォルダに置いてください",
                   "no colour model (palette.json) found; pass --palette or put it in the source folder")
    try:
        return Palette(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:
        raise _bad(path.name, f"色指定を読めません（{' '.join(str(e).split())[:200]}）", f"cannot read the colour model ({' '.join(str(e).split())[:200]})") from e
