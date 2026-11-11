"""The FastAPI app behind ``animecheck serve``.

A page on localhost can be reached by other web pages open in the same browser, so every request
is checked: the Host header must be a loopback name (this stops DNS rebinding) and every API call
needs a random per-run token that only the page we serve can read. Browsing lists folders only,
checking reads a cut and never writes, and fixing writes a new sibling folder and never overwrites.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from animecheck import config
from animecheck.checks.runner import run_all
from animecheck.fixes.apply import fix_cut
from animecheck.io.cut_folder import CutFormatError, load_cut
from animecheck.report.html import render_html
from animecheck.web.page import PAGE

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
MAX_BROWSE_ENTRIES = 500
MAX_FIXED_COPIES = 99
# Everything the page needs is inline; the report runs in a sandboxed srcdoc frame.
CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'"
)


class PathBody(BaseModel):
    path: str


def _hostname(header: str | None) -> str:
    """'127.0.0.1:8765' -> '127.0.0.1'. IPv6 literals and missing headers give '' (never allowed)."""
    if not header or header.startswith("["):
        return ""
    return header.rsplit(":", 1)[0]


def _folder(raw: str) -> Path:
    p = Path(raw).expanduser()
    try:
        p = p.resolve()
    except OSError as e:
        raise HTTPException(400, f"cannot read {raw}: {e}") from e
    if not p.is_dir():
        raise HTTPException(404, f"not a folder: {p}")
    return p


def _is_cut(p: Path) -> bool:
    return (p / "cut.json").is_file()


def _fixed_sibling(src: Path) -> Path:
    for n in range(1, MAX_FIXED_COPIES + 1):
        out = src.with_name(f"{src.name}_fixed" + ("" if n == 1 else f"_{n}"))
        if not out.exists():
            return out
    raise HTTPException(409, f"{MAX_FIXED_COPIES} fixed copies of {src.name} already exist next to it")


def create_app(token: str | None = None, start_dir: str | Path | None = None) -> FastAPI:
    app = FastAPI(title="AnimeCheck", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token = token or secrets.token_urlsafe(24)
    start = Path(start_dir or os.getcwd()).expanduser().resolve()

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        if _hostname(request.headers.get("host")) not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "this server only answers on localhost"}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def need_token(x_animecheck_token: str | None = Header(default=None)) -> None:
        if not x_animecheck_token or not secrets.compare_digest(x_animecheck_token, app.state.token):
            raise HTTPException(403, "missing or wrong token; reload the page")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return PAGE.replace("__TOKEN__", app.state.token)

    @app.get("/api/browse", dependencies=[Depends(need_token)])
    def browse(path: str | None = None) -> dict:
        here = _folder(path) if path else start
        entries = []
        try:
            for child in sorted(here.iterdir(), key=lambda c: c.name.lower()):
                if child.name.startswith(".") or not child.is_dir():
                    continue
                entries.append({"name": child.name, "path": str(child), "is_cut": _is_cut(child)})
                if len(entries) >= MAX_BROWSE_ENTRIES:
                    break
        except PermissionError as e:
            raise HTTPException(403, f"not allowed to read {here}") from e
        parent = str(here.parent) if here.parent != here else None
        return {"path": str(here), "parent": parent, "is_cut": _is_cut(here), "entries": entries}

    @app.post("/api/check", dependencies=[Depends(need_token)])
    def check(body: PathBody) -> dict:
        folder = _folder(body.path)
        try:
            cut = load_cut(folder)
        except CutFormatError as e:
            raise HTTPException(400, str(e)) from e
        report = run_all(cut)
        shown = [f for f in report.flags if f.confidence >= config.REPORT_MIN_CONFIDENCE]
        return {
            "cut_id": cut.meta.cut_id,
            "path": str(folder),
            "html": render_html(cut, report),
            "summary": {
                "total": len(shown),
                "high": sum(f.severity == "high" for f in shown),
                "medium": sum(f.severity == "medium" for f in shown),
                "low": sum(f.severity == "low" for f in shown),
                "low_confidence": len(report.flags) - len(shown),
                "seconds": round(report.seconds, 1),
            },
        }

    @app.post("/api/fix", dependencies=[Depends(need_token)])
    def fix(body: PathBody) -> dict:
        folder = _folder(body.path)
        out = _fixed_sibling(folder)
        try:
            log = fix_cut(folder, out)
        except (CutFormatError, ValueError) as e:
            raise HTTPException(400, str(e)) from e
        return {
            "out": str(out),
            "fixes": len(log.fixes),
            "unfixed": len(log.unfixed),
            "unfixed_reasons": sorted({u.reason for u in log.unfixed})[:10],
        }

    return app
