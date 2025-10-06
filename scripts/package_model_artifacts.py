"""Utility for bundling trained artifacts and uploading them to S3.

This script keeps deployment automation lightweight: package the contents of a
training output directory into a SageMaker-compatible ``model.tar.gz`` and
optionally push it to the environment's model artifacts bucket.

Example (package only):
    poetry run python scripts/package_model_artifacts.py --env dev

Example (package + upload):
    poetry run python scripts/package_model_artifacts.py --env prod --upload

The script intentionally defaults to customer-managed KMS encryption and tags
the uploaded object with FinOps metadata for cost attribution.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from alert_triage_classifier.config import load_config
from alert_triage_classifier.packaging import (
    build_model_tarball,
    default_output_path,
    resolve_source_dir as packaging_resolve_source_dir,
    upload_to_s3,
)

LOGGER = logging.getLogger("package_model_artifacts")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Package model artifacts for SageMaker deployment")
    parser.add_argument("--env", dest="env", help="Environment to load (defaults to THREAT_ENV)")
    parser.add_argument(
        "--source-dir",
        dest="source_dir",
        type=Path,
        help="Directory containing trained artifacts",
    )
    parser.add_argument(
        "--output",
        dest="output",
        type=Path,
        help="Destination tarball path (defaults to dist/<env>/model.tar.gz)",
    )
    parser.add_argument(
        "--upload",
        dest="upload",
        action="store_true",
        help="Upload the packaged tarball to S3",
    )
    parser.add_argument(
        "--s3-key",
        dest="s3_key",
        help="Override S3 object key (defaults to config.ml.inference.model_artifact_key)",
    )
    parser.add_argument(
        "--verbose",
        dest="verbose",
        action="store_true",
        help="Enable debug logging",
    )
    return parser.parse_args()


resolve_source_dir = packaging_resolve_source_dir


def main() -> None:
    args = parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    config = load_config(args.env)

    source_dir = resolve_source_dir(config, args.source_dir)
    output_path = Path(args.output).resolve() if args.output else default_output_path(config)

    tarball = build_model_tarball(source_dir, output_path)

    if args.upload:
        s3_key = args.s3_key or config.ml.inference.model_artifact_key
        upload_to_s3(tarball, config=config, s3_key=s3_key)
    else:
        LOGGER.info("Skipping upload (use --upload to push to S3)")


if __name__ == "__main__":  # pragma: no cover
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        LOGGER.exception("Packaging failed: %s", exc)
        raise
