"""SageMaker model registry resources."""

from __future__ import annotations

from dataclasses import dataclass

import aws_cdk as cdk  # type: ignore[import-not-found]
from aws_cdk import aws_sagemaker as sagemaker  # type: ignore[import-not-found]

from .context import StackContext, StatusEmitter


@dataclass(frozen=True)
class ModelRegistryResources:
    package_group: sagemaker.CfnModelPackageGroup


def provision_model_registry(
    stack: cdk.Stack,
    context: StackContext,
    status: StatusEmitter,
) -> ModelRegistryResources:
    package_group_name = context.ml.model_package_group
    description = f"{context.application_name} model registry for {context.environment} environment"

    package_group = sagemaker.CfnModelPackageGroup(
        stack,
        "ModelPackageGroup",
        model_package_group_name=package_group_name,
        model_package_group_description=description,
        tags=[
            cdk.CfnTag(
                key=key,
                value=value,
            )
            for key, value in context.tags().items()
        ],
    )

    status.signal("MODEL_REGISTRY", "SageMaker Model Package Group provisioned")
    return ModelRegistryResources(package_group=package_group)
