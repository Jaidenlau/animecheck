"""PNG and TIFF sequence adapter: folders of numbered PNG / TIFF files -> our v0 cut folder.

The same job as the TGA adapter (``tga.py``), for the two formats every paint program can export: numbered ``.png`` and ``.tif`` /
``.tiff`` files, 8 or 16 bits per channel, with or without an alpha channel. Pillow only (no new dependency); the source is only read.

Layout, naming, kinds, timing and colour model work exactly as in ``tga.py`` (see its docstring): the cel letter and drawing number come
from the file name (``A0001``, ``A_0001``, ``A-001``) or a one-letter folder (``A/0001.png``); a folder named ``line``, ``paint``,
``shadow``, ``highlight`` (or 線, 塗り, 影, ハイライト) says which plane the file is, otherwise ``default_kind``; a sequence has no timing, so
the adapter writes one frame per drawing number unless a timesheet is passed; ``palette.json`` is passed in or found in the source folder.

What it reads
-------------
* RGB and RGBA, 8 or 16 bits per channel. A 16-bit channel is scaled to 8 bits (``round(v / 257)``): the checks work on 8-bit paint, and
  the notes say how many files were scaled.
* A file with no alpha channel is opaque. A line, shadow or highlight plane saved that way has no transparent background, so the checks
  would see the paper as a drawing: the notes list those planes (the adapter never guesses which pixels are paper).

What it refuses (a message that names the file, Japanese first, then English; nothing is written)
--------------------------------------------------------------------------------------------------
Greyscale, indexed (palette), CMYK and other modes (the colours cannot be known without a guess), multi-page TIFFs, an empty or damaged
file, a size that differs from the rest of the sequence, two files for one drawing (``A_0001.png`` and ``A_0001.tif``), and a file whose
name carries no layer or number.
"""

from __future__ import annotations

import csv
import io
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from animecheck.io.adapters import tga
from animecheck.io.adapters.tga import KINDS, MAX_DEPTH, MAX_SIDE, NAME, TgaError
from animecheck.schemas import CutMeta

EXTENSIONS: tuple[str, ...] = (".png", ".tif", ".tiff")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_MODES = ("RGB", "RGBA")


class ImageSeqError(TgaError):
    """A PNG or TIFF (or the folder of them) cannot be used. ``str(error)`` is the Japanese line, then the English line."""


def _bad(name: str, ja: str, en: str) -> ImageSeqError:
    return ImageSeqError(f"{name}: {ja}", f"{name}: {en}")


class ImageSeqConversion(BaseModel):
    out: Path
    cut_id: str
    size: tuple[int, int]
    drawings: int
    layers: list[str]
    frames: int
    notes: list[str] = Field(default_factory=list)  # "日本語 / English"


class _Found(BaseModel):
    path: Path
    kind: str
    layer: str
    number: int


def find_images(src: Path, default_kind: str = "paint") -> tuple[list[_Found], int]:
    """Every PNG / TIFF under ``src`` with its kind, layer and number, and how many other files were passed over."""
    found: list[_Found] = []
    other = 0
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if not path.is_file() or any(p.startswith(".") for p in rel.parts):
            continue
        if path.suffix.lower() not in EXTENSIONS:
            other += 1
            continue
        if len(rel.parts) - 1 > MAX_DEPTH:
            raise _bad(str(rel), f"フォルダが深すぎます（{MAX_DEPTH}階層まで）", f"nested too deep (at most {MAX_DEPTH} folders)")
        m = NAME.match(path.stem)
        if not m:
            raise _bad(path.name, "ファイル名から層と番号が読めません（例: A0001.png, A_0001.tif, A-001.png, または A/0001.png）",
                       "cannot read the layer and number from the file name (for example A0001.png, A_0001.tif, A-001.png, or A/0001.png)")
        folder_letter = next((p.upper() for p in reversed(rel.parts[:-1]) if len(p) == 1 and p.isalpha()), None)
        letter = (m.group("cel") or "").upper() or None
        if letter and folder_letter and letter != folder_letter:
            raise _bad(path.name, f"ファイル名の層（{letter}）とフォルダの層（{folder_letter}）が違います",
                       f"the layer in the file name ({letter}) and in the folder ({folder_letter}) differ")
        layer = letter or folder_letter
        if not layer:
            raise _bad(path.name, "どの層のファイルか分かりません（ファイル名に英字を付けるか、A/ のような1文字のフォルダに入れてください）",
                       "cannot tell which layer this is (put a letter in the file name, or put it in a one-letter folder such as A/)")
        found.append(_Found(path=path, kind=tga._kind_of(rel.parts[:-1], default_kind), layer=layer, number=int(m.group("number"))))
    return found, other


