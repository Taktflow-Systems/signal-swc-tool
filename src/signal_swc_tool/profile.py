"""Optional strict project-profile constraints."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


_SHORT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_SUMMARY_FIELDS = frozenset(
    {
        "ecus",
        "swcs",
        "ports",
        "interfaces",
        "runnables",
        "events",
        "mapped_signal_identities",
        "mapped_runnables",
        "unmapped_signals",
        "unmapped_runnables",
        "unmapped_signal_sets",
        "differences",
    }
)


class ProfileError(ValueError):
    """A stable strict-profile diagnostic."""


@dataclass(frozen=True)
class StrictProfile:
    governed_ecus: tuple[str, ...]
    expected_summary: dict[str, int]

    def check(self, summary: dict[str, Any]) -> None:
        for field, expected in sorted(self.expected_summary.items()):
            actual = summary.get(field)
            if actual != expected:
                raise ProfileError(
                    f"profile expected summary.{field}={expected}, actual={actual}"
                )


def load_profile(path: str | Path | None) -> StrictProfile | None:
    if path is None:
        return None
    profile_path = Path(path)
    try:
        raw = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProfileError(f"cannot read strict profile '{profile_path.name}'") from exc
    if not isinstance(raw, dict):
        raise ProfileError("strict profile root must be an object")
    allowed = {"schema", "governed_ecus", "expected_summary"}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ProfileError(f"strict profile contains unknown key '{unknown[0]}'")
    if raw.get("schema") != "signal-swc-profile-v1":
        raise ProfileError("strict profile schema must be 'signal-swc-profile-v1'")

    ecus = raw.get("governed_ecus", [])
    if not isinstance(ecus, list) or not ecus:
        raise ProfileError("strict profile governed_ecus must be a non-empty array")
    normalized_ecus: list[str] = []
    for value in ecus:
        if not isinstance(value, str) or not _SHORT_NAME.fullmatch(value):
            raise ProfileError("strict profile ECU names must be exact SHORT-NAMEs")
        normalized_ecus.append(value.lower())
    if len(set(normalized_ecus)) != len(normalized_ecus):
        raise ProfileError("strict profile governed_ecus contains duplicates")

    expected = raw.get("expected_summary", {})
    if not isinstance(expected, dict):
        raise ProfileError("strict profile expected_summary must be an object")
    unknown_summary = sorted(set(expected) - _SUMMARY_FIELDS)
    if unknown_summary:
        raise ProfileError(
            f"strict profile contains unknown summary field '{unknown_summary[0]}'"
        )
    for field, value in expected.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ProfileError(
                f"strict profile expected_summary.{field} must be a non-negative integer"
            )
    return StrictProfile(tuple(normalized_ecus), dict(expected))
