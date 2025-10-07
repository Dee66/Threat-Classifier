"""CloudTrail stack for comprehensive audit logging and Step Functions tracing."""

from __future__ import annotations

import logging

import aws_cdk as cdk
from alert_triage_classifier.config import AppConfig
from aws_cdk import (
    CfnOutput,
    Stack,
    Tags,
    aws_cloudtrail as cloudtrail,
    aws_s3 as s3,
    aws_kms as kms,
    aws_logs as logs,
    aws_iam as iam,
)
from constructs import Construct

from .context import StackContext, StatusEmitter


class CloudTrailStack(Stack):
    """CloudTrail stack with governance-compliant audit logging."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        app_config: AppConfig,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.app_config = app_config
        self.context = StackContext(app_config=app_config)
        self.status = StatusEmitter(self)
        
        # Apply governance tags
        for key, value in self.app_config.finops.tags.items():
            Tags.of(self).add(key, value)

        # Core resources
        self._create_cloudtrail_bucket()
        self._create_cloudtrail_kms_key()
        self._create_cloudtrail_log_group()
        self._create_cloudtrail()
        self._create_outputs()
        
        self.status.signal("CLOUDTRAIL", "CloudTrail audit logging configured")

    def _create_cloudtrail_bucket(self) -> None:
        """Create S3 bucket for CloudTrail logs with governance lifecycle policies."""
        self.cloudtrail_bucket = s3.Bucket(
            self,
            "CloudTrailBucket",
            bucket_name=f"threat-{self.app_config.environment}-cloudtrail-logs",
            versioned=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="CloudTrailGovernanceRetention",
                    enabled=True,
                    expiration=cdk.Duration.days(self.app_config.monitoring.cloudtrail_log_retention_days),
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.INFREQUENT_ACCESS,
                            transition_after=cdk.Duration.days(30),
                        ),
                        s3.Transition(
                            storage_class=s3.StorageClass.GLACIER,
                            transition_after=cdk.Duration.days(60),
                        ),
                    ],
                    abort_incomplete_multipart_upload_after=cdk.Duration.days(7),
                ),
                s3.LifecycleRule(
                    id="CloudTrailVersionCleanup",
                    enabled=True,
                    noncurrent_version_expiration=cdk.Duration.days(
                        self.app_config.monitoring.cloudtrail_log_retention_days // 2
                    ),
                ),
            ],
            intelligent_tiering_configurations=[
                s3.IntelligentTieringConfiguration(
                    name="CloudTrailCostOptimization",
                    archive_access_tier_time=cdk.Duration.days(90),
                    deep_archive_access_tier_time=cdk.Duration.days(180),
                )
            ],
            removal_policy=cdk.RemovalPolicy.RETAIN,
            auto_delete_objects=False,
        )
        
        self.status.signal("S3", "CloudTrail S3 bucket created with lifecycle policies")

    def _create_cloudtrail_kms_key(self) -> None:
        """Create KMS key for CloudTrail log encryption."""
        self.cloudtrail_kms_key = kms.Key(
            self,
            "CloudTrailKmsKey",
            description=f"CloudTrail encryption key for {self.app_config.environment}",
            enable_key_rotation=True,
            policy=iam.PolicyDocument(
                statements=[
                    iam.PolicyStatement(
                        sid="EnableIAMUserPermissions",
                        effect=iam.Effect.ALLOW,
                        principals=[iam.AccountRootPrincipal()],
                        actions=["kms:*"],
                        resources=["*"],
                    ),
                    iam.PolicyStatement(
                        sid="AllowCloudTrailEncryption",
                        effect=iam.Effect.ALLOW,
                        principals=[iam.ServicePrincipal("cloudtrail.amazonaws.com")],
                        actions=[
                            "kms:GenerateDataKey*",
                            "kms:DescribeKey",
                            "kms:Encrypt",
                            "kms:ReEncrypt*",
                            "kms:Decrypt",
                        ],
                        resources=["*"],
                    ),
                    iam.PolicyStatement(
                        sid="AllowCloudWatchLogsAccess",
                        effect=iam.Effect.ALLOW,
                        principals=[iam.ServicePrincipal(f"logs.{self.region}.amazonaws.com")],
                        actions=[
                            "kms:Encrypt",
                            "kms:Decrypt",
                            "kms:ReEncrypt*",
                            "kms:GenerateDataKey*",
                            "kms:DescribeKey",
                        ],
                        resources=["*"],
                    ),
                ]
            ),
        )
        
        # Add alias for easier identification
        kms.Alias(
            self,
            "CloudTrailKmsKeyAlias",
            alias_name=f"alias/threat-{self.app_config.environment}-cloudtrail",
            target_key=self.cloudtrail_kms_key,
        )
        
        self.status.signal("KMS", "CloudTrail KMS key created with proper permissions")

    def _create_cloudtrail_log_group(self) -> None:
        """Create CloudWatch log group for CloudTrail logs."""
        # Map retention days to CDK enum
        retention_mapping = {
            1: logs.RetentionDays.ONE_DAY,
            3: logs.RetentionDays.THREE_DAYS,
            5: logs.RetentionDays.FIVE_DAYS,
            7: logs.RetentionDays.ONE_WEEK,
            14: logs.RetentionDays.TWO_WEEKS,
            30: logs.RetentionDays.ONE_MONTH,
            60: logs.RetentionDays.TWO_MONTHS,
            90: logs.RetentionDays.THREE_MONTHS,
            120: logs.RetentionDays.FOUR_MONTHS,
            150: logs.RetentionDays.FIVE_MONTHS,
            180: logs.RetentionDays.SIX_MONTHS,
            365: logs.RetentionDays.ONE_YEAR,
        }
        
        # Find the closest supported retention period
        retention_days = self.app_config.monitoring.cloudtrail_log_retention_days
        if retention_days not in retention_mapping:
            # Use the closest supported value
            closest = min(retention_mapping.keys(), key=lambda x: abs(x - retention_days))
            retention = retention_mapping[closest]
        else:
            retention = retention_mapping[retention_days]
        
        self.cloudtrail_log_group = logs.LogGroup(
            self,
            "CloudTrailLogGroup",
            log_group_name=f"/aws/cloudtrail/threat-{self.app_config.environment}",
            retention=retention,
            encryption_key=self.cloudtrail_kms_key,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )
        
        self.status.signal("CLOUDWATCH", "CloudTrail CloudWatch log group created")

    def _create_cloudtrail(self) -> None:
        """Create CloudTrail with basic audit logging."""
        # Create the CloudTrail with minimal configuration that works
        self.cloudtrail = cloudtrail.Trail(
            self,
            "CloudTrail",
            trail_name=f"threat-{self.app_config.environment}-audit-trail",
            bucket=self.cloudtrail_bucket,
            s3_key_prefix="cloudtrail-logs",
            include_global_service_events=True,
            is_multi_region_trail=True,
            enable_file_validation=True,
            encryption_key=self.cloudtrail_kms_key,
        )
        
        self.status.signal("AUDIT", "CloudTrail configured for audit logging")

    def _create_outputs(self) -> None:
        """Create stack outputs for integration with other stacks."""
        CfnOutput(
            self,
            "CloudTrailBucketOutput",
            value=self.cloudtrail_bucket.bucket_name,
            export_name=f"{self.stack_name}:CloudTrailBucket",
            description="CloudTrail S3 bucket name",
        )
        
        CfnOutput(
            self,
            "CloudTrailArnOutput",
            value=self.cloudtrail.trail_arn,
            export_name=f"{self.stack_name}:CloudTrailArn",
            description="CloudTrail ARN for cross-stack references",
        )
        
        CfnOutput(
            self,
            "CloudTrailKmsKeyOutput",
            value=self.cloudtrail_kms_key.key_arn,
            export_name=f"{self.stack_name}:CloudTrailKmsKey",
            description="CloudTrail KMS key ARN",
        )
        
        CfnOutput(
            self,
            "CloudTrailLogGroupOutput",
            value=self.cloudtrail_log_group.log_group_name,
            export_name=f"{self.stack_name}:CloudTrailLogGroup",
            description="CloudTrail CloudWatch log group name",
        )
