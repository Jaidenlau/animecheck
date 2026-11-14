"""The retake list (リテイク表, Step 29): one row per problem with cut, frame, timecode, check type, a plain description and a close-up picture.

Exported as an .xlsx built with the standard library only (an .xlsx is zipped XML: no openpyxl), as a print view (A4 landscape HTML; the browser's
"Save as PDF" makes the PDF), and as CSV. Japanese, English and Simplified Chinese. Display only: nothing here changes a cut or a clip.
"""

from __future__ import annotations

import base64
import csv
import html
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image

from animecheck import config
from animecheck.i18n import LANGS, LIST_TEXT, PLAIN, SEVERITY, code_label

MAX_IMG_W, MAX_IMG_H = 280, 150  # pixels in the sheet


@dataclass
class Row:
    no: int
    source: str  # cut or clip name
    where: str  # layer_drawing, or the shot of a clip
    frame: int | None
    timecode: str
    code: str
    severity: str
    confidence: float
    detail_ja: str
    detail_en: str
    image: bytes | None  # PNG


def _png(img: Image.Image) -> bytes:
    img = img.convert("RGB")
    img.thumbnail((MAX_IMG_W * 2, MAX_IMG_H * 2))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# -- building the rows ------------------------------------------------------------------------------------------
def cut_rows(cut, report, with_images: bool = True, include_low: bool = False) -> list[Row]:  # type: ignore[no-untyped-def]
    """One row per flag of a cel report (flags at or above the display threshold, unless ``include_low``)."""
    from animecheck.report.closeup import enlarge
    from animecheck.report.overlay import render_drawing
    from animecheck.video.timecode import timecode

    cache: dict[tuple[str, str], Image.Image] = {}
    rows: list[Row] = []
    flags = [f for f in report.flags if include_low or f.confidence >= config.REPORT_MIN_CONFIDENCE]
    for f in sorted(flags, key=lambda f: (-{"high": 2, "medium": 1, "low": 0}[f.severity], f.frames[0] if f.frames else 0, f.layer, f.drawing)):
        frame = f.frames[0] if f.frames else None
        img = None
        if with_images and f.drawing:
            try:
                key = (f.layer, f.drawing)
                if key not in cache:
                    cache[key] = render_drawing(cut, f.layer, f.drawing)
                img = _png(enlarge(cache[key], f.bbox)[0])
            except (OSError, ValueError, KeyError):
                img = None
        rows.append(Row(no=len(rows) + 1, source=cut.root.name, where=f"{f.layer}_{f.drawing}" if f.drawing else f.layer, frame=frame,
                        timecode=timecode(frame - 1, cut.meta.fps) if frame else "", code=f.code, severity=f.severity, confidence=f.confidence,
                        detail_ja=f.message_ja, detail_en=f.message_en, image=img))
    return rows


def video_rows(report, report_dir: Path | None = None, include_low: bool = False) -> list[Row]:  # type: ignore[no-untyped-def]
    """One row per flag of a video report; the close-up is the crop (frames n-1, n, n+1) that check-video wrote, when it is there."""
    rows: list[Row] = []
    for i, f in enumerate(report.flags):
        if f.confidence < config.REPORT_MIN_CONFIDENCE and not include_low:
            continue
        img = None
        crop = report.crops.get(str(i))
        if crop and report_dir is not None and (report_dir / crop).is_file():
            try:
                im = Image.open(report_dir / crop)
                im.load()
                img = _png(im)
            except OSError:
                img = None
        rows.append(Row(no=len(rows) + 1, source=report.info.name, where=f"ショット{f.shot + 1} / shot {f.shot + 1} / 镜头{f.shot + 1}", frame=f.frame, timecode=f.time, code=f.code,
                        severity=f.severity, confidence=f.confidence, detail_ja=f.message_ja, detail_en=f.message_en, image=img))
    return rows


def _specific(detail: str, code: str, lang: str) -> str:
    """A video flag's message is the check's general sentence plus its particulars in brackets; the plain sentence is already in the row, so keep only the particulars."""
    generic = {**config.CODE_MESSAGES.get(lang, {}), **config.VIDEO_CODE_MESSAGES.get(lang, {})}.get(code, "")
    if generic and detail.startswith(generic):
        rest = detail[len(generic):].strip()
        if rest[:1] in "（(" and rest[-1:] in "）)":
            return rest[1:-1]
        return rest
    return detail


def cells(row: Row, lang: str) -> list[str]:
    """The text cells of a row (everything but the picture), in the language asked for."""
    plain = PLAIN[lang].get(row.code, {"what": "", "todo": ""})
    parts = row.where.split(" / ")  # "ja / en / zh" when the place has a name in each language, else one plain name
    where = parts[{"ja": 0, "en": 1, "zh": 2}[lang]] if len(parts) == 3 else row.where
    detail = _specific({"ja": row.detail_ja, "en": row.detail_en}.get(lang, ""), row.code, lang)
    return [str(row.no), row.source, where, "" if row.frame is None else str(row.frame), row.timecode, code_label(row.code, lang),
            plain["what"] + (f"（{detail}）" if detail and lang == "ja" else f" ({detail})" if detail and lang == "en" else ""), plain["todo"],
            f"{round(row.confidence * 100)}%", SEVERITY[lang][row.severity], "", ""]


