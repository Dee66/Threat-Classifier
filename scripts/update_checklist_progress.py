#!/usr/bin/env python3
"""Update the progress bar in checklist.md based on completed tasks."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST_PATH = ROOT / "checklist.md"
START_MARKER = "<!-- PROGRESS:START -->"
END_MARKER = "<!-- PROGRESS:END -->"
BAR_LENGTH = 20


def build_progress_bar(percentage: float) -> str:
    filled = int(round((percentage / 100.0) * BAR_LENGTH))
    filled = max(0, min(BAR_LENGTH, filled))
    return "█" * filled + "░" * (BAR_LENGTH - filled)


def compute_counts(content: str) -> tuple[int, int]:
    total = len(re.findall(r"- \[[ xX]\]", content))
    completed = len(re.findall(r"- \[[xX]\]", content))
    return completed, total


def render_block(completed: int, total: int) -> str:
    if total == 0:
        percentage = 0
    else:
        percentage = round((completed / total) * 100)
    bar = build_progress_bar(percentage)
    return (
        f"{START_MARKER}\n"
        f"> Progress: {percentage}% complete ({completed}/{total} items)\n"
        f"> {bar}\n"
        f"{END_MARKER}"
    )


def main() -> None:
    if not CHECKLIST_PATH.exists():
        raise SystemExit(f"Checklist not found at {CHECKLIST_PATH}")

    content = CHECKLIST_PATH.read_text(encoding="utf-8")

    if START_MARKER not in content or END_MARKER not in content:
        raise SystemExit("Progress markers not found in checklist.md")

    completed, total = compute_counts(content)
    block = render_block(completed, total)

    pattern = re.compile(
        rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}",
        flags=re.DOTALL,
    )
    updated = pattern.sub(block, content)
    CHECKLIST_PATH.write_text(updated, encoding="utf-8")
    print(f"Progress updated: {completed}/{total} ({block.splitlines()[1]})")


if __name__ == "__main__":
    main()
