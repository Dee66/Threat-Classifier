from __future__ import annotations

import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk import Environment, aws_kms as kms
from aws_cdk.assertions import Template

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alert_triage_classifier.config import clear_config_cache, load_config
from infra.context import StackContext, StatusEmitter
from infra import networking, sagemaker_monitoring
from infra.iam_roles import provision_iam_roles
from infra.networking import NetworkingResources
from infra.sagemaker_endpoint import provision_sagemaker_endpoint
from infra.sagemaker_monitoring import ModelMonitoringResources, configure_model_monitoring
from infra.sns_topics import resolve_notification_topics
from infra.storage_resources import provision_storage


def _synth_monitoring_stack(environment: str, monkeypatch: pytest.MonkeyPatch) -> tuple[Template, ModelMonitoringResources, str, StackContext]:
    clear_config_cache()
    config = load_config(environment)
    app = cdk.App()
    stack = cdk.Stack(
        app,
        f"MonitoringTest-{environment}",
        env=Environment(account=config.aws.account_id, region=config.aws.region),
    )
    context = StackContext(app_config=config)
    status = StatusEmitter(stack)

    def _raise_lookup(cls, *args, **kwargs):
        raise RuntimeError("lookup disabled during unit test")

    monkeypatch.setattr(networking.ec2.Vpc, "from_lookup", classmethod(_raise_lookup))

    networking_resources: NetworkingResources = networking.provision_networking(stack, context, status)
    storage_kms_key = kms.Key.from_key_arn(stack, "StorageKey", context.storage.kms_key_id)
    storage_resources = provision_storage(stack, context, status, storage_kms_key)
    sns_topics = resolve_notification_topics(stack, context, status)

    kms_alias_arn = f"arn:aws:kms:{context.aws.region}:{context.aws.account_id}:{context.aws.kms_key_alias}"
    iam_resources = provision_iam_roles(
        stack,
        context,
        status,
        storage=storage_resources,
        kms_alias_arn=kms_alias_arn,
        sns_topics=sns_topics,
    )

    endpoint_resources = provision_sagemaker_endpoint(
        stack,
        context,
        status,
        networking=networking_resources,
        storage=storage_resources,
        iam_resources=iam_resources,
    )

    monkeypatch.setattr(sagemaker_monitoring.image_uris, "retrieve", lambda *_, **__: "123456789012.dkr.ecr.fake/model-monitor:latest")

    monitoring_resources = configure_model_monitoring(
        stack,
        context,
        status,
        networking=networking_resources,
        storage=storage_resources,
        iam_resources=iam_resources,
        endpoint_resources=endpoint_resources,
    )

    template = Template.from_stack(stack)
    return template, monitoring_resources, storage_resources.data_capture_bucket.bucket_name, context


def test_configure_model_monitoring_dev_schedule(monkeypatch):
    template, monitoring_resources, _, context = _synth_monitoring_stack("dev", monkeypatch)

    resources = template.find_resources("AWS::SageMaker::MonitoringSchedule")
    assert resources, "MonitoringSchedule resource should exist"
    properties = next(iter(resources.values()))["Properties"]

    schedule_expression = properties["MonitoringScheduleConfig"]["ScheduleConfig"]["ScheduleExpression"]
    assert schedule_expression == "cron(0 */12 * * ? *)"

    job_definition = properties["MonitoringScheduleConfig"]["MonitoringJobDefinition"]
    cluster_config = job_definition["MonitoringResources"]["ClusterConfig"]
    assert cluster_config["InstanceType"] == "ml.m5.large"
    assert cluster_config["InstanceCount"] == 1

    network_config = job_definition["NetworkConfig"]
    vpc_config = network_config["VpcConfig"]
    assert set(vpc_config["SecurityGroupIds"]) == {
        *context.networking.security_group_ids,
    }
    assert set(vpc_config["Subnets"]) == {
        *context.networking.private_subnet_ids,
    }
    assert network_config["EnableInterContainerTrafficEncryption"] is True
    assert network_config["EnableNetworkIsolation"] is True

    s3_output = job_definition["MonitoringOutputConfig"]["MonitoringOutputs"][0]["S3Output"]
    join_expression = s3_output["S3Uri"]["Fn::Join"]
    assert join_expression[0] == ""
    join_parts = join_expression[1]
    assert join_parts[-1] == f"/monitoring/{context.environment}"

    environment = job_definition["Environment"]
    assert environment["baseline_s3_uri"] == context.ml.data_sources.baseline_s3_uri
    capture_join = environment["capture_s3_uri"]["Fn::Join"]
    assert capture_join[0] == ""
    capture_parts = capture_join[1]
    assert capture_parts[-1] == (
        f"/data-capture/{context.environment}/{context.ml.inference.endpoint_name}"
    )

    assert monitoring_resources.schedule is not None

    clear_config_cache()


def test_configure_model_monitoring_prod_scaling(monkeypatch):
    template, _, _, context = _synth_monitoring_stack("prod", monkeypatch)

    resources = template.find_resources("AWS::SageMaker::MonitoringSchedule")
    properties = next(iter(resources.values()))["Properties"]

    schedule_expression = properties["MonitoringScheduleConfig"]["ScheduleConfig"]["ScheduleExpression"]
    assert schedule_expression == "cron(0 */2 * * ? *)"

    job_definition = properties["MonitoringScheduleConfig"]["MonitoringJobDefinition"]
    cluster_config = job_definition["MonitoringResources"]["ClusterConfig"]
    assert cluster_config["InstanceType"] == "ml.m5.xlarge"
    assert cluster_config["InstanceCount"] == 2

    network_config = job_definition["NetworkConfig"]
    vpc_config = network_config["VpcConfig"]
    assert set(vpc_config["SecurityGroupIds"]) == {
        *context.networking.security_group_ids,
    }
    assert set(vpc_config["Subnets"]) == {
        *context.networking.private_subnet_ids,
    }
    assert network_config["EnableInterContainerTrafficEncryption"] is True
    assert network_config["EnableNetworkIsolation"] is True

    environment = job_definition["Environment"]
    assert environment["baseline_s3_uri"].endswith("baseline/alerts.csv")
    capture_join = environment["capture_s3_uri"]["Fn::Join"]
    assert capture_join[0] == ""
    capture_parts = capture_join[1]
    assert capture_parts[-1] == (
        f"/data-capture/{context.environment}/{context.ml.inference.endpoint_name}"
    )

    clear_config_cache()
