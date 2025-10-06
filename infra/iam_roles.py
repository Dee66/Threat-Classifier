"""IAM role wiring for SageMaker."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable

from aws_cdk import Stack
from aws_cdk import aws_iam as iam
from aws_cdk import aws_sns as sns

from .context import StackContext, StatusEmitter
from .storage_resources import StorageResources

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IamResources:
    execution_role: iam.IRole
    monitoring_role: iam.IRole | None


def provision_iam_roles(
    stack: Stack,
    context: StackContext,
    status: StatusEmitter,
    storage: StorageResources,
    kms_alias_arn: str,
    sns_topics: Iterable[sns.ITopic],
) -> IamResources:
    execution_role = _resolve_execution_role(stack, context)
    _attach_execution_policies(execution_role, storage, kms_alias_arn, sns_topics)

    monitoring_role_arn = context.aws.iam_roles.get("monitoring_role")
    monitoring_role: iam.IRole | None
    if monitoring_role_arn:
        monitoring_role = iam.Role.from_role_arn(
            stack,
            "AlertClassifierMonitoringRole",
            monitoring_role_arn,
            mutable=False,
        )
    else:
        monitoring_role = None
        logger.warning("Monitoring role ARN missing; Model Monitor jobs will require manual provisioning")

    status.signal("IAM", "IAM roles configured")
    return IamResources(execution_role=execution_role, monitoring_role=monitoring_role)


def _resolve_execution_role(stack: Stack, context: StackContext) -> iam.IRole:
    role_arn = context.aws.iam_roles.get("sagemaker_execution")
    if role_arn:
        role = iam.Role.from_role_arn(
            stack,
            "AlertClassifierExecutionRole",
            role_arn,
            mutable=True,
        )
        logger.debug("Using existing SageMaker execution role %s", role_arn)
        return role

    logger.warning("SageMaker execution role not defined; creating placeholder role")
    return iam.Role(
        stack,
        "AlertClassifierExecutionRolePlaceholder",
        assumed_by=iam.ServicePrincipal("sagemaker.amazonaws.com"),
        description="Placeholder role for local synth; replace with managed IAM role in production.",
    )


def _attach_execution_policies(
    role: iam.IRole,
    storage: StorageResources,
    kms_alias_arn: str,
    sns_topics: Iterable[sns.ITopic],
) -> None:
    role.add_to_principal_policy(
        iam.PolicyStatement(
            sid="AllowModelLifecycle",
            actions=[
                "sagemaker:CreateModel",
                "sagemaker:CreateEndpoint",
                "sagemaker:CreateEndpointConfig",
                "sagemaker:UpdateEndpoint",
                "sagemaker:DeleteEndpoint",
                "sagemaker:Describe*",
            ],
            resources=["*"],  # NOTE: Scope to stack-created resources using config identifiers.
        )
    )

    bucket_arns = {
        storage.data_bucket.bucket_arn,
        f"{storage.data_bucket.bucket_arn}/*",
        storage.artifact_bucket.bucket_arn,
        f"{storage.artifact_bucket.bucket_arn}/*",
        storage.data_capture_bucket.bucket_arn,
        f"{storage.data_capture_bucket.bucket_arn}/*",
    }
    role.add_to_principal_policy(
        iam.PolicyStatement(
            sid="AllowModelArtifactsS3",
            actions=["s3:GetObject", "s3:PutObject", "s3:ListBucket"],
            resources=sorted(bucket_arns),
        )
    )

    role.add_to_principal_policy(
        iam.PolicyStatement(
            sid="AllowKmsAccess",
            actions=["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey*", "kms:DescribeKey"],
            resources=[kms_alias_arn],
        )
    )

    topics = [topic.topic_arn for topic in sns_topics]
    if topics:
        role.add_to_principal_policy(
            iam.PolicyStatement(
                sid="AllowSnsNotifications",
                actions=["sns:Publish"],
                resources=topics,
            )
        )
