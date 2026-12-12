from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "check_ty_baseline.py"
ARG = "invalid-argument-type"


def _entry(rule: str) -> dict[str, object]:
    return {"rule": rule, "startColumn": 1, "endColumn": 2, "lineCount": 1}


def _baseline(tmp_path: Path, name: str, files: dict[str, list[str]]) -> Path:
    path = tmp_path / name
    payload = {
        "version": 0,
        "files": {
            file_path: [_entry(rule) for rule in rules]
            for file_path, rules in files.items()
        },
    }
    path.write_text(json.dumps(payload))
    return path


def _check(base: Path, head: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(base), str(head)],
        capture_output=True,
        text=True,
        check=False,
    )


class TestCheckTyBaseline:
    @pytest.mark.parametrize(
        "head_files",
        [
            {"a.py": [ARG, ARG]},
            {"a.py": [ARG]},
            {},
        ],
        ids=["unchanged", "shrunk", "emptied"],
    )
    def test_passes_when_nothing_grew(
        self, tmp_path: Path, head_files: dict[str, list[str]]
    ):
        base = _baseline(tmp_path, "base.json", {"a.py": [ARG, ARG]})
        head = _baseline(tmp_path, "head.json", head_files)

        assert _check(base, head).returncode == 0

    @pytest.mark.parametrize(
        "head_files",
        [
            {"a.py": [ARG, ARG, ARG]},
            {"a.py": [ARG, ARG], "b.py": [ARG]},
            # Fixing one rule doesn't pay for a new diagnostic of another.
            {"a.py": [ARG, "missing-attribute"]},
        ],
        ids=["more-of-a-rule", "new-file", "traded-rule"],
    )
    def test_fails_when_an_entry_was_added(
        self, tmp_path: Path, head_files: dict[str, list[str]]
    ):
        base = _baseline(tmp_path, "base.json", {"a.py": [ARG, ARG]})
        head = _baseline(tmp_path, "head.json", head_files)

        result = _check(base, head)

        assert result.returncode == 1
        assert "baseline entries; fix them instead" in result.stdout
