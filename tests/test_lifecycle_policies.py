"""Test S3 lifecycle policies for governance compliance."""

from __future__ import annotations

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Environment, aws_kms as kms
from aws_cdk.assertions import Match, Template

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alert_triage_classifier.config import clear_config_cache, load_config
from infra.context import StackContext, StatusEmitter
from infra.storage_resources import provision_storage


def test_lifecycle_policies_enforce_90_day_retention():
    """Test that all S3 buckets have 90-day retention governance policies."""
    clear_config_cache()
    config = load_config("dev")
    app = cdk.App()
    stack = cdk.Stack(app, "LifecyclePolicyTest", env=Environment(account=config.aws.account_id, region=config.aws.region))
    context = StackContext(app_config=config)
    status = StatusEmitter(stack)
    storage_kms_key = kms.Key.from_key_arn(stack, "StorageKey", context.storage.kms_key_id)

    provision_storage(stack, context, status, storage_kms_key)

    template = Template.from_stack(stack)
    
    # Verify governance lifecycle policies are applied
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "LifecycleConfiguration": {
                "Rules": Match.array_with([
                    Match.object_like({
                        "Id": "DataCaptureGovernanceRetention",
                        "Status": "Enabled",
                        "ExpirationInDays": 90,
                    }),
                ])
            },
            "IntelligentTieringConfigurations": Match.any_value(),
        },
    )

    clear_config_cache()


def test_lifecycle_config_validates_retention_days():
    """Test that lifecycle retention configuration is properly validated."""
    clear_config_cache()
    config = load_config("dev")
    
    # Verify governance settings are loaded
    assert config.storage.lifecycle_retention_days == 90
    assert config.storage.enable_intelligent_tiering is True
    assert config.storage.transition_to_ia_days == 30
    assert config.storage.transition_to_glacier_days == 60
    assert config.storage.delete_incomplete_multipart_days == 7
    
    clear_config_cache()


def test_prod_has_same_retention_as_dev():
    """Test that prod environment has consistent governance policies."""
    clear_config_cache()
    dev_config = load_config("dev")
    prod_config = load_config("prod")
    
    # Governance policies should be consistent across environments
    assert dev_config.storage.lifecycle_retention_days == prod_config.storage.lifecycle_retention_days
    assert dev_config.storage.enable_intelligent_tiering == prod_config.storage.enable_intelligent_tiering
    assert dev_config.storage.transition_to_ia_days == prod_config.storage.transition_to_ia_days
    assert dev_config.storage.transition_to_glacier_days == prod_config.storage.transition_to_glacier_days
    
    clear_config_cache()