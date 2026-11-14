"""TLV adapter: an OpenToonz Toonz raster level (``.tlv`` + its ``.tpl`` palette) -> our v0 cut folder.

A TLV is how OpenToonz keeps finished (inked and painted) cels. Every pixel is not a colour but a *palette reference*: 12 bits of ink
style id, 12 bits of paint style id and 8 bits of tone (255 = all paint, 0 = all ink, in between = the soft edge of a line). The colours
live in the palette file (``.tpl``, a text file of style names and RGBA). That makes a TLV the first real, hand-made colour model we can
read: the style names are the studio's own (``body``, ``clothes_dark``, ``scarf``), not names we made up.

Format, as read from the OpenToonz source (BSD licence; ``toonz/sources/image/tzl/tiio_tzl.cpp`` and ``common/trasterimage/tcodec.cpp``;
nothing is copied, this is a re-implementation of what the file layout is)::

    file    "TLV14B1a" or "TLV15B1a" (8 bytes), creator (40 bytes, 14 and 15 only), then little-endian int32
            header size, width, height, frame count, offset-table position, icon-table position, then the codec name "LZO ".
    table   at the offset-table position, one entry per frame: frame number (int32), a suffix (14: one byte; 15: an int32 length
            and that many bytes), data offset (int32), data length (int32). Version 13 is the same with a one-byte suffix.
    frame   at its offset (rows run bottom to top, y up): save-box x, y, width, height (4 x int32), data size (int32), x and y dpi (2 x double), then the data:
            a 12-byte raster header (width, height, raster type 2 = colour-mapped 32 bit) and an LZO1X stream that unpacks to
            width x height x 4 bytes. The save box is the part of the level that is not empty; the rest is the default pixel.
    pixel   little-endian uint32: ink << 20 | paint << 8 | tone. The default pixel (255) is no ink, no paint, tone 255.
    palette ``<style>name tag r g b a</style>`` per style, in order: the position is the style id. Tag 3 is a plain colour.

LZO1X is a small public format, so it is decoded here in Python (no ``python-lzo``): see ``lzo1x_decompress``.

Mapping to a cut. The ink plane becomes the **line** layer (the ink style's colour, alpha from the tone: a full-tone-0 pixel is solid
ink, a half-tone edge is half-transparent ink) and the paint plane becomes the **paint** layer (the paint style's colour; paint style 0
is transparent). Drawing over the paint with the line gives exactly the picture OpenToonz shows. There is no shadow layer in Toonz
(a shadow is just another paint style), so ``shadow_on_paint_layer`` is set. The palette's used paint styles become the cut's colour
model under their own names; the most used ink style is the line colour.

The file is only ever read. ``str(error)`` is the Japanese line, then the English line, each starting with the file name.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import struct
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

from animecheck.schemas import CutMeta, Palette, PalettePart

MAX_SIDE = 16384
MAX_FRAMES = 9999  # drawing numbers are four digits
CREATOR_BYTES = 40
RAS_CM32 = 2
SOLID_TAG = 3  # a plain colour style in a .tpl
_FRAME_HEAD = struct.Struct("<5i2d")  # save box x, y, w, h, data size, x dpi, y dpi


class TlvError(ValueError):
    """A TLV or TPL cannot be used. ``ja`` and ``en`` each name the file; ``str(error)`` is both, Japanese first."""

    def __init__(self, ja: str, en: str) -> None:
        super().__init__(f"{ja}\n{en}")
        self.ja, self.en = ja, en


def _bad(name: str, ja: str, en: str) -> TlvError:
    return TlvError(f"{name}: {ja}", f"{name}: {en}")


# ---------------------------------------------------------------- LZO1X

def lzo1x_decompress(src: bytes, out_size: int) -> bytes:
    """Decode an LZO1X stream that must unpack to exactly ``out_size`` bytes. Raises ``ValueError`` on any damage.

    The stream is a series of instructions; the first byte of each says what it is. ``state`` is how many literal bytes the previous
    instruction copied (0, 1 to 3, or 4 for "four or more"), because the same opcode means different things after different states.
    """
    out = bytearray()
    ip = 0
    state = 0
    try:
        t = src[0]
        if t > 17:  # a leading literal run
            ip = 1
            k = t - 17
            out += src[ip : ip + k]
            ip += k
            state = k if k < 4 else 4
        while True:
            t = src[ip]
            ip += 1
            if t < 16:
                if state == 0:  # a long literal run
                    if t == 0:
                        while src[ip] == 0:
                            t += 255
                            ip += 1
                        t += 15 + src[ip]
                        ip += 1
                    t += 3
                    if ip + t > len(src):
                        raise ValueError("literal run past the end of the data")
                    out += src[ip : ip + t]
                    ip += t
                    state = 4
                    if len(out) > out_size:
                        raise ValueError("more data than the picture holds")
                    continue
                h = src[ip]
                ip += 1
                if state == 4:  # 3 bytes from 2 to 3 kB back
                    dist, length = (h << 2) + ((t >> 2) & 3) + 2049, 3
                else:  # 2 bytes from within 1 kB
                    dist, length = (h << 2) + ((t >> 2) & 3) + 1, 2
                s = t & 3
            elif t >= 64:  # short matches from within 2 kB
                h = src[ip]
                ip += 1
                dist = (h << 3) + ((t >> 2) & 7) + 1
                length = 5 + ((t >> 5) & 3) if t >= 128 else 3 + ((t >> 5) & 1)
                s = t & 3
            else:
                if t >= 32:  # within 16 kB
                    ln = t & 31
                    if ln == 0:
                        while src[ip] == 0:
                            ln += 255
                            ip += 1
                        ln += 31 + src[ip]
                        ip += 1
                    length, base = 2 + ln, 1
                else:  # 16 to 48 kB; distance 16384 is the end of the stream
                    ln = t & 7
                    if ln == 0:
                        while src[ip] == 0:
                            ln += 255
                            ip += 1
                        ln += 7 + src[ip]
                        ip += 1
                    length, base = 2 + ln, 16384 + ((t & 8) << 11)
                v = src[ip] | (src[ip + 1] << 8)
                ip += 2
                dist = base + (v >> 2)
                s = v & 3
                if t < 32 and dist == 16384:
                    break
            start = len(out) - dist
            if start < 0:
                raise ValueError("a match reaches before the start of the data")
            if dist >= length:
                out += out[start : start + length]
            else:  # an overlapping match repeats the last ``dist`` bytes
                out += (bytes(out[start:]) * (-(-length // dist)))[:length]
            if s:
                if ip + s > len(src):
                    raise ValueError("literals past the end of the data")
                out += src[ip : ip + s]
                ip += s
            state = s
            if len(out) > out_size:
                raise ValueError("more data than the picture holds")
    except IndexError as e:
        raise ValueError("the compressed data ends too early") from e
    if len(out) != out_size:
        raise ValueError(f"unpacked to {len(out)} bytes, expected {out_size}")
    return bytes(out)


# ---------------------------------------------------------------- the TLV file

class TlvFrame(BaseModel):
    number: int
    suffix: str
    offset: int
    length: int


class TlvLevel(BaseModel):
    path: Path
    version: int
    creator: str
    width: int
    height: int
    frames: list[TlvFrame]


def read_level(path: str | Path) -> TlvLevel:
    """Read a TLV's header and frame table (no pixels yet)."""
    path = Path(path)
    name = path.name
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(8 + CREATOR_BYTES + 32)
            if len(head) < 8 or head[:3] != b"TLV" or not head[3:5].isdigit():
                raise _bad(name, "TLVファイルではありません", "is not a TLV file")
            version = int(head[3:5])
            if version not in (13, 14, 15):
                raise _bad(name, f"TLVのバージョン{version}には対応していません（13〜15に対応）", f"TLV version {version} is not supported (13 to 15 are)")
            pos = 8
            creator = ""
            if version >= 14:
                creator = head[8 : 8 + CREATOR_BYTES].split(b"\0")[0].decode("latin-1")
                pos += CREATOR_BYTES
            if len(head) < pos + 28:
                raise _bad(name, "ファイルが短すぎます（ヘッダーが途中で終わっています）", "the file is too short (the header is cut off)")
            _hdr, width, height, count, table, _icons = struct.unpack_from("<6i", head, pos)
            if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
                raise _bad(name, f"画像サイズ（{width}x{height}）が正しくありません", f"the image size ({width}x{height}) is not valid")
            if not (0 < count <= MAX_FRAMES):
                raise _bad(name, f"コマ数（{count}）が正しくありません", f"the frame count ({count}) is not valid")
            if not (0 < table < size):
                raise _bad(name, "コマの表の位置が正しくありません（ファイルが壊れているか、途中までしかありません）", "the frame table position is not valid (the file is damaged or cut short)")
            f.seek(table)
            frames: list[TlvFrame] = []
            for _ in range(count):
                raw = f.read(4)
                if len(raw) < 4:
                    raise _bad(name, "コマの表が途中で終わっています", "the frame table ends too early")
                number = struct.unpack("<i", raw)[0]
                if version >= 15:
                    (n,) = struct.unpack("<i", f.read(4))
                    if not 0 <= n <= 64:
                        raise _bad(name, "コマの表が正しくありません", "the frame table is not valid")
                    suffix = f.read(n).decode("utf-8", "replace")
                else:
                    b = f.read(1)
                    suffix = b.decode("latin-1") if b and b != b"\0" else ""
                tail = f.read(8)
                if len(tail) < 8:
                    raise _bad(name, "コマの表が途中で終わっています", "the frame table ends too early")
                offset, length = struct.unpack("<2i", tail)
                if not (0 < offset < size) or length < 0 or offset + length > size:
                    raise _bad(name, f"コマ{number}の位置がファイルの外です（ファイルが途中までしかありません）", f"frame {number} lies outside the file (it is cut short)")
                frames.append(TlvFrame(number=number, suffix=suffix, offset=offset, length=length))
    except OSError as e:
        raise _bad(name, f"読み込めません（{e.strerror or e}）", f"cannot be read ({e.strerror or e})") from e
    except struct.error as e:
        raise _bad(name, "ヘッダーが壊れています", "the header is damaged") from e
    return TlvLevel(path=path, version=version, creator=creator, width=width, height=height, frames=sorted(frames, key=lambda fr: (fr.number, fr.suffix)))


