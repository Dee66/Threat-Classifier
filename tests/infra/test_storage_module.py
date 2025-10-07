from __future__ import annotations

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Environment, aws_kms as kms
from aws_cdk.assertions import Match, Template

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alert_triage_classifier.config import clear_config_cache, load_config
from infra.context import StackContext, StatusEmitter
from infra.storage_resources import provision_storage


def _build_stack(environment: str) -> tuple[cdk.Stack, StackContext, StatusEmitter]:
    clear_config_cache()
    config = load_config(environment)
    app = cdk.App()
    stack = cdk.Stack(app, f"StorageTest-{environment}", env=Environment(account=config.aws.account_id, region=config.aws.region))
    context = StackContext(app_config=config)
    status = StatusEmitter(stack)
    return stack, context, status


def test_provision_storage_creates_encrypted_data_capture_bucket():
    stack, context, status = _build_stack("dev")
    storage_kms_key = kms.Key.from_key_arn(stack, "StorageKey", context.storage.kms_key_id)

    resources = provision_storage(stack, context, status, storage_kms_key)

    template = Template.from_stack(stack)
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "LifecycleConfiguration": {
                "Rules": [
                    Match.object_like(
                        {
                            "ExpirationInDays": 90,  # Updated to match governance policy
                            "Status": "Enabled",
                            "Id": "DataCaptureGovernanceRetention",
                        }
                    ),
                    Match.object_like(
                        {
                            "Status": "Enabled", 
                            "Id": "DataCaptureVersionCleanup",
                        }
                    )
                ]
            },
            "BucketEncryption": Match.object_like(
                {
                    "ServerSideEncryptionConfiguration": [
                        Match.object_like(
                            {
                                "ServerSideEncryptionByDefault": Match.object_like(
                                    {
                                        "SSEAlgorithm": "aws:kms",
                                    }
                                )
                            }
                        )
                    ]
                }
            ),
            "VersioningConfiguration": {"Status": "Enabled"},
            "IntelligentTieringConfigurations": Match.any_value(),  # Allow intelligent tiering
        },
    )

    assert resources.data_capture_bucket.encryption_key is not None
    assert resources.data_capture_bucket.encryption_key.key_arn == storage_kms_key.key_arn

    clear_config_cache()
