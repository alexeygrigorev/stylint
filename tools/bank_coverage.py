#!/usr/bin/env python3
"""Measure slop-bank highlighter coverage against the bank itself.

Usage:
    python3 tools/bank_coverage.py --bank <path to slop-examples.md>

For every parsed bank entry, the entry's own quoted example (its
longest quoted string) is run through the highlighter twice: once
with only the generalized patterns (the distilled rules) and once
with only the literal layer (the banked phrases). The report counts:

- generalized: entries the distilled rules catch on their own
  example - this is the number that says the distillation works;
- literal only: entries caught only because their exact phrase is
  in the bank - a new wording of the same slop would slip;
- missed: entries neither layer catches on their own example
  (usually because the parser could not extract the example, or the
  example is a heading/label rather than a sentence).

Run after bank_build.py whenever the bank changes.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stylint.bank import GENERALIZED_PATTERNS, find_bank_hits, parse_bank
from stylint.animacy import find_animacy


def _generalized_only(text: str) -> bool:
    if find_animacy(text):
        return True
    return any(p.regex.search(text) for p in GENERALIZED_PATTERNS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", required=True, help="path to slop-examples.md")
    args = parser.parse_args()

    bank_path = Path(args.bank)
    entries = parse_bank(bank_path.read_text(encoding="utf-8"))

    generalized, literal_only, missed = [], [], []
    for entry in entries:
        if _generalized_only(entry.test_text):
            generalized.append(entry)
            continue
        hits = find_bank_hits(entry.test_text, entries)
        if hits:
            literal_only.append(entry)
        else:
            missed.append(entry)

    total = len(entries)
    print(f"bank entries parsed: {total}")
    print(f"caught by generalized patterns: {len(generalized)}")
    print(f"caught by literal layer only:   {len(literal_only)}")
    print(f"missed by both layers:          {len(missed)}")
    if missed:
        print("\nmissed entries (section / probe text):")
        for e in missed:
            print(f"  - {e.section} / {e.test_text[:80]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
