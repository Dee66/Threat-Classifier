"""Test CloudTrail stack for audit logging compliance."""

from __future__ import annotations

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Environment
from aws_cdk.assertions import Match, Template

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alert_triage_classifier.config import clear_config_cache, load_config
from infra.cloudtrail_stack import CloudTrailStack


def test_cloudtrail_stack_creates_audit_resources():
    """Test that CloudTrail stack creates proper audit logging resources."""
    clear_config_cache()
    config = load_config("dev")
    app = cdk.App()
    stack = CloudTrailStack(
        app, 
        "CloudTrailTest", 
        app_config=config, 
        env=Environment(account=config.aws.account_id, region=config.aws.region)
    )

    template = Template.from_stack(stack)
    
    # Verify CloudTrail is created
    template.has_resource_properties(
        "AWS::CloudTrail::Trail",
        {
            "TrailName": "threat-dev-audit-trail",
            "IncludeGlobalServiceEvents": True,
            "IsMultiRegionTrail": True,
            "EnableLogFileValidation": True,
            "S3BucketName": Match.any_value(),
            "S3KeyPrefix": "cloudtrail-logs",
            "KMSKeyId": Match.any_value(),
        },
    )

    # Verify S3 bucket for CloudTrail logs
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "BucketName": "threat-dev-cloudtrail-logs",
            "VersioningConfiguration": {"Status": "Enabled"},
            "LifecycleConfiguration": {
                "Rules": Match.array_with([
                    Match.object_like({
                        "Id": "CloudTrailGovernanceRetention",
                        "Status": "Enabled",
                        "ExpirationInDays": 90,
                    })
                ])
            },
            "IntelligentTieringConfigurations": Match.any_value(),
        },
    )

    # Verify KMS key for encryption
    template.has_resource_properties(
        "AWS::KMS::Key",
        {
            "Description": "CloudTrail encryption key for dev",
            "EnableKeyRotation": True,
        },
    )

    # Verify CloudWatch log group
    template.has_resource_properties(
        "AWS::Logs::LogGroup",
        {
            "LogGroupName": "/aws/cloudtrail/threat-dev",
            "RetentionInDays": 90,
        },
    )

    clear_config_cache()


def test_cloudtrail_config_validation():
    """Test that CloudTrail configuration is properly validated."""
    clear_config_cache()
    config = load_config("dev")
    
    # Verify CloudTrail settings are loaded
    assert config.monitoring.cloudtrail_enabled is True
    assert config.monitoring.cloudtrail_log_retention_days == 90
    assert config.monitoring.cloudtrail_include_management_events is True
    assert config.monitoring.cloudtrail_include_data_events is True
    assert config.monitoring.cloudtrail_enable_s3_data_events is True
    assert config.monitoring.cloudtrail_enable_stepfunctions_events is True
    
    clear_config_cache()


def test_cloudtrail_governance_compliance():
    """Test that CloudTrail implements proper governance controls."""
    clear_config_cache()
    config = load_config("dev")
    app = cdk.App()
    stack = CloudTrailStack(
        app, 
        "CloudTrailGovernanceTest", 
        app_config=config, 
        env=Environment(account=config.aws.account_id, region=config.aws.region)
    )

    template = Template.from_stack(stack)
    
    # Verify governance tags are applied (order independent)
    template.has_resource_properties(
        "AWS::CloudTrail::Trail",
        {
            "Tags": Match.array_with([
                Match.object_like({"Key": "Environment", "Value": "dev"}),
                Match.object_like({"Key": "Owner", "Value": "threat-ml"}),
            ])
        },
    )
    
    # Verify bucket has proper security controls
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
        },
    )

    clear_config_cache()