def read_frame(level: TlvLevel, frame: TlvFrame) -> np.ndarray:
    """One frame as a (height, width) uint32 array of ink << 20 | paint << 8 | tone. Empty space is the default pixel (255)."""
    name = level.path.name
    label = f"{name} (frame {frame.number})"
    try:
        with level.path.open("rb") as f:
            f.seek(frame.offset)
            raw = f.read(_FRAME_HEAD.size)
            if len(raw) < _FRAME_HEAD.size:
                raise _bad(label, "コマのデータが途中で終わっています", "the frame data ends too early")
            bx, by, bw, bh, data_size, _dx, _dy = _FRAME_HEAD.unpack(raw)
            if not (0 <= bx and 0 <= by and 0 < bw and 0 < bh and bx + bw <= level.width and by + bh <= level.height):
                raise _bad(label, "コマの範囲（セーブボックス）が画像の外です", "the frame's save box lies outside the image")
            if not 12 < data_size <= bw * bh * 4 + 4096:
                raise _bad(label, "コマのデータの大きさが正しくありません", "the frame's data size is not valid")
            data = f.read(data_size)
    except OSError as e:
        raise _bad(label, f"読み込めません（{e.strerror or e}）", f"cannot be read ({e.strerror or e})") from e
    if len(data) < data_size:
        raise _bad(label, "コマのデータが途中で終わっています", "the frame data ends too early")
    lx, ly, kind = struct.unpack_from("<3i", data, 0)
    if kind != RAS_CM32 or (lx, ly) != (bw, bh):
        raise _bad(label, "コマの形式がTLVのカラーマップ（32ビット）ではありません", "the frame is not a 32-bit colour-mapped raster")
    try:
        pixels = lzo1x_decompress(data[12:], bw * bh * 4)
    except ValueError as e:
        raise _bad(label, f"圧縮データを展開できません（{e}）", f"the compressed data cannot be unpacked ({e})") from e
    box = np.frombuffer(pixels, dtype="<u4").reshape(bh, bw)
    full = np.full((level.height, level.width), 255, dtype=np.uint32)
    full[by : by + bh, bx : bx + bw] = box
    return np.ascontiguousarray(full[::-1])  # Toonz rasters run bottom to top: flip so row 0 is the top, as in every image we read


