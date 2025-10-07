"""Command-line helpers wired into Poetry scripts.

These wrappers will be expanded as training, packaging, and deployment flows mature.
"""

from __future__ import annotations

import logging
import os
import json
from pathlib import Path
from typing import Any

import boto3  # type: ignore[import-not-found]
from train import TrainingConfig, run_training

from alert_triage_classifier.config import get_config
from alert_triage_classifier.packaging import (
    build_model_tarball,
    compute_artifact_sha256,
    default_output_path as packaging_default_output_path,
    register_model_package,
    resolve_source_dir as resolve_package_source_dir,
    upload_to_s3,
)

logger = logging.getLogger(__name__)


PACKAGE_UPLOAD_ENV = "THREAT_PACKAGE_UPLOAD"
PACKAGE_SOURCE_DIR_ENV = "THREAT_PACKAGE_SOURCE_DIR"
PACKAGE_OUTPUT_PATH_ENV = "THREAT_PACKAGE_OUTPUT_PATH"
PACKAGE_S3_KEY_ENV = "THREAT_PACKAGE_S3_KEY"
PACKAGE_REGISTER_ENV = "THREAT_PACKAGE_REGISTER"


def _env_flag(var_name: str, *, default: bool = False) -> bool:
    raw_value = os.getenv(var_name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _path_from_env(var_name: str) -> Path | None:
    value = os.getenv(var_name)
    if not value:
        return None
    return Path(value).expanduser().resolve()


def train() -> None:
    """Train the DistilBERT alert classifier with environment-scoped settings."""
    app_config = get_config()
    train_settings = app_config.ml.training

    training_config = TrainingConfig(
        model_id=train_settings.model_id,
        output_dir=train_settings.output_path,
        epochs=train_settings.epochs,
        learning_rate=train_settings.learning_rate,
        batch_size=train_settings.batch_size,
        tokenizer_max_length=train_settings.tokenizer_max_length,
        use_multiprocessing=train_settings.use_multiprocessing,
        metrics_path=train_settings.metrics_path_obj,
        extra_hyperparameters={
            "instance_type": train_settings.instance_type,
            "volume_size_gb": train_settings.volume_size_gb,
            "max_runtime_sec": train_settings.max_runtime_sec,
            "sagemaker_execution_role": app_config.aws.iam_roles.get("sagemaker_execution"),
            "kms_key_alias": app_config.aws.kms_key_alias,
            "offline_store_s3_uri": app_config.ml.offline_store_s3_uri,
            "data_capture_percentage": app_config.ml.inference.data_capture_percentage,
            "finops_tags": app_config.cost_tags,
        },
    )

    logger.info(
        "Invoking training pipeline for env=%s using role=%s and instance_type=%s",
        app_config.environment,
        app_config.aws.iam_roles.get("sagemaker_execution"),
        train_settings.instance_type,
    )

    run_training(training_config)


def _load_metrics(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.warning("Metrics file %s is not valid JSON; skipping attachment", path)
        return None


def package() -> None:
    """Package trained artifacts with optional encrypted upload to S3.

    The workflow is intentionally environment-driven so interview discussions can
    highlight governance, encryption, and FinOps tagging. Uploads are *opt-in*
    via :data:`THREAT_PACKAGE_UPLOAD` to prevent surprise costs during
    rehearsal runs.
    """

    app_config = get_config()

    source_override = _path_from_env(PACKAGE_SOURCE_DIR_ENV)
    output_override = _path_from_env(PACKAGE_OUTPUT_PATH_ENV)
    upload_requested = _env_flag(PACKAGE_UPLOAD_ENV, default=False)
    register_requested = _env_flag(PACKAGE_REGISTER_ENV, default=False)
    s3_key_override = os.getenv(PACKAGE_S3_KEY_ENV)

    source_dir = resolve_package_source_dir(app_config, source_override)
    output_path = output_override or packaging_default_output_path(app_config)

    logger.info(
        "Packaging artifacts for env=%s from %s into %s",
        app_config.environment,
        source_dir,
        output_path,
    )

    tarball = build_model_tarball(source_dir, output_path)
    s3_key = (s3_key_override or app_config.ml.inference.model_artifact_key).lstrip("/")

    if register_requested and not upload_requested:
        logger.info(
            "Model registry publication requested; enabling upload so the artifact is available in S3."
        )
        upload_requested = True

    model_data_url: str | None = None

    if upload_requested:
        logger.info(
            "Upload toggled via %s; pushing %s to s3://%s/%s with KMS + FinOps tags",
            PACKAGE_UPLOAD_ENV,
            tarball,
            app_config.storage.model_artifacts_bucket,
            s3_key,
        )
        upload_to_s3(tarball, config=app_config, s3_key=s3_key)
        model_data_url = f"s3://{app_config.storage.model_artifacts_bucket}/{s3_key}"
    else:
        logger.info(
            "Skipping upload to avoid unintended costs. Set %s=true to opt in.",
            PACKAGE_UPLOAD_ENV,
        )

    if register_requested:
        if not model_data_url:
            raise RuntimeError("Model registry registration requires uploading the artifact to S3")

        session = boto3.session.Session(region_name=app_config.aws.region)
        sagemaker_client = session.client("sagemaker")

        metadata: dict[str, Any] = {
            "environment": app_config.environment,
            "artifact_sha256": compute_artifact_sha256(tarball),
        }

        metrics = _load_metrics(app_config.ml.training.metrics_path_obj)
        if metrics is not None:
            metadata["metrics"] = metrics

        arn = register_model_package(
            sm_client=sagemaker_client,
            config=app_config,
            model_data_url=model_data_url,
            metadata=metadata,
        )
        logger.info("Registered model package %s", arn)


def deploy() -> None:
    """Deploy the SageMaker endpoint (placeholder)."""
    logger.info("Deployment workflow not yet implemented")
    raise NotImplementedError("Deployment workflow not yet implemented")


def teardown() -> None:
    """Tear down the SageMaker endpoint and related resources (placeholder)."""
    logger.info("Teardown workflow not yet implemented")
    raise NotImplementedError("Teardown workflow not yet implemented")
