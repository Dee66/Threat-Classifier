"""Command-line helpers wired into Poetry scripts.

These wrappers will be expanded as training, packaging, and deployment flows mature.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from train import TrainingConfig, run_training

from alert_triage_classifier.config import get_config
from alert_triage_classifier.packaging import (
    build_model_tarball,
    default_output_path as packaging_default_output_path,
    resolve_source_dir as resolve_package_source_dir,
    upload_to_s3,
)

logger = logging.getLogger(__name__)


PACKAGE_UPLOAD_ENV = "THREAT_PACKAGE_UPLOAD"
PACKAGE_SOURCE_DIR_ENV = "THREAT_PACKAGE_SOURCE_DIR"
PACKAGE_OUTPUT_PATH_ENV = "THREAT_PACKAGE_OUTPUT_PATH"
PACKAGE_S3_KEY_ENV = "THREAT_PACKAGE_S3_KEY"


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

    if upload_requested:
        s3_key = (s3_key_override or app_config.ml.inference.model_artifact_key).lstrip("/")
        logger.info(
            "Upload toggled via %s; pushing %s to s3://%s/%s with KMS + FinOps tags",
            PACKAGE_UPLOAD_ENV,
            tarball,
            app_config.storage.model_artifacts_bucket,
            s3_key,
        )
        upload_to_s3(tarball, config=app_config, s3_key=s3_key)
    else:
        logger.info(
            "Skipping upload to avoid unintended costs. Set %s=true to opt in.",
            PACKAGE_UPLOAD_ENV,
        )


def deploy() -> None:
    """Deploy the SageMaker endpoint (placeholder)."""
    logger.info("Deployment workflow not yet implemented")
    raise NotImplementedError("Deployment workflow not yet implemented")


def teardown() -> None:
    """Tear down the SageMaker endpoint and related resources (placeholder)."""
    logger.info("Teardown workflow not yet implemented")
    raise NotImplementedError("Teardown workflow not yet implemented")