# -- csv ----------------------------------------------------------------------------------------------------------
def write_csv(rows: list[Row], path: str | Path, lang: str = "ja") -> int:
    with Path(path).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(LIST_TEXT[lang]["cols"])  # type: ignore[arg-type]
        for r in rows:
            c = cells(r, lang)
            c[10] = ""  # no picture in a CSV
            w.writerow(c)
    return len(rows)


# -- print view (the PDF) -----------------------------------------------------------------------------------------
_CSS = """@page{size:A4 landscape;margin:10mm}body{margin:0;color:#111;font:12px/1.45 "Hiragino Sans","Yu Gothic","Noto Sans CJK SC","Microsoft YaHei",system-ui,sans-serif}
main{padding:10px 14px}h1{font-size:20px;margin:0 0 2px}.sub{color:#555;margin-bottom:8px}table{border-collapse:collapse;width:100%}
th,td{border:1px solid #999;padding:4px 6px;vertical-align:top;text-align:left}th{background:#eee}tr{break-inside:avoid}img{max-width:150px;max-height:110px;display:block}
.sev-high{color:#b00020;font-weight:700}.sev-medium{color:#b35c00;font-weight:700}.note{margin-top:8px;color:#555;font-size:11px}
button{font:inherit;padding:6px 14px;margin-bottom:8px}@media print{button{display:none}}"""


def render_html(rows: list[Row], lang: str = "ja", title_suffix: str = "") -> str:
    t = LIST_TEXT[lang]
    e = html.escape
    src = sorted({r.source for r in rows})
    out = [f'<!doctype html><html lang="{ {"ja": "ja", "en": "en", "zh": "zh-CN"}[lang] }"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
           f'<title>{e(str(t["title"]))} {e(title_suffix)}</title><style>{_CSS}</style></head><body><main>'
           f'<button onclick="window.print()">{e(str(t["print"]))}</button><h1>{e(str(t["title"]))}</h1>'
           f'<div class="sub">{e(str(t["source"]))}: {e(", ".join(src))} · {len(rows)} {e(str(t["count"]))} · {e(str(t["made"]))}: {date.today().isoformat()}</div>']
    if not rows:
        out.append(f"<p>{e(str(t['none']))}</p>")
    else:
        out.append("<table><tr>" + "".join(f"<th>{e(c)}</th>" for c in t["cols"]) + "</tr>")  # type: ignore[union-attr]
        for r in rows:
            c = cells(r, lang)
            img = f'<img alt="" src="data:image/png;base64,{base64.b64encode(r.image).decode("ascii")}">' if r.image else ""
            tds = [f"<td>{e(x)}</td>" for x in c]
            tds[9] = f'<td class="sev-{r.severity}">{e(c[9])}</td>'
            tds[10] = f"<td>{img}</td>"
            out.append("<tr>" + "".join(tds) + "</tr>")
        out.append("</table>")
    out.append(f'<div class="note">{e(str(t["note"]))}</div></main></body></html>')
    return "".join(out)


# -- xlsx: zipped XML, standard library only -----------------------------------------------------------------------
_COL_WIDTHS = [6, 22, 18, 7, 13, 18, 46, 38, 9, 11, 42, 12]
_ROW_PT = 112.0