def _bits_per_channel(data: bytes, im: Image.Image) -> int:
    """The file's own bit depth per channel (Pillow hands 16-bit RGB back as 8-bit, so it has to be read from the header)."""
    if data.startswith(_PNG_SIGNATURE) and len(data) > 24:
        return int(data[24])  # IHDR: width(4) height(4) bit depth(1)
    tag = getattr(im, "tag_v2", None)
    if tag is not None:
        bits = tag.get(258)  # BitsPerSample
        if isinstance(bits, tuple) and bits:
            return int(max(bits))
        if isinstance(bits, int):
            return bits
    return 8


class _Info(BaseModel):
    width: int
    height: int
    bits: int
    has_alpha: bool


def _open(path: Path, data: bytes) -> tuple[Image.Image, _Info]:
    """Open lazily and judge what the file is. Raises ImageSeqError naming the file."""
    name = path.name
    try:
        im = Image.open(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001 - whatever Pillow says about a file it cannot open becomes a message about this file
        why = " ".join(str(e).split()) or type(e).__name__
        raise _bad(name, f"画像として開けません（{why[:120]}）", f"cannot be opened as an image ({why[:120]})") from e
    fmt = (im.format or "").upper()
    if fmt not in ("PNG", "TIFF"):
        raise _bad(name, f"拡張子と中身が合いません（{fmt or '不明'}）", f"the content is not a PNG or TIFF ({fmt or 'unknown'})")
    if getattr(im, "n_frames", 1) > 1:
        raise _bad(name, "複数ページのTIFFには対応していません。1ページずつ書き出してください",
                   "multi-page TIFF is not supported; export one page per file")
    w, h = im.size
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
        raise _bad(name, f"画像サイズが不正です（{w}x{h}）", f"invalid image size ({w}x{h})")
    if im.mode not in _MODES:
        what = {"L": "グレースケール", "LA": "グレースケール", "1": "白黒2値", "P": "インデックスカラー", "PA": "インデックスカラー",
                "CMYK": "CMYK", "I;16": "16ビットグレースケール", "I": "グレースケール", "F": "グレースケール"}.get(im.mode, im.mode)
        what_en = {"L": "greyscale", "LA": "greyscale", "1": "1-bit", "P": "indexed-colour", "PA": "indexed-colour", "CMYK": "CMYK",
                   "I;16": "16-bit greyscale", "I": "greyscale", "F": "greyscale"}.get(im.mode, im.mode)
        raise _bad(name, f"{what}の画像には対応していません。RGBかRGBAで書き出してください",
                   f"{what_en} images are not supported; export RGB or RGBA")
    return im, _Info(width=w, height=h, bits=_bits_per_channel(data, im), has_alpha=im.mode == "RGBA")


def read_image(path: Path) -> tuple[np.ndarray, int, bool]:
    """One PNG / TIFF as (H, W, 4) uint8 RGBA, with the file's bits per channel and whether it had an alpha channel.
    Raises ImageSeqError naming the file."""
    try:
        data = path.read_bytes()
    except OSError as e:
        raise _bad(path.name, f"読み込めません（{e.strerror or e}）", f"cannot be read ({e.strerror or e})") from e
    im, info = _open(path, data)
    try:
        im.load()
        pixels = np.asarray(im.convert("RGBA")).copy()
    except Exception as e:  # noqa: BLE001
        why = " ".join(str(e).split()) or type(e).__name__
        raise _bad(path.name, f"画像データが壊れています（{why[:120]}）", f"the image data is damaged ({why[:120]})") from e
    finally:
        im.close()
    if pixels.shape[:2] != (info.height, info.width):
        raise _bad(path.name, "画像データがヘッダーの大きさと合いません", "the image data does not match the size in the header")
    return pixels, info.bits, info.has_alpha


def convert_image_folder(
    src: str | Path, out: str | Path, *, palette: str | Path | None = None, default_kind: str = "paint",
    fps: int = 24, cut_id: str | None = None, timesheet: str | Path | None = None,
) -> ImageSeqConversion:
    """Convert a folder of numbered PNG / TIFF files into a new v0 cut folder at ``out``. ``src`` is never modified.

    Every file is opened and judged before anything is written; the cut is built in a work folder that becomes ``out`` only when all of
    the files are good, so a bad file leaves no half-made cut behind.
    """
    src, out = Path(src), Path(out)
    if default_kind not in KINDS:
        raise ImageSeqError(f"種類は {', '.join(KINDS)} のいずれかです", f"the kind must be one of {', '.join(KINDS)}")
    if not src.is_dir():
        raise _bad(str(src), "フォルダではありません", "is not a folder")
    if out.resolve() == src.resolve() or src.resolve() in out.resolve().parents:
        raise _bad(str(out), "出力先は元のフォルダの外にしてください", "the output folder must be outside the source folder")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise _bad(str(out), "すでに存在し、空ではありません。上書きしません", "already exists and is not empty; refusing to overwrite")
    try:
        colour_model = tga._load_palette(src, palette)
    except TgaError as e:
        raise ImageSeqError(e.ja, e.en) from e

    found, other = find_images(src, default_kind)
    if not found:
        raise _bad(str(src), "PNG / TIFF ファイルが見つかりません", "no .png or .tif files found")
    seen: dict[tuple[str, str, int], Path] = {}
    for f in found:
        key = (f.kind, f.layer, f.number)
        if key in seen:
            raise _bad(f.path.name, f"{seen[key].name} と同じ層・番号（{f.layer}_{f.number:04d}）です",
                       f"is the same drawing ({f.layer}_{f.number:04d}) as {seen[key].name}")
        seen[key] = f.path

    sizes: dict[tuple[int, int], Path] = {}
    scaled = 0
    no_alpha: dict[str, int] = defaultdict(int)
    for f in found:  # every file opened and judged before anything is written
        try:
            data = f.path.read_bytes()
        except OSError as e:
            raise _bad(f.path.name, f"読み込めません（{e.strerror or e}）", f"cannot be read ({e.strerror or e})") from e
        im, info = _open(f.path, data)
        im.close()
        sizes.setdefault((info.width, info.height), f.path)
        scaled += info.bits > 8
        if not info.has_alpha:
            no_alpha[f.kind] += 1
    if len(sizes) > 1:
        (w1, h1), first = next(iter(sizes.items()))
        (w2, h2), second = list(sizes.items())[1]
        raise _bad(second.name, f"画像サイズ（{w2}x{h2}）が他のファイル（{first.name}: {w1}x{h1}）と違います",
                   f"image size ({w2}x{h2}) differs from the rest of the sequence ({first.name}: {w1}x{h1})")
    (width, height), _ = next(iter(sizes.items()))

    notes: list[str] = []
    if other:
        notes.append(f"PNG / TIFF以外のファイル{other}件は無視しました / {other} file(s) that are not PNG or TIFF were ignored")
    if scaled:
        notes.append(f"16ビットのファイル{scaled}件を8ビットにしました（v / 257 で丸め） / {scaled} 16-bit file(s) scaled to 8 bits (round(v / 257))")
    for kind in sorted(no_alpha):
        if kind in ("line", "shadow", "shadow2", "highlight"):
            notes.append(f"{kind} の{no_alpha[kind]}件にアルファがありません。背景が透明でないため、紙が絵として検査されます / "
                         f"{no_alpha[kind]} {kind} file(s) have no alpha channel: the paper is not transparent and would be checked as a drawing")
    numbers: dict[str, set[int]] = defaultdict(set)
    by_plane: dict[tuple[str, str], list[int]] = defaultdict(list)
    for f in found:
        numbers[f.layer].add(f.number)
        by_plane[(f.layer, f.kind)].append(f.number)
    for (layer, kind), ns in sorted(by_plane.items()):
        for a, b in tga._gaps(ns):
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
        rows = tga.sheet_rows({la: sorted(ns) for la, ns in numbers.items()})
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=["frame", *layers], lineterminator="\n")
        writer.writeheader()
        for i, row in enumerate(rows, start=1):
            writer.writerow({"frame": i, **row})
        sheet_text, frames = buf.getvalue(), len(rows)
        notes.append("連番にタイミングはないため、描画番号ごとに1コマのタイムシートを作りました（--timesheet で指定できます） / an image sequence has "
                     "no timing: wrote a sheet with one frame per drawing number (pass --timesheet to use the real one)")

    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out.name}.importing-", dir=out.parent))
    try:
        for f in found:
            pixels, _bits, _alpha = read_image(f.path)  # one file in memory at a time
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
    return ImageSeqConversion(out=out, cut_id=name, size=(width, height), drawings=len(found), layers=layers, frames=frames, notes=notes)
