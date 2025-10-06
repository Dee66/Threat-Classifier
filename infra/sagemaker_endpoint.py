"""SageMaker model and endpoint resources."""

from __future__ import annotations

from dataclasses import dataclass

from aws_cdk import Stack
from aws_cdk import aws_sagemaker as sagemaker  # type: ignore[import-not-found]

from .context import StackContext, StatusEmitter
from .iam_roles import IamResources
from .networking import NetworkingResources
from .storage_resources import StorageResources


@dataclass(frozen=True)
class SageMakerEndpointResources:
    model: sagemaker.CfnModel
    endpoint_config: sagemaker.CfnEndpointConfig
    endpoint: sagemaker.CfnEndpoint


def provision_sagemaker_endpoint(
    stack: Stack,
    context: StackContext,
    status: StatusEmitter,
    networking: NetworkingResources,
    storage: StorageResources,
    iam_resources: IamResources,
) -> SageMakerEndpointResources:
    inference_cfg = context.ml.inference

    subnet_ids = [subnet.subnet_id for subnet in networking.private_subnets]
    security_group_ids = [sg.security_group_id for sg in networking.security_groups]

    container_env = {
        "THREAT_ENV": context.environment,
        "MODEL_METADATA_BUCKET": storage.artifact_bucket.bucket_name,
        "MODEL_ARTIFACT_KEY": inference_cfg.model_artifact_key,
        "ENABLE_ASYNC": str(inference_cfg.enable_async).lower(),
    }

    model = sagemaker.CfnModel(
        stack,
        "AlertClassifierModel",
        execution_role_arn=iam_resources.execution_role.role_arn,
        enable_network_isolation=True,
        primary_container=sagemaker.CfnModel.ContainerDefinitionProperty(
            image=inference_cfg.container_image_uri,
            model_data_url=_model_artifact_s3_uri(storage, inference_cfg.model_artifact_key),
            environment=container_env,
            mode="SingleModel",
        ),
        vpc_config=sagemaker.CfnModel.VpcConfigProperty(
            subnets=subnet_ids,
            security_group_ids=security_group_ids,
        ),
    )

    data_capture_config = _build_data_capture_config(context, storage)
    async_config = _build_async_config(context, storage)

    endpoint_config = sagemaker.CfnEndpointConfig(
        stack,
        "AlertClassifierEndpointConfig",
        production_variants=[
            sagemaker.CfnEndpointConfig.ProductionVariantProperty(
                model_name=model.attr_model_name,
                variant_name="Primary",
                initial_instance_count=inference_cfg.initial_instance_count,
                instance_type=inference_cfg.instance_type,
                initial_variant_weight=1.0,
            )
        ],
        data_capture_config=data_capture_config,
        async_inference_config=async_config,
        kms_key_id=context.storage.kms_key_id,
    )

    endpoint = sagemaker.CfnEndpoint(
        stack,
        "AlertClassifierEndpoint",
        endpoint_config_name=endpoint_config.attr_endpoint_config_name,
        endpoint_name=inference_cfg.endpoint_name,
    )
    endpoint.add_dependency(endpoint_config)
    endpoint.add_dependency(model)

    status.signal("SAGEMAKER", "Endpoint resources provisioned")
    return SageMakerEndpointResources(model=model, endpoint_config=endpoint_config, endpoint=endpoint)


def _model_artifact_s3_uri(storage: StorageResources, artifact_key: str) -> str:
    return f"s3://{storage.artifact_bucket.bucket_name}/{artifact_key}"


def _data_capture_s3_uri(context: StackContext, storage: StorageResources) -> str:
    prefix = f"data-capture/{context.environment}/{context.ml.inference.endpoint_name}"
    return f"s3://{storage.data_capture_bucket.bucket_name}/{prefix}"


def _build_data_capture_config(context: StackContext, storage: StorageResources):
    inference_cfg = context.ml.inference
    if inference_cfg.data_capture_percentage <= 0:
        return None

    return sagemaker.CfnEndpointConfig.DataCaptureConfigProperty(
        capture_options=[
            sagemaker.CfnEndpointConfig.CaptureOptionProperty(capture_mode="Input"),
            sagemaker.CfnEndpointConfig.CaptureOptionProperty(capture_mode="Output"),
        ],
        destination_s3_uri=_data_capture_s3_uri(context, storage),
        enable_capture=True,
        initial_sampling_percentage=inference_cfg.data_capture_percentage,
        kms_key_id=context.storage.kms_key_id,
        capture_content_type_header=sagemaker.CfnEndpointConfig.CaptureContentTypeHeaderProperty(
            csv_content_types=["text/csv"],
            json_content_types=["application/json"],
        ),
    )


def _build_async_config(context: StackContext, storage: StorageResources):
    inference_cfg = context.ml.inference
    if not inference_cfg.enable_async:
        return None

    async_prefix = inference_cfg.async_output_prefix
    if not async_prefix:
        return None

    async_output = f"s3://{storage.data_capture_bucket.bucket_name}/{async_prefix}"
    success_topic = next(iter(context.monitoring.sns_topics.values()), None)
    return sagemaker.CfnEndpointConfig.AsyncInferenceConfigProperty(
        output_config=sagemaker.CfnEndpointConfig.AsyncInferenceOutputConfigProperty(
            s3_output_path=async_output,
            s3_failure_path=f"{async_output}/failures",
            notification_config=sagemaker.CfnEndpointConfig.AsyncInferenceNotificationConfigProperty(
                success_topic=success_topic,
                error_topic=context.monitoring.sns_topics.get("operations"),
            ),
        ),
    )
