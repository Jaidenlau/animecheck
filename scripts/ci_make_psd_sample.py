"""CI helper: write a small PSD delivery (PSDs, XDTS, studio_profile.json, palette.json) from a synthetic cut, so the packaged Windows app can be tested on a PSD delivery.

    python scripts/ci_make_psd_sample.py psd_sample

Needs the repository checkout (it uses the test fixture that writes PSDs) and psd-tools. Nothing is downloaded.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from animecheck.synthetic.generate import GenerateParams, generate_cut  # noqa: E402
from tests.fixtures.delivery import write_delivery  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "psd_sample").resolve()
    cut = generate_cut(out.parent / "_psd_sample_cut", GenerateParams(seed=2, width=640, height=360, drawings=6))
    write_delivery(cut, out)
    print(f"wrote {out}: {len(list(out.glob('*.psd')))} PSDs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
