"""Entry point of the packaged app (PyInstaller): opens the Passato studio in the browser. Everything runs on this computer; the server listens on 127.0.0.1 only.

    Passato.exe            the studio (video and cuts)
    Passato.exe serve ...  any other animecheck command works the same way, e.g. ``Passato.exe check CUT --out REPORT``
"""

from __future__ import annotations

import multiprocessing
import sys


def main() -> None:
    multiprocessing.freeze_support()
    from animecheck.cli import app

    args = sys.argv[1:]
    app(args if args else ["studio"])


if __name__ == "__main__":
    main()
