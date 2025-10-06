"""Smoke tests ensuring the package is importable.

These keep coverage tooling satisfied until real tests are added.
"""

from __future__ import annotations

import importlib


def test_package_importable() -> None:
    """The top-level package should import without raising."""
    importlib.import_module("alert_triage_classifier")
