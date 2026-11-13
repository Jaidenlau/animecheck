"""Install the AnimeCheck git hooks (pre-commit and pre-push) into this clone.

    python scripts/install_hooks.py

Run it once per clone (on the PC too): git does not copy hooks with the repository, so the sources live in scripts/hooks/ and
this script copies them into the clone's hooks folder (wherever git says it is, so worktrees and core.hooksPath work).
An existing different hook is kept as <name>.bak. Standard library only; it makes no network calls.
"""

from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from pathlib import Path

SOURCES = Path(__file__).resolve().parent / "hooks"


def hooks_dir(repo: Path) -> Path:
    out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"], capture_output=True, text=True, check=True)
    path = Path(out.stdout.strip())
    return path if path.is_absolute() else repo / path


def install(repo: Path) -> list[Path]:
    """Copy every hook in scripts/hooks/ into ``repo``'s hooks folder, executable, with LF line endings. Returns what was written."""
    target = hooks_dir(repo)
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for src in sorted(p for p in SOURCES.iterdir() if p.is_file()):
        data = src.read_bytes().replace(b"\r\n", b"\n")  # a CRLF checkout would break a shell script
        dest = target / src.name
        if dest.exists() and dest.read_bytes() != data:
            shutil.copy2(dest, dest.with_name(dest.name + ".bak"))
        dest.write_bytes(data)
        dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        written.append(dest)
    return written


def main(argv: list[str]) -> int:
    repo = Path(argv[1]).resolve() if len(argv) > 1 else SOURCES.parent.parent
    try:
        written = install(repo)
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"could not install the hooks: {repo} is not a git clone, or git is missing ({e})", file=sys.stderr)
        return 1
    for path in written:
        print(f"installed {path}")
    print("pre-commit blocks private data (realframes/, realframes_out/, synthetic/, .psd/.tga/.tif/.mp4 outside tests/fixtures/);")
    print("pre-push clears __pycache__ and runs pytest, and blocks the push if a test fails.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