# ---------------------------------------------------------------- the TPL palette

class TplStyle(BaseModel):
    id: int
    name: str
    tag: int
    rgba: tuple[int, int, int, int] | None  # None for a style type this reader does not know


_STYLE = re.compile(r"<style(?:\s[^>]*)?>(.*?)</style>", re.S)


def read_palette(path: str | Path) -> list[TplStyle]:
    """The styles of a ``.tpl``, in id order. A style that is not a plain colour keeps its name and has no colour."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise _bad(path.name, f"読み込めません（{e.strerror or e}）", f"cannot be read ({e.strerror or e})") from e
    if "<palette" not in text or "<styles>" not in text:
        raise _bad(path.name, "TPL（OpenToonzのパレット）ではありません", "is not a TPL (OpenToonz palette) file")
    styles: list[TplStyle] = []
    for i, body in enumerate(_STYLE.findall(text)):
        tokens = body.split()
        rgba = None
        tag = -1
        name = " ".join(tokens).strip('"')
        if len(tokens) >= 6 and all(re.fullmatch(r"-?\d+", t) for t in tokens[-5:]):
            tag = int(tokens[-5])
            name = " ".join(tokens[:-5]).strip('"')
            if tag == SOLID_TAG and all(0 <= int(t) <= 255 for t in tokens[-4:]):
                rgba = tuple(int(t) for t in tokens[-4:])  # type: ignore[assignment]
        styles.append(TplStyle(id=i, name=name or f"style {i}", tag=tag, rgba=rgba))
    if not styles:
        raise _bad(path.name, "色（スタイル）が1つもありません", "the palette has no styles")
    return styles


# ---------------------------------------------------------------- conversion

class TlvConversion(BaseModel):
    out: Path
    cut_id: str
    size: tuple[int, int]
    drawings: int
    layers: list[str]
    frames: int
    parts: list[str]  # the style names that became colour-model parts
    notes: list[str] = Field(default_factory=list)  # "日本語 / English"


def _unique_names(styles: list[TplStyle], ids: list[int]) -> dict[int, str]:
    count = Counter(styles[i].name for i in ids)
    return {i: (styles[i].name if count[styles[i].name] == 1 else f"{styles[i].name} #{i}") for i in ids}


def convert_tlv(
    src: str | Path, out: str | Path, *, palette: str | Path | None = None, layer: str = "A", fps: int = 24, cut_id: str | None = None,
) -> TlvConversion:
    """Convert a TLV (with its TPL) into a new v0 cut folder at ``out``. ``src`` and the palette are never modified.

    Every frame is decoded into a work folder that becomes ``out`` only when all of them are good, so a bad file leaves no half-made cut.
    """
    src, out = Path(src), Path(out)
    if not re.fullmatch(r"[A-Za-z]", layer):
        raise TlvError("レイヤー名は英字1文字にしてください", "the layer must be a single letter")
    if not src.is_file():
        raise _bad(str(src), "ファイルではありません", "is not a file")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise _bad(str(out), "すでに存在し、空ではありません。上書きしません", "already exists and is not empty; refusing to overwrite")
    if out.resolve() == src.resolve() or src.resolve() in out.resolve().parents:
        raise _bad(str(out), "出力先は元のファイルの外にしてください", "the output folder must be outside the source")
    tpl = Path(palette) if palette is not None else src.with_suffix(".tpl")
    if not tpl.is_file():
        raise _bad(str(tpl), "パレット（.tpl）が見つかりません。--palette で指定するか、TLVと同じ場所に置いてください",
                   "no palette (.tpl) found; pass --palette or put it next to the TLV")
    level = read_level(src)
    styles = read_palette(tpl)
    if any(fr.suffix for fr in level.frames):
        raise _bad(src.name, "枝番つきのコマ（例: 1a）には対応していません", "frames with a letter suffix (such as 1a) are not supported")
    seen: set[int] = set()
    for fr in level.frames:
        if fr.number in seen or fr.number < 1:
            raise _bad(src.name, f"コマ番号{fr.number}が重複しているか、1未満です", f"frame number {fr.number} is repeated or below 1")
        seen.add(fr.number)

    notes: list[str] = []
    ink_use: Counter[int] = Counter()
    paint_use: Counter[int] = Counter()
    unknown: set[int] = set()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out.name}.importing-", dir=out.parent))
    try:
        table = np.zeros((4096, 4), np.uint8)  # id -> r, g, b, a; ids past the palette stay transparent
        for s in styles:
            if s.id < 4096 and s.rgba is not None:
                table[s.id] = s.rgba
        for fr in level.frames:
            v = read_frame(level, fr)
            ink, paint, tone = (v >> 20).astype(np.int64), ((v >> 8) & 0xFFF).astype(np.int64), (v & 0xFF).astype(np.int64)
            for ids in (np.unique(ink), np.unique(paint)):
                for i in ids.tolist():
                    if i >= len(styles):
                        unknown.add(i)
                    elif styles[i].rgba is None and i != 0:
                        raise _bad(src.name, f"スタイル{i}（{styles[i].name}）は単色ではない種類で、色を読めません", f"style {i} ({styles[i].name}) is not a plain colour and its colour cannot be read")
            line = table[ink].copy()
            line[..., 3] = np.rint((255 - tone) * line[..., 3] / 255.0).astype(np.uint8)
            pt = table[paint]
            drawing = f"{fr.number:04d}"
            for kind, arr in (("line", line), ("paint", pt)):
                target = work / kind / f"{layer}_{drawing}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(arr, "RGBA").save(target)
            solid_ink = (tone < 128) & (line[..., 3] > 0)
            for i, c in zip(*np.unique(ink[solid_ink], return_counts=True)):
                ink_use[int(i)] += int(c)
            for i, c in zip(*np.unique(paint[pt[..., 3] > 0], return_counts=True)):
                paint_use[int(i)] += int(c)
        if unknown:
            notes.append(f"パレットにないスタイル番号{sorted(unknown)}は透明として扱いました / style ids {sorted(unknown)} are not in the palette and were treated as transparent")
        if not ink_use:
            raise _bad(src.name, "線（インク）が1つもありません", "the level has no ink at all")
        line_style = ink_use.most_common(1)[0][0]
        if len(ink_use) > 1:
            others = ", ".join(styles[i].name for i in ink_use if i != line_style and i < len(styles))
            notes.append(f"線のスタイルが複数あります（{others}）。最も多い「{styles[line_style].name}」を線の色にし、他の線の色は絵のまま残しました / "
                         f"several ink styles are used ({others}); the most used, '{styles[line_style].name}', is the line colour and the others keep their own colour in the picture")
        used = sorted(paint_use)
        names = _unique_names(styles, used)
        parts = [PalettePart(name=names[i], name_ja=names[i], normal=tuple(int(c) for c in table[i, :3])) for i in used]  # type: ignore[arg-type]
        if not parts:
            notes.append("塗りがありません（線だけのレベルです） / no paint is used (a line-only level)")
        pal = Palette(
            character=src.stem, parts=parts, line_color=tuple(int(c) for c in table[line_style, :3]),  # type: ignore[arg-type]
            line_colors=[tuple(int(c) for c in table[i, :3]) for i in sorted(ink_use) if i != line_style and i < len(styles)],  # type: ignore[misc]
            trace_colors={"red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0)},
        )
        numbers = [fr.number for fr in level.frames]
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["frame", layer])
        for n in numbers:
            writer.writerow([n, f"{n:04d}"])
        notes.append("TLVにタイミングはないため、コマ番号ごとに1コマのタイムシートを作りました / a TLV has no timing: wrote a sheet with one frame per drawing number")
        notes.append("Toonzには影のレイヤーがないため shadow_on_paint_layer を設定し、レイヤー違いの検査は行いません / Toonz has no shadow layer: shadow_on_paint_layer is set, so the wrong-layer check is skipped")
        name = cut_id or src.stem
        meta = CutMeta(cut_id=name, width=level.width, height=level.height, fps=fps, layers=[layer], shadow_on_paint_layer=True)
        (work / "cut.json").write_text(meta.model_dump_json(), encoding="utf-8")
        (work / "palette.json").write_text(json.dumps(pal.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        (work / "timesheet.csv").write_text(buf.getvalue(), encoding="utf-8")
        if out.exists():
            out.rmdir()
        work.rename(out)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return TlvConversion(out=out, cut_id=name, size=(level.width, level.height), drawings=len(level.frames), layers=[layer], frames=len(numbers),
                         parts=[p.name for p in parts], notes=notes)
