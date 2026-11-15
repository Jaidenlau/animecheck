"""Issue Passato licence files. Run it on the issuer's own computer with the project's Python; the private key never leaves ~/Desktop/passato-data/keys/ and is never committed.

    .venv/bin/python scripts/make_licence.py keygen                      one-time: writes keys/licence_private.key (hex seed, mode 600) and keys/licence_public.key
    .venv/bin/python scripts/make_licence.py issue --studio "Studio X" --days 365 --out licence_studio_x.json
    .venv/bin/python scripts/make_licence.py verify licence_studio_x.json    check a file against the public key in the app (or --public HEX)

The public key printed by ``keygen`` goes into ``animecheck/licence.py`` (PUBLIC_KEY_HEX). Nothing here uses the network.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animecheck import ed25519, licence  # noqa: E402

KEYS = Path.home() / "Desktop" / "passato-data" / "keys"


def load_seed(keys: Path) -> bytes:
    p = keys / "licence_private.key"
    if not p.is_file():
        raise SystemExit(f"no private key at {p}; run keygen first")
    return bytes.fromhex(p.read_text(encoding="utf-8").strip())


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # a Windows console on a western code page cannot show the Japanese messages: show ? instead of stopping
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keys", type=Path, default=KEYS, help="folder with the private key (default: ~/Desktop/passato-data/keys)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    i = sub.add_parser("issue")
    i.add_argument("--studio", required=True)
    i.add_argument("--plan", default="studio")
    i.add_argument("--days", type=int, default=365)
    i.add_argument("--issued", default=None, help="YYYY-MM-DD (default: today)")
    i.add_argument("--features", default="", help="comma list")
    i.add_argument("--note", default="")
    i.add_argument("--out", type=Path, required=True)
    v = sub.add_parser("verify")
    v.add_argument("file", type=Path)
    v.add_argument("--public", default=None)
    a = ap.parse_args()
    keys: Path = a.keys.expanduser()
    if a.cmd == "keygen":
        priv = keys / "licence_private.key"
        if priv.exists():
            raise SystemExit(f"{priv} exists; refusing to overwrite a private key")
        keys.mkdir(parents=True, exist_ok=True)
        seed = secrets.token_bytes(32)
        fd = os.open(priv, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(seed.hex() + "\n")
        pub = ed25519.public_key(seed).hex()
        (keys / "licence_public.key").write_text(pub + "\n", encoding="utf-8")
        print(f"private key written to {priv} (keep it safe, never commit it)\npublic key (put it in animecheck/licence.py): {pub}")
        return 0
    if a.cmd == "issue":
        today = date.fromisoformat(a.issued) if a.issued else date.today()
        lic = licence.Licence(id=secrets.token_hex(8), studio=a.studio, plan=a.plan, issued=today, expires=today + timedelta(days=a.days),
                              features=[x.strip() for x in a.features.split(",") if x.strip()], note=a.note)
        a.out.write_text(json.dumps(licence.issue(load_seed(keys), lic), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {a.out}: {lic.studio}, {lic.issued} to {lic.expires}")
        return 0
    st = licence.check(a.file, public_hex=a.public)
    print(licence.message_all(st))
    return 0 if st.usable else 1


if __name__ == "__main__":
    sys.exit(main())
