"""Build dist/Passato.app: a double-clickable Mac app that opens the Passato demo.

    python scripts/build_mac_app.py            writes dist/Passato.app (dist/ is git-ignored)
    python scripts/build_mac_app.py --out DIR  writes DIR/Passato.app instead

A plain .app bundle: Contents/Info.plist and Contents/MacOS/Passato, a shell script. No new dependency and nothing is compiled. The
script runs ``animecheck serve --demo --notes`` (notes mode: the メモ button and live reload) from THIS repo's .venv (the repo path is written into the script when it is built, so rebuild
after moving the repo), opens the browser on it, and stops the server when

  * the browser page is closed (the page tells the server; a reload does not count), or
  * the app is quit (SIGTERM, SIGINT or SIGHUP reach the script, which stops the server first).

The demo runs on a throwaway copy of demo/, so nothing it does (fix, undo, feedback) touches the repo. The server listens on
127.0.0.1 only. Same input, same bundle: building twice gives byte-identical files.
Standard library only; the optional ad-hoc signature uses macOS's own ``codesign`` when it exists.
"""

from __future__ import annotations

import argparse
import plistlib
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "Passato"
BUNDLE_ID = "local.passato.demo"  # not a real domain: this app is not published anywhere

LAUNCHER = r"""#!/bin/bash
# Passato.app launcher (built by scripts/build_mac_app.py). Starts the demo server, opens the browser, stops the server on quit.
REPO=__REPO__
BIN="$REPO/.venv/bin/animecheck"
LOG_DIR="$HOME/Library/Logs/Passato"
mkdir -p "$LOG_DIR"

fail() {
    /usr/bin/osascript -e "display dialog \"$1\" with title \"Passato\" buttons {\"OK\"} default button \"OK\" with icon stop" >/dev/null 2>&1
    echo "Passato: $1" >&2
    exit 1
}
[ -x "$BIN" ] || fail "Passato cannot find its program at $BIN. Rebuild the app with: python scripts/build_mac_app.py"
[ -f "$REPO/demo/cut_flagged/cut.json" ] || fail "The demo cuts are missing from $REPO/demo. Rebuild them with: python scripts/build_demo.py"

PORT="${PASSATO_PORT:-$("$REPO/.venv/bin/python" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')}"
cd "$REPO" || exit 1
"$BIN" serve --demo --no-open --notes --port "$PORT" >>"$LOG_DIR/passato-app.log" 2>&1 &
SERVER=$!

stop() {
    kill "$SERVER" 2>/dev/null
    wait "$SERVER" 2>/dev/null
    exit 0
}
trap stop TERM INT HUP

for _ in $(seq 1 100); do  # up to 20 seconds for the server to listen
    /usr/bin/curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break
    kill -0 "$SERVER" 2>/dev/null || fail "The Passato server stopped while starting. See $LOG_DIR/passato-app.log"
    sleep 0.2
done
[ -n "$PASSATO_NO_BROWSER" ] || /usr/bin/open "http://127.0.0.1:$PORT/"

wait "$SERVER"  # returns when the page is closed (the server ends itself) or when the trap above runs
exit 0
"""


def info_plist() -> dict[str, object]:
    sys.path.insert(0, str(ROOT))
    from animecheck import __version__

    return {
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleExecutable": APP_NAME,
        "CFBundlePackageType": "APPL",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleVersion": __version__,
        "CFBundleShortVersionString": __version__,
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.graphics-design",
    }


def build_app(out_dir: Path, repo: Path = ROOT) -> Path:
    """Write ``out_dir/Passato.app`` (replacing an earlier one) for the clone at ``repo``. Returns the bundle path."""
    app = out_dir / f"{APP_NAME}.app"
    if app.exists():
        shutil.rmtree(app)
    macos = app / "Contents" / "MacOS"
    macos.mkdir(parents=True)
    quoted = "'" + str(repo.resolve()).replace("'", "'\\''") + "'"
    launcher = macos / APP_NAME
    launcher.write_text(LAUNCHER.replace("__REPO__", quoted), encoding="utf-8")
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    with (app / "Contents" / "Info.plist").open("wb") as f:
        plistlib.dump(info_plist(), f, sort_keys=True)
    return app


def ad_hoc_sign(app: Path) -> bool:
    """Sign the bundle with the free ad-hoc identity so macOS sees a consistent bundle. Best effort; the app works without it."""
    if sys.platform != "darwin" or shutil.which("codesign") is None:
        return False
    return subprocess.run(["codesign", "--force", "--sign", "-", str(app)], capture_output=True).returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "dist", help="folder to put Passato.app in (default: dist/)")
    args = ap.parse_args()
    if not (ROOT / ".venv" / "bin" / "animecheck").is_file():
        raise SystemExit(f"no {ROOT / '.venv' / 'bin' / 'animecheck'}: create the venv and run pip install -e '.[web]' first")
    app = build_app(args.out)
    signed = ad_hoc_sign(app)
    print(f"Wrote {app}" + (" (ad-hoc signed)" if signed else ""))


if __name__ == "__main__":
    main()
