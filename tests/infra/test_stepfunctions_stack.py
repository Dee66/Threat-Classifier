"""Assertions for the Step Functions orchestration stack."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import aws_cdk as cdk
import pytest
from aws_cdk import Environment
from aws_cdk.assertions import Template

from alert_triage_classifier.config import CONFIG_ENV_VAR, clear_config_cache, load_config
from infra import StepFunctionsStack

_DEV_ENV: Final[str] = "dev"


def _synth_stack(environment: str) -> Template:
    clear_config_cache()
    os.environ[CONFIG_ENV_VAR] = environment
    app = cdk.App()
    config = load_config()
    stack_env = Environment(account=config.aws.account_id, region=config.aws.region)
    stack = StepFunctionsStack(app, f"TestStepFunctions-{environment}", app_config=config, env=stack_env)
    return Template.from_stack(stack)


@pytest.fixture(autouse=True)
def _reset_config_env():
    original = os.environ.get(CONFIG_ENV_VAR)
    try:
        yield
    finally:
        if original is None:
            os.environ.pop(CONFIG_ENV_VAR, None)
        else:
            os.environ[CONFIG_ENV_VAR] = original
        clear_config_cache()


def test_state_machine_configures_logging_and_tracing():
    template = _synth_stack(_DEV_ENV)
    resources = template.find_resources("AWS::StepFunctions::StateMachine")
    assert resources, "State machine should be synthesized"
    state_machine = next(iter(resources.values()))["Properties"]

    assert state_machine["StateMachineName"] == "threat-dev-inference-stepfn"
    logging_config = state_machine.get("LoggingConfiguration", {})
    assert logging_config.get("Level") == "ALL"
    assert logging_config.get("IncludeExecutionData") is False
    assert logging_config.get("Destinations"), "Logging destinations must be configured"

    tracing = state_machine.get("TracingConfiguration", {})
    assert tracing.get("Enabled") is True

    tags = {tag["Key"]: tag["Value"] for tag in state_machine.get("Tags", [])}
    assert tags.get("Env") == _DEV_ENV
    assert tags.get("App") == "ThreatClassifier"


def test_execution_role_scopes_permissions_to_endpoint():
    template = _synth_stack(_DEV_ENV)
    policies = template.find_resources("AWS::IAM::Policy")
    statements: list[dict] = []
    for policy in policies.values():
        statements.extend(policy["Properties"]["PolicyDocument"]["Statement"])

    def _has_action(statement: dict, action: str) -> bool:
        actions = statement.get("Action", [])
        if isinstance(actions, str):
            return actions == action
        return action in actions

    def _resource_strings(value: object) -> list[str]:
        if isinstance(value, list):
            return [str(item) for item in value]
        if value is None:
            return []
        return [str(value)]

    invoke_statement = next((stmt for stmt in statements if _has_action(stmt, "sagemaker:InvokeEndpointAsync")), None)
    assert invoke_statement is not None
    invoke_resources = _resource_strings(invoke_statement.get("Resource"))
    assert any("endpoint/threat-dev-endpoint" in resource for resource in invoke_resources)

    s3_statement = next((stmt for stmt in statements if _has_action(stmt, "s3:GetObject")), None)
    assert s3_statement is not None
    s3_resources = _resource_strings(s3_statement.get("Resource"))
    assert any("threat-dev-observability" in resource for resource in s3_resources)

    sqs_statement = next((stmt for stmt in statements if _has_action(stmt, "sqs:SendMessage")), None)
    assert sqs_statement is not None


def test_vpc_endpoints_and_queues_created():
    template = _synth_stack(_DEV_ENV)
    vpce_resources = template.find_resources("AWS::EC2::VPCEndpoint")
    assert len(vpce_resources) >= 4

    queue_resources = template.find_resources("AWS::SQS::Queue")
    assert len(queue_resources) == 2
    for queue in queue_resources.values():
        props = queue["Properties"]
        assert props.get("SqsManagedSseEnabled", True), "Queues must enforce encryption"
        assert props.get("VisibilityTimeout") >= 120