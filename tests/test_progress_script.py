from __future__ import annotations

import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "update_checklist_progress.py"
SPEC = importlib.util.spec_from_file_location(
    "update_checklist_progress", MODULE_PATH
)
if SPEC is None or SPEC.loader is None:  # pragma: no cover - defensive
    raise RuntimeError("Unable to load progress script module")
progress = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(progress)


def test_compute_counts() -> None:
    content = """
- [ ] Task 1
- [x] Task 2
- [X] Task 3
"""
    completed, total = progress.compute_counts(content)
    assert completed == 2
    assert total == 3


def test_build_progress_bar_bounds() -> None:
    assert progress.build_progress_bar(0) == "░" * 20
    assert progress.build_progress_bar(100) == "█" * 20


def test_render_block_formats_progress() -> None:
    block = progress.render_block(5, 10)
    assert "Progress: 50%" in block
    assert "█████" in block
