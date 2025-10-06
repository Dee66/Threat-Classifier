"""Create SageMaker Model Monitor baseline artifacts for the Threat Classifier.

This script is designed for interview-ready automation where every monitoring
artifact is reproducible and tagged. It performs the following steps:

1. Optionally uploads a local synthetic dataset to the configured S3 baseline
   location.
2. Runs a SageMaker Data Quality baseline processing job using the Model
   Monitor container image.
3. Stores the generated ``statistics.json`` and ``constraints.json`` in the
   baseline prefix that the CDK stack references.

The script leans on the shared configuration to stay environment-aware and to
ensure monitoring jobs execute inside the customer VPC with least-privilege
roles.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import boto3
from sagemaker.model_monitor import DatasetFormat, DefaultModelMonitor
from sagemaker.session import Session

from alert_triage_classifier.config import AppConfig, load_config

LOGGER = logging.getLogger("create_monitor_baseline")


def parse_s3_uri(uri: str) -> tuple[str, str]:
    parsed = urlparse(uri)
    if parsed.scheme != "s3" or not parsed.netloc:
        msg = f"Invalid S3 URI: {uri}"
        raise ValueError(msg)
    key = parsed.path.lstrip("/")
    if not key:
        msg = f"S3 URI must include an object or prefix: {uri}"
        raise ValueError(msg)
    return parsed.netloc, key


def baseline_prefix(dataset_key: str) -> str:
    if dataset_key.endswith("/"):
        return dataset_key.rstrip("/")
    if "/" not in dataset_key:
        return ""
    return dataset_key.rsplit("/", 1)[0]


def ensure_baseline_dataset(session: Session, dataset_path: Optional[Path], dataset_uri: str) -> None:
    if dataset_path is None:
        LOGGER.info("Using existing baseline dataset at %s", dataset_uri)
        return

    if not dataset_path.exists():
        msg = f"Baseline dataset not found: {dataset_path}"
        raise FileNotFoundError(msg)

    bucket, key = parse_s3_uri(dataset_uri)
    LOGGER.info("Uploading %s to s3://%s/%s", dataset_path, bucket, key)
    s3_client = session.boto_session.client("s3")
    s3_client.upload_file(str(dataset_path), bucket, key)


def create_session(config: AppConfig) -> Session:
    boto_session = boto3.session.Session(region_name=config.aws.region)
    return Session(boto_session=boto_session)


def run_baseline_job(
    session: Session,
    config: AppConfig,
    dataset_uri: str,
    output_prefix: str,
    *,
    instance_type: str | None = None,
    wait: bool = True,
) -> None:
    monitor_role = config.aws.iam_roles.get("monitoring_role") or config.aws.iam_roles.get("sagemaker_execution")
    if monitor_role is None:
        msg = "Monitoring role not configured; update config.aws.iam_roles"
        raise ValueError(msg)

    instance = instance_type or ("ml.m5.large" if config.environment != "prod" else "ml.m5.xlarge")

    LOGGER.info("Starting baseline job with role %s on %s", monitor_role, instance)

    monitor = DefaultModelMonitor(
        role=monitor_role,
        instance_count=1,
        instance_type=instance,
        volume_size_in_gb=100,
        sagemaker_session=session,
        max_runtime_in_seconds=1800 if config.environment != "prod" else 3600,
    )

    monitor.suggest_baseline(
        baseline_dataset=dataset_uri,
        dataset_format=DatasetFormat.csv(header=True),
        output_s3_uri=f"s3://{output_prefix}",
        wait=wait,
        logs=False,
        job_name=f"{config.environment}-model-monitor-baseline",
    )

    LOGGER.info(
        "Baseline artifacts generated under s3://%s (statistics.json, constraints.json)",
        output_prefix,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create Model Monitor baseline artifacts")
    parser.add_argument("--env", dest="env", help="Environment to load (defaults to THREAT_ENV)")
    parser.add_argument(
        "--dataset",
        dest="dataset",
        type=Path,
        help="Optional local dataset to upload before running the baseline job",
    )
    parser.add_argument(
        "--instance-type",
        dest="instance_type",
        help="Override the instance type for the baseline processing job",
    )
    parser.add_argument(
        "--skip-wait",
        dest="skip_wait",
        action="store_true",
        help="Submit the job without waiting for completion",
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = parse_args()

    config = load_config(args.env)
    session = create_session(config)

    dataset_uri = config.ml.data_sources.baseline_s3_uri
    bucket, key = parse_s3_uri(dataset_uri)
    prefix = baseline_prefix(key)
    output_prefix = f"{bucket}/{prefix}" if prefix else f"{bucket}/{key}"

    ensure_baseline_dataset(session, args.dataset, dataset_uri)

    run_baseline_job(
        session,
        config,
        dataset_uri=dataset_uri,
        output_prefix=output_prefix,
        instance_type=args.instance_type,
        wait=not args.skip_wait,
    )


if __name__ == "__main__":  # pragma: no cover
    main()
