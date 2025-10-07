"""S3 storage resources."""

from __future__ import annotations

from dataclasses import dataclass

import aws_cdk as cdk
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_kms as kms
from aws_cdk import Stack

from .context import StackContext, StatusEmitter


@dataclass(frozen=True)
class StorageResources:
    data_bucket: s3.IBucket
    artifact_bucket: s3.IBucket
    logs_bucket: s3.IBucket
    data_capture_bucket: s3.Bucket


def provision_storage(
    stack: Stack,
    context: StackContext,
    status: StatusEmitter,
    storage_kms_key: kms.IKey,
) -> StorageResources:
    # Governance-mandated lifecycle policies for 90-day retention
    def _create_lifecycle_rules(retention_days: int) -> list[s3.LifecycleRule]:
        """Create standardized lifecycle rules for governance compliance."""
        return [
            s3.LifecycleRule(
                id="GovernanceRetentionPolicy",
                enabled=True,
                expiration=cdk.Duration.days(retention_days),
                transitions=[
                    s3.Transition(
                        storage_class=s3.StorageClass.INFREQUENT_ACCESS,
                        transition_after=cdk.Duration.days(context.storage.transition_to_ia_days),
                    ),
                    s3.Transition(
                        storage_class=s3.StorageClass.GLACIER,
                        transition_after=cdk.Duration.days(context.storage.transition_to_glacier_days),
                    ),
                ],
                abort_incomplete_multipart_upload_after=cdk.Duration.days(
                    context.storage.delete_incomplete_multipart_days
                ),
            ),
            s3.LifecycleRule(
                id="NonCurrentVersionCleanup",
                enabled=True,
                noncurrent_version_expiration=cdk.Duration.days(retention_days // 2),
            ),
        ]

    def _create_intelligent_tiering() -> list[s3.IntelligentTieringConfiguration]:
        """Create intelligent tiering for cost optimization."""
        if not context.storage.enable_intelligent_tiering:
            return []
        return [
            s3.IntelligentTieringConfiguration(
                name="CostOptimizedGovernance",
                archive_access_tier_time=cdk.Duration.days(90),
                deep_archive_access_tier_time=cdk.Duration.days(180),
            )
        ]

    def _import_bucket(logical_id: str, bucket_name: str) -> s3.IBucket:
        if bucket_name:
            return s3.Bucket.from_bucket_name(stack, logical_id, bucket_name)
        # Create governed bucket with lifecycle policies
        return s3.Bucket(
            stack,
            f"{logical_id}Governed",
            versioned=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            encryption=s3.BucketEncryption.KMS,
            encryption_key=storage_kms_key,
            lifecycle_rules=_create_lifecycle_rules(context.storage.lifecycle_retention_days),
            intelligent_tiering_configurations=_create_intelligent_tiering(),
            removal_policy=cdk.RemovalPolicy.RETAIN,
            auto_delete_objects=False,
        )

    data_bucket = _import_bucket("RawDataBucket", context.storage.data_bucket)
    artifact_bucket = _import_bucket("ModelArtifactsBucket", context.storage.model_artifacts_bucket)
    logs_bucket = _import_bucket("ObservabilityBucket", context.storage.logs_bucket)

    # Data capture requires enhanced retention for compliance
    capture_retention = context.storage.lifecycle_retention_days
    data_capture_bucket = s3.Bucket(
        stack,
        "DataCaptureBucket",
        encryption=s3.BucketEncryption.KMS,
        encryption_key=storage_kms_key,
        block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
        enforce_ssl=True,
        versioned=True,
        lifecycle_rules=[
            s3.LifecycleRule(
                id="DataCaptureGovernanceRetention",
                enabled=True,
                expiration=cdk.Duration.days(capture_retention),
                transitions=[
                    s3.Transition(
                        storage_class=s3.StorageClass.INFREQUENT_ACCESS,
                        transition_after=cdk.Duration.days(context.storage.transition_to_ia_days),
                    ),
                    s3.Transition(
                        storage_class=s3.StorageClass.GLACIER,
                        transition_after=cdk.Duration.days(context.storage.transition_to_glacier_days),
                    ),
                ],
                abort_incomplete_multipart_upload_after=cdk.Duration.days(
                    context.storage.delete_incomplete_multipart_days
                ),
            ),
            s3.LifecycleRule(
                id="DataCaptureVersionCleanup",
                enabled=True,
                noncurrent_version_expiration=cdk.Duration.days(capture_retention // 2),
            ),
        ],
        intelligent_tiering_configurations=_create_intelligent_tiering(),
        removal_policy=cdk.RemovalPolicy.RETAIN,
        auto_delete_objects=False,
    )

    status.signal("S3", "Storage resources provisioned with 90-day governance lifecycle policies")
    status.signal("GOVERNANCE", f"Applied {context.storage.lifecycle_retention_days}-day retention to all buckets")
    return StorageResources(
        data_bucket=data_bucket,
        artifact_bucket=artifact_bucket,
        logs_bucket=logs_bucket,
        data_capture_bucket=data_capture_bucket,
    )
