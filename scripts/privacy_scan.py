"""Fail when publishable files contain common private-data patterns."""

from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {
    ".git",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
}
EXCLUDED_FILES = {Path(__file__).resolve()}
PATTERNS = {
    "private IPv4": re.compile(r"(?:192[.]168|10[.]0|172[.](?:1[6-9]|2[0-9]|3[01]))[.]"),
    "absolute home path": re.compile(r"(?:/home/|[A-Za-z]:[\\/]Users[\\/])"),
    "email address": re.compile(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}"
    ),
    "24-hex hardware identifier": re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{24}(?![0-9A-Fa-f])"),
    "64-hex private build identifier": re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])"),
}


def publishable_files() -> list[Path]:
    result: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.resolve() in EXCLUDED_FILES:
            continue
        if any(part in EXCLUDED_PARTS or part.endswith(".egg-info") for part in path.parts):
            continue
        result.append(path)
    return sorted(result)


def main() -> int:
    findings: list[str] = []
    for path in publishable_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for line_number, line in enumerate(text.splitlines(), 1):
            for label, pattern in PATTERNS.items():
                if pattern.search(line):
                    findings.append(f"{path.relative_to(ROOT)}:{line_number}: {label}")
    if findings:
        print("\n".join(findings), file=sys.stderr)
        return 1
    print(f"Privacy scan passed for {len(publishable_files())} files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
