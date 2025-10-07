"""Model registry helper utilities."""

from __future__ import annotations

import json
import logging
from typing import Any, Mapping

from botocore.client import BaseClient  # type: ignore[import-not-found]

from alert_triage_classifier.config import AppConfig

LOGGER = logging.getLogger("alert_triage_classifier.packaging.registry")


def _tag_list(config: AppConfig) -> list[dict[str, str]]:
    combined: dict[str, str] = dict(config.cost_tags)
    combined.setdefault("Environment", config.environment)
    combined.setdefault("App", "ThreatClassifier")
    return [{"Key": key, "Value": value} for key, value in sorted(combined.items())]


def register_model_package(
    *,
    sm_client: BaseClient,
    config: AppConfig,
    model_data_url: str,
    model_metrics: Mapping[str, Any] | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> str:
    """Register a model artifact within the configured SageMaker Model Package Group."""

    inference_env: dict[str, str] = {"THREAT_ENV": config.environment}
    if metadata:
        inference_env["MODEL_METADATA"] = json.dumps(metadata, default=str)

    container: dict[str, Any] = {
        "Image": config.ml.inference.container_image_uri,
        "ModelDataUrl": model_data_url,
        "Environment": inference_env,
    }

    request: dict[str, Any] = {
        "ModelPackageGroupName": config.model_registry.package_group_name,
        "ModelApprovalStatus": config.model_registry.approval_status,
        "InferenceSpecification": {
            "Containers": [container],
            "SupportedContentTypes": ["application/json"],
            "SupportedResponseMIMETypes": ["application/json"],
        },
        "Tags": _tag_list(config),
    }

    if config.model_registry.description:
        request["ModelPackageDescription"] = config.model_registry.description

    if model_metrics:
        request["ModelMetrics"] = model_metrics

    response = sm_client.create_model_package(**request)
    arn = response["ModelPackageArn"]
    LOGGER.info(
        "Registered model package %s in group %s",
        arn,
        config.model_registry.package_group_name,
    )
    return arn


__all__ = ["register_model_package"]
