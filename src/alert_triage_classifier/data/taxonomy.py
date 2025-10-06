from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TAXONOMY_PATH = REPO_ROOT / "data" / "taxonomy.json"


@lru_cache(maxsize=1)
def load_taxonomy(path: Path | None = None) -> Dict[str, Any]:
    """Load the alert taxonomy.

    The taxonomy is cached to avoid repeated disk IO while powering both the synthetic
    generator and validation routines. Passing ``path`` bypasses the cache to support
    alternate distributions during tests.
    """

    target = path or DEFAULT_TAXONOMY_PATH
    with target.open("r", encoding="utf-8") as handle:
        return json.load(handle)
