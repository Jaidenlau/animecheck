"""Issue Passato update packages. Run it on the issuer's own computer with the project's Python; it uses the same private key as the licences
(``~/Desktop/passato-data/keys/licence_private.key``, never in the repository) and never touches the network.

    .venv/bin/python scripts/make_update.py issue --serial 3 --id tune-2026-11 --note-ja "..." --note-en "..." --note-zh "..." \\
        [--overrides config_overrides.json] [--labels labels.json] [--min-app 0.1.0] --out update_3.passato-update
    .venv/bin/python scripts/make_update.py verify update_3.passato-update [--public HEX]

``config_overrides.json`` is ``{"NAME": number}`` for thresholds in animecheck/config.py; ``labels.json`` is ``{"CODE_LABELS": {"ja": {"CODE": "text"}}}``.
The package is checked as the app would check it (a package the app would refuse is not written). See animecheck/updates.py.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animecheck import licence, updates  # noqa: E402
from scripts.make_licence import KEYS, load_seed  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keys", type=Path, default=KEYS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("issue")
    i.add_argument("--serial", type=int, required=True)
    i.add_argument("--id", required=True)
    i.add_argument("--min-app", default="0.0.0")
    i.add_argument("--note-ja", default="")
    i.add_argument("--note-en", default="")
    i.add_argument("--note-zh", default="")
    i.add_argument("--overrides", type=Path)
    i.add_argument("--labels", type=Path)
    i.add_argument("--out", type=Path, required=True)
    v = sub.add_parser("verify")
    v.add_argument("file", type=Path)
    v.add_argument("--public", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "issue":
        files: dict[str, bytes] = {}
        if a.overrides:
            files["config_overrides.json"] = a.overrides.read_bytes()
        if a.labels:
            files["labels.json"] = a.labels.read_bytes()
        try:
            updates._validated(files)  # refuse to sign what the app would refuse
        except updates.UpdateError as e:
            raise SystemExit(f"not signed: {e}")
        notes = {k: v for k, v in (("ja", a.note_ja), ("en", a.note_en), ("zh", a.note_zh)) if v}
        info = updates.UpdateInfo(id=a.id, serial=a.serial, min_app_version=a.min_app, issued=date.today(), notes=notes)
        updates.issue(load_seed(a.keys.expanduser()), info, files, a.out)
        print(f"wrote {a.out}: update {a.id}, serial {a.serial}, {len(files)} file(s)")
        return 0
    try:
        info, files = updates._read_package(a.file, a.public or licence.PUBLIC_KEY_HEX)
    except updates.UpdateError as e:
        print(e)
        return 1
    print(f"valid: {info.id}, serial {info.serial}, files {', '.join(f.path for f in info.files) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