def _col(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _cell(ref: str, text: str, style: int) -> str:
    if text == "":
        return f'<c r="{ref}" s="{style}"/>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(_XML_BAD.sub("", text))}</t></is></c>'


def _image_size(png: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as im:
        w, h = im.size
    k = min(MAX_IMG_W / w, MAX_IMG_H / h, 1.0)
    return max(1, round(w * k)), max(1, round(h * k))


def write_xlsx(rows: list[Row], path: str | Path, lang: str = "ja") -> int:
    """An .xlsx with the retake list on one sheet, the close-ups placed in their rows. Only zipfile and string building: no third-party package."""
    t = LIST_TEXT[lang]
    header = list(t["cols"])  # type: ignore[arg-type]
    sheet_rows = ['<row r="1" ht="22" customHeight="1">' + "".join(_cell(f"{_col(i)}1", h, 1) for i, h in enumerate(header)) + "</row>"]
    pics: list[tuple[int, bytes]] = []
    for n, r in enumerate(rows, start=2):
        c = cells(r, lang)
        ht = f' ht="{_ROW_PT}" customHeight="1"' if r.image else ""
        sheet_rows.append(f'<row r="{n}"{ht}>' + "".join(_cell(f"{_col(i)}{n}", x, 3 if i in (6, 7) else 2) for i, x in enumerate(c)) + "</row>")
        if r.image:
            pics.append((n, r.image))
    if not rows:
        sheet_rows.append('<row r="2">' + _cell("A2", str(t["none"]), 2) + "</row>")
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(_COL_WIDTHS))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    sheet = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet {ns}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
             f'<sheetFormatPr defaultRowHeight="15"/><cols>{cols}</cols><sheetData>{"".join(sheet_rows)}</sheetData>'
             '<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape" fitToHeight="0"/>'
             + ('<drawing r:id="rId1"/>' if pics else "") + "</worksheet>")
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Arial"/></font><font><b/><sz val="11"/><name val="Arial"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE8E8E8"/><bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"/><right style="thin"/><top style="thin"/><bottom style="thin"/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>'
              '<xf numFmtId="49" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
              '<xf numFmtId="49" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
          + ('<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>' if pics else "") + "</Types>")
    title = escape(str(t["title"]))[:31]
    files: dict[str, bytes | str] = {
        "[Content_Types].xml": ct,
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook {ns}><sheets><sheet name="{title}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": styles,
        "xl/worksheets/sheet1.xml": sheet,
    }
    if pics:
        anchors, rels = [], []
        for k, (n, png) in enumerate(pics, start=1):
            w, h = _image_size(png)
            anchors.append(
                f'<xdr:oneCellAnchor><xdr:from><xdr:col>10</xdr:col><xdr:colOff>38100</xdr:colOff><xdr:row>{n - 1}</xdr:row><xdr:rowOff>38100</xdr:rowOff></xdr:from><xdr:ext cx="{w * 9525}" cy="{h * 9525}"/>'
                f'<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{k + 1}" name="Picture {k}"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>'
                f'<xdr:blipFill><a:blip r:embed="rId{k}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
                f'<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{w * 9525}" cy="{h * 9525}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic><xdr:clientData/></xdr:oneCellAnchor>')
            rels.append(f'<Relationship Id="rId{k}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image{k}.png"/>')
            files[f"xl/media/image{k}.png"] = png
        files["xl/drawings/drawing1.xml"] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
                                              'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' + "".join(anchors) + "</xdr:wsDr>")
        files["xl/drawings/_rels/drawing1.xml.rels"] = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(rels) + "</Relationships>"
        files["xl/worksheets/_rels/sheet1.xml.rels"] = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing1.xml"/></Relationships>'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():  # [Content_Types].xml first, as Office expects
            z.writestr(name, data if isinstance(data, bytes) else data.encode("utf-8"))
    return len(rows)


# -- pdf: the print view through a browser that is already on the computer ---------------------------------------------
def find_browser() -> str | None:
    """A locally installed Chrome, Edge or Chromium (used only to print a local file to PDF; nothing is downloaded, nothing goes out)."""
    import os
    import shutil

    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Chromium.app/Contents/MacOS/Chromium",
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"), os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"), os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "chrome"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def write_pdf(html_path: Path, pdf_path: Path) -> None:
    import subprocess
    import tempfile

    browser = find_browser()
    if browser is None:
        raise ValueError("PDFにはChromeまたはEdgeが必要です。.htmlを開いて「PDFで保存」を使ってください / A PDF needs Chrome or Edge on this computer; open the .html file and use Save as PDF")
    with tempfile.TemporaryDirectory(prefix="animecheck-pdf-") as profile:  # a throwaway profile: the user's own browser profile is never touched
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={profile}", "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()]
        res = subprocess.run(cmd, capture_output=True, timeout=120)
    if not pdf_path.is_file() or pdf_path.stat().st_size < 100:
        raise ValueError(f"the browser could not print the PDF: {res.stderr.decode('utf-8', 'replace')[-200:]}")


# -- one call for the command ---------------------------------------------------------------------------------------
def export_all(rows: list[Row], stem: Path, lang: str, formats: tuple[str, ...]) -> list[Path]:
    """Write the formats asked for next to ``stem`` (``stem``.xlsx, .html, .csv); returns the files written."""
    out: list[Path] = []
    stem.parent.mkdir(parents=True, exist_ok=True)
    for fmt in formats:
        if fmt == "xlsx":
            write_xlsx(rows, stem.with_suffix(".xlsx"), lang)
            out.append(stem.with_suffix(".xlsx"))
        elif fmt == "html":
            stem.with_suffix(".html").write_text(render_html(rows, lang), encoding="utf-8")
            out.append(stem.with_suffix(".html"))
        elif fmt == "pdf":
            html_path = stem.with_suffix(".html")
            made = not html_path.exists()
            html_path.write_text(render_html(rows, lang), encoding="utf-8")
            try:
                write_pdf(html_path, stem.with_suffix(".pdf"))
            finally:
                if made and "html" not in formats:
                    html_path.unlink(missing_ok=True)
            out.append(stem.with_suffix(".pdf"))
        elif fmt == "csv":
            write_csv(rows, stem.with_suffix(".csv"), lang)
            out.append(stem.with_suffix(".csv"))
        else:
            raise ValueError(f"unknown format {fmt}")
    return out
