"""Assertions for the SageMaker CDK stack.

These tests synthesise the stack for each environment to validate that
cost-aware configuration is honoured and that monitoring/FinOps controls are
present. They double as interview talking points: every assertion represents a
trade-off or guardrail we can reference.
"""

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
from infra import SageMakerStack

_DEV_ENV: Final[str] = "dev"
_PROD_ENV: Final[str] = "prod"


def _synth_stack(environment: str) -> Template:
    clear_config_cache()
    os.environ[CONFIG_ENV_VAR] = environment
    app = cdk.App()
    config = load_config()
    stack_env = Environment(account=config.aws.account_id, region=config.aws.region)
    stack = SageMakerStack(app, f"TestStack-{environment}", app_config=config, env=stack_env)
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


def test_dev_stack_enables_async_with_cost_controls():
    template = _synth_stack(_DEV_ENV)
    endpoint_cfg_resources = template.find_resources("AWS::SageMaker::EndpointConfig")
    assert endpoint_cfg_resources, "EndpointConfig resource should exist"
    endpoint_cfg = next(iter(endpoint_cfg_resources.values()))["Properties"]

    production_variant = endpoint_cfg["ProductionVariants"][0]
    assert production_variant["InstanceType"] == "ml.t3.micro"
    assert production_variant["InitialInstanceCount"] == 1

    data_capture = endpoint_cfg["DataCaptureConfig"]
    assert data_capture["InitialSamplingPercentage"] == 15

    assert "AsyncInferenceConfig" in endpoint_cfg, "Dev environment should enable async inference"


def test_prod_stack_disables_async_and_adds_monitoring_budget():
    template = _synth_stack(_PROD_ENV)

    endpoint_cfg_resources = template.find_resources("AWS::SageMaker::EndpointConfig")
    endpoint_cfg = next(iter(endpoint_cfg_resources.values()))["Properties"]
    assert "AsyncInferenceConfig" not in endpoint_cfg
    production_variant = endpoint_cfg["ProductionVariants"][0]
    assert production_variant["InstanceType"] == "ml.m5.2xlarge"
    assert production_variant["InitialInstanceCount"] == 2

    monitoring_resources = template.find_resources("AWS::SageMaker::MonitoringSchedule")
    assert monitoring_resources, "Monitoring schedule must be defined for prod"

    alarm_resources = template.find_resources("AWS::CloudWatch::Alarm")
    assert len(alarm_resources) >= 2, "Latency and 5XX alarms should be present"

    budgets_resources = template.find_resources("AWS::Budgets::Budget")
    assert budgets_resources, "FinOps budget should be configured"
    budget_props = next(iter(budgets_resources.values()))["Properties"]
    assert budget_props["Budget"]["BudgetLimit"]["Amount"] == pytest.approx(15000)


def test_stack_creates_model_package_group_with_cost_tags():
    template = _synth_stack(_DEV_ENV)
    package_groups = template.find_resources("AWS::SageMaker::ModelPackageGroup")
    assert package_groups, "Model Package Group should be defined"

    properties = next(iter(package_groups.values()))["Properties"]
    assert properties["ModelPackageGroupName"] == "threat-classifier"

    tags = {tag["Key"]: tag["Value"] for tag in properties.get("Tags", [])}
    assert tags.get("App") == "ThreatClassifier"
    assert tags.get("Env") == _DEV_ENV
