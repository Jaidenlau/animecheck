"""Build the packaged app with PyInstaller (a build-time tool: it is installed by the build workflow, never a dependency of the project).

    python scripts/build_pyinstaller.py                      dist/Passato/ (Windows, Linux) or dist/Passato.app (macOS)
    python scripts/build_pyinstaller.py --zip NAME.zip       and a zip of it next to the repo root
    python scripts/build_pyinstaller.py --dry-run            print the command only

Nothing is downloaded or sent anywhere. The zip is made with the standard library.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "scripts" / "passato_app.py"


def command() -> list[str]:
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", "Passato", "--windowed" if sys.platform == "darwin" else "--console", "--onedir",
           "--collect-data", "animecheck", "--collect-submodules", "animecheck", "--collect-submodules", "skimage", "--collect-data", "skimage",
           "--collect-submodules", "psd_tools", "--collect-data", "psd_tools", "--collect-submodules", "uvicorn", "--hidden-import", "uvicorn.logging", "--hidden-import", "uvicorn.loops.auto", "--hidden-import", "uvicorn.protocols.http.auto",
           "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"), "--specpath", str(ROOT / "build"), str(ENTRY)]
    return cmd


def zip_dir(src: Path, out: Path) -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                z.write(p, Path(src.name) / p.relative_to(src))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cmd = command()
    if a.dry_run:
        print(" ".join(cmd))
        return 0
    shutil.rmtree(ROOT / "dist", ignore_errors=True)
    subprocess.run(cmd, check=True, cwd=ROOT)
    built = ROOT / "dist" / ("Passato.app" if sys.platform == "darwin" else "Passato")
    if not built.exists():
        print(f"expected {built}", file=sys.stderr)
        return 1
    if a.zip:
        zip_dir(built, ROOT / a.zip)
        print(f"wrote {ROOT / a.zip}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
