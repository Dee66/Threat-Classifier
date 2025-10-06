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
    def _import_bucket(logical_id: str, bucket_name: str) -> s3.IBucket:
        if bucket_name:
            return s3.Bucket.from_bucket_name(stack, logical_id, bucket_name)
        return s3.Bucket(
            stack,
            f"{logical_id}Placeholder",
            versioned=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            encryption=s3.BucketEncryption.S3_MANAGED,
            intelligent_tiering_configs=[
                s3.IntelligentTieringConfiguration(
                    name="CostOptimized",
                    archive_access_tier_time=cdk.Duration.days(90),
                    deep_archive_access_tier_time=cdk.Duration.days(180),
                )
            ],
        )

    data_bucket = _import_bucket("RawDataBucket", context.storage.data_bucket)
    artifact_bucket = _import_bucket("ModelArtifactsBucket", context.storage.model_artifacts_bucket)
    logs_bucket = _import_bucket("ObservabilityBucket", context.storage.logs_bucket)

    retention_days = 30 if context.environment != "prod" else 90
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
                id="ExpireCaptureData",
                enabled=True,
                expiration=cdk.Duration.days(retention_days),
            )
        ],
        removal_policy=cdk.RemovalPolicy.RETAIN,
        auto_delete_objects=False,
    )

    status.signal("S3", "Storage resources provisioned")
    return StorageResources(
        data_bucket=data_bucket,
        artifact_bucket=artifact_bucket,
        logs_bucket=logs_bucket,
        data_capture_bucket=data_capture_bucket,
    )
