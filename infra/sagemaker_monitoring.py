"""SageMaker Model Monitor resources."""

from __future__ import annotations

from dataclasses import dataclass

from aws_cdk import Stack
from aws_cdk import aws_sagemaker as sagemaker
from sagemaker import image_uris

from .context import StackContext, StatusEmitter
from .iam_roles import IamResources
from .sagemaker_endpoint import SageMakerEndpointResources
from .networking import NetworkingResources
from .storage_resources import StorageResources


@dataclass(frozen=True)
class ModelMonitoringResources:
    schedule: sagemaker.CfnMonitoringSchedule


def configure_model_monitoring(
    stack: Stack,
    context: StackContext,
    status: StatusEmitter,
    networking: NetworkingResources,
    storage: StorageResources,
    iam_resources: IamResources,
    endpoint_resources: SageMakerEndpointResources,
) -> ModelMonitoringResources:
    monitor_image = image_uris.retrieve(framework="model-monitor", region=context.aws.region)
    baseline_uri = context.ml.data_sources.baseline_s3_uri.rstrip("/")

    subnet_ids = [subnet.subnet_id for subnet in networking.private_subnets]
    security_group_ids = [sg.security_group_id for sg in networking.security_groups]

    monitoring_outputs = sagemaker.CfnMonitoringSchedule.MonitoringOutputConfigProperty(
        monitoring_outputs=[
            sagemaker.CfnMonitoringSchedule.MonitoringOutputProperty(
                s3_output=sagemaker.CfnMonitoringSchedule.S3OutputProperty(
                    local_path="/opt/ml/processing/output",
                    s3_uri=f"s3://{storage.data_capture_bucket.bucket_name}/monitoring/{context.environment}",
                    s3_upload_mode="Continuous",
                )
            )
        ],
        kms_key_id=context.storage.kms_key_id,
    )

    monitoring_inputs = [
        sagemaker.CfnMonitoringSchedule.MonitoringInputProperty(
            endpoint_input=sagemaker.CfnMonitoringSchedule.EndpointInputProperty(
                endpoint_name=context.ml.inference.endpoint_name,
                local_path="/opt/ml/processing/input/endpoint",
                s3_data_distribution_type="FullyReplicated",
                s3_input_mode="File",
            )
        )
    ]

    baseline_config = sagemaker.CfnMonitoringSchedule.BaselineConfigProperty(
        statistics_resource=sagemaker.CfnMonitoringSchedule.StatisticsResourceProperty(
            s3_uri=f"{baseline_uri}/statistics.json",
        ),
        constraints_resource=sagemaker.CfnMonitoringSchedule.ConstraintsResourceProperty(
            s3_uri=f"{baseline_uri}/constraints.json",
        ),
    )

    monitoring_schedule = sagemaker.CfnMonitoringSchedule(
        stack,
        "AlertClassifierMonitoringSchedule",
        monitoring_schedule_name=context.monitoring.model_monitor_schedule,
        monitoring_schedule_config=sagemaker.CfnMonitoringSchedule.MonitoringScheduleConfigProperty(
            monitoring_job_definition=sagemaker.CfnMonitoringSchedule.MonitoringJobDefinitionProperty(
                baseline_config=baseline_config,
                monitoring_app_specification=sagemaker.CfnMonitoringSchedule.MonitoringAppSpecificationProperty(
                    image_uri=monitor_image,
                    container_arguments=["--enable-cloudwatch-metrics"],
                ),
                monitoring_inputs=monitoring_inputs,
                monitoring_output_config=monitoring_outputs,
                monitoring_resources=_monitor_cluster_config(context),
                network_config=sagemaker.CfnMonitoringSchedule.NetworkConfigProperty(
                    enable_network_isolation=True,
                    enable_inter_container_traffic_encryption=True,
                    vpc_config=sagemaker.CfnMonitoringSchedule.VpcConfigProperty(
                        security_group_ids=security_group_ids,
                        subnets=subnet_ids,
                    ),
                ),
                role_arn=iam_resources.monitoring_role.role_arn
                if iam_resources.monitoring_role
                else iam_resources.execution_role.role_arn,
                stopping_condition=sagemaker.CfnMonitoringSchedule.StoppingConditionProperty(
                    max_runtime_in_seconds=1800 if context.environment != "prod" else 3600,
                ),
                environment={
                    "baseline_s3_uri": context.ml.data_sources.baseline_s3_uri,
                    "capture_s3_uri": f"s3://{storage.data_capture_bucket.bucket_name}/data-capture/{context.environment}/{context.ml.inference.endpoint_name}",
                },
            ),
            schedule_config=sagemaker.CfnMonitoringSchedule.ScheduleConfigProperty(
                schedule_expression=_monitor_schedule_expression(context),
            ),
            monitoring_type="DataQuality",
        ),
    )

    monitoring_schedule.add_dependency(endpoint_resources.endpoint)
    status.signal("MODEL_MONITOR", "Model Monitor schedule configured")
    return ModelMonitoringResources(schedule=monitoring_schedule)


def _monitor_schedule_expression(context: StackContext) -> str:
    return "cron(0 */12 * * ? *)" if context.environment != "prod" else "cron(0 */2 * * ? *)"


def _monitor_cluster_config(
    context: StackContext,
) -> sagemaker.CfnMonitoringSchedule.MonitoringResourcesProperty:
    instance_type = "ml.m5.large" if context.environment != "prod" else "ml.m5.xlarge"
    instance_count = 1 if context.environment != "prod" else 2
    return sagemaker.CfnMonitoringSchedule.MonitoringResourcesProperty(
        cluster_config=sagemaker.CfnMonitoringSchedule.ClusterConfigProperty(
            instance_count=instance_count,
            instance_type=instance_type,
            volume_size_in_gb=50,
        )
    )
