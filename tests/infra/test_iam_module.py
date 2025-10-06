from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import Environment, aws_kms as kms

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alert_triage_classifier.config import clear_config_cache, load_config
from infra.context import StackContext, StatusEmitter
from infra import iam_roles
from infra.iam_roles import IamResources, provision_iam_roles
from infra.storage_resources import provision_storage


@pytest.fixture(scope="function")
def context_and_storage():
    clear_config_cache()
    config = load_config("dev")
    app = cdk.App()
    stack = cdk.Stack(app, "IamTest", env=Environment(account=config.aws.account_id, region=config.aws.region))
    context = StackContext(app_config=config)
    status = StatusEmitter(stack)
    storage_kms_key = kms.Key.from_key_arn(stack, "StorageKey", context.storage.kms_key_id)
    storage_resources = provision_storage(stack, context, status, storage_kms_key)
    yield stack, context, status, storage_resources
    clear_config_cache()


def test_provision_iam_roles_attaches_expected_policies(monkeypatch, context_and_storage):
    stack, context, status, storage_resources = context_and_storage

    execution_role = MagicMock()
    execution_role.role_arn = context.aws.iam_roles["sagemaker_execution"]
    monitoring_role = MagicMock()
    monitoring_role.role_arn = context.aws.iam_roles["monitoring_role"]

    def _from_role_arn(cls, scope, identifier, role_arn, *, mutable=False):
        if "Monitoring" in identifier:
            return monitoring_role
        return execution_role

    monkeypatch.setattr(iam_roles.iam.Role, "from_role_arn", classmethod(_from_role_arn))

    topics = [SimpleNamespace(topic_arn=arn) for arn in context.monitoring.sns_topics.values()]
    kms_alias_arn = f"arn:aws:kms:{context.aws.region}:{context.aws.account_id}:{context.aws.kms_key_alias}"

    resources: IamResources = provision_iam_roles(
        stack,
        context,
        status,
        storage=storage_resources,
        kms_alias_arn=kms_alias_arn,
        sns_topics=topics,
    )

    statements = [call.args[0] for call in execution_role.add_to_principal_policy.call_args_list]
    assert len(statements) == 4

    lifecycle_statement = next(stmt for stmt in statements if "sagemaker:CreateModel" in stmt.actions)
    assert {"sagemaker:CreateModel", "sagemaker:UpdateEndpoint"}.issubset(set(lifecycle_statement.actions))

    s3_statement = next(stmt for stmt in statements if set(stmt.actions) == {"s3:GetObject", "s3:PutObject", "s3:ListBucket"})
    for bucket in [
        storage_resources.data_bucket,
        storage_resources.artifact_bucket,
        storage_resources.data_capture_bucket,
    ]:
        assert bucket.bucket_arn in s3_statement.resources
        assert f"{bucket.bucket_arn}/*" in s3_statement.resources

    kms_statement = next(stmt for stmt in statements if "kms:Encrypt" in stmt.actions)
    assert kms_alias_arn in kms_statement.resources

    sns_statement = next(stmt for stmt in statements if "sns:Publish" in stmt.actions)
    for topic in topics:
        assert topic.topic_arn in sns_statement.resources

    assert resources.execution_role is execution_role
    assert resources.monitoring_role is monitoring_role
