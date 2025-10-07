"""Reusable helpers for packaging model artifacts with security guardrails."""

from __future__ import annotations

import hashlib
import logging
import tarfile
from pathlib import Path
from typing import Mapping
from urllib.parse import urlencode

import boto3  # type: ignore[import-not-found]

from alert_triage_classifier.config import AppConfig

LOGGER = logging.getLogger("alert_triage_classifier.packaging")
DEFAULT_TARBALL_NAME = "model.tar.gz"


def build_model_tarball(source_dir: Path, output_path: Path) -> Path:
    """Create a SageMaker-compatible ``model.tar.gz`` from ``source_dir``."""

    if not source_dir.exists():
        msg = f"Source directory not found: {source_dir}"
        raise FileNotFoundError(msg)

    if not any(source_dir.iterdir()):
        msg = f"Source directory is empty: {source_dir}"
        raise ValueError(msg)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tarfile.open(output_path, "w:gz") as archive:
        archive.add(source_dir, arcname=".")

    LOGGER.info("Packaged model artifacts into %s", output_path)
    return output_path


def _s3_extra_args(config: AppConfig, tags: Mapping[str, str]) -> dict[str, str]:
    extra: dict[str, str] = {
        "ServerSideEncryption": "aws:kms",
        "SSEKMSKeyId": config.storage.kms_key_id,
    }
    if tags:
        extra["Tagging"] = urlencode(tags)
    return extra


def upload_to_s3(artifact_path: Path, *, config: AppConfig, s3_key: str) -> None:
    """Upload the packaged artifact to the environment's model bucket."""

    if not artifact_path.exists():
        msg = f"Artifact file missing before upload: {artifact_path}"
        raise FileNotFoundError(msg)

    session = boto3.session.Session(region_name=config.aws.region)
    s3_client = session.client("s3")

    tags = {**config.cost_tags}
    LOGGER.info(
        "Uploading %s to s3://%s/%s with tags=%s",
        artifact_path,
        config.storage.model_artifacts_bucket,
        s3_key,
        tags,
    )

    s3_client.upload_file(
        str(artifact_path),
        config.storage.model_artifacts_bucket,
        s3_key,
        ExtraArgs=_s3_extra_args(config, tags),
    )


def default_output_path(config: AppConfig) -> Path:
    dist_dir = Path("dist") / config.environment
    return (dist_dir / DEFAULT_TARBALL_NAME).resolve()


def resolve_source_dir(config: AppConfig, explicit: Path | None) -> Path:
    if explicit:
        return explicit.resolve()
    return Path(config.ml.training.output_dir).resolve()


def compute_artifact_sha256(artifact_path: Path) -> str:
    """Return a SHA256 digest for the packaged artifact."""

    if not artifact_path.exists():
        msg = f"Artifact file missing before digest computation: {artifact_path}"
        raise FileNotFoundError(msg)

    digest = hashlib.sha256()
    with artifact_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()
