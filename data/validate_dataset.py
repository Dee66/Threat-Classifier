"""CLI to validate synthetic or real alert datasets against schema contracts."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from alert_triage_classifier.data.validation import DatasetValidationError, validate_csv, validate_jsonl

LOGGER = logging.getLogger("alert_triage.dataset_validation")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate alert datasets against schema and taxonomy")
    parser.add_argument("path", type=Path, help="Path to dataset (CSV or JSONL)")
    parser.add_argument(
        "--taxonomy-path",
        type=Path,
        default=None,
        help="Optional taxonomy override (defaults to data/taxonomy.json)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    args = parse_args(argv)
    if args.path.suffix.lower() == ".csv":
        validator = validate_csv
    elif args.path.suffix.lower() in {".jsonl", ".ndjson"}:
        validator = validate_jsonl
    else:
        LOGGER.error("Unsupported file type: %s", args.path.suffix)
        return 2

    try:
        records = validator(args.path, taxonomy_path=args.taxonomy_path)
    except FileNotFoundError:
        LOGGER.error("Dataset not found: %s", args.path)
        return 2
    except DatasetValidationError as exc:
        LOGGER.error("Validation failed: %s findings", len(exc.findings))
        for finding in exc.findings:
            LOGGER.error("Row %s: %s", finding.row_number, finding.message)
        return 1

    LOGGER.info("Validation succeeded: %s records", len(records))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
