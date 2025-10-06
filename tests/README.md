# Test Suite Overview

- `test_cli.py` - Guards CLI entry points, ensuring placeholders raise until implemented.
- `test_progress_script.py` - Verifies automation behind the delivery checklist progress bar.
- `test_placeholder.py` - Ensures the package imports cleanly while scaffolding evolves.

Add new tests alongside feature work and wire them into the Nox `tests` session.
