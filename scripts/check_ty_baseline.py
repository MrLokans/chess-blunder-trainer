"""Fail when a ty baseline gained entries compared with an older one.

`ty check --update-baseline` absorbs new diagnostics as readily as it drops fixed
ones, so CI compares the PR's baseline with the base branch's: per file and rule,
the count may only go down.

Usage: check_ty_baseline.py BASE_BASELINE HEAD_BASELINE
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


def _entry_counts(path: Path) -> Counter[tuple[str, str]]:
    files = json.loads(path.read_text())["files"]
    return Counter(
        (file_path, entry["rule"])
        for file_path, entries in files.items()
        for entry in entries
    )


def main(argv: list[str]) -> int:
    base = _entry_counts(Path(argv[1]))
    head = _entry_counts(Path(argv[2]))
    grown = sorted(key for key in head if head[key] > base[key])
    for file_path, rule in grown:
        added = head[file_path, rule] - base[file_path, rule]
        print(f"{file_path}: {added} new `{rule}` baseline entries; fix them instead.")
    return 1 if grown else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
