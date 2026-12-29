#!/usr/bin/env python3
"""Regenerate the packaged slop-bank literal layer from the bank file.

Usage:
    python3 tools/bank_build.py --bank <path to slop-examples.md> \
        [--out stylint/data/bank_phrases.json]

Run this after adding or editing an entry in the slop bank
(bots-management, .agents/skills/slop-bank/references/slop-examples.md).
The output is the snapshot stylint/bank.py loads when no live bank
file is given. Then re-measure coverage:

    python3 tools/bank_coverage.py --bank <path to slop-examples.md>
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stylint.bank import entries_to_json, parse_bank


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", required=True, help="path to slop-examples.md")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent.parent / "stylint" / "data" / "bank_phrases.json"),
        help="where to write the snapshot (default: stylint/data/bank_phrases.json)",
    )
    args = parser.parse_args()

    bank_path = Path(args.bank)
    entries = parse_bank(bank_path.read_text(encoding="utf-8"))
    out = Path(args.out)
    out.write_text(entries_to_json(entries, str(bank_path)), encoding="utf-8")
    phrases = sum(len(e.phrases) for e in entries)
    print(f"bank entries parsed: {len(entries)} ({phrases} quoted phrases)")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
