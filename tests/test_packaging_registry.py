from __future__ import annotations

import json

import boto3  # type: ignore[import-not-found]
import pytest
from botocore.stub import Stubber  # type: ignore[import-not-found]

from alert_triage_classifier.config import load_config
from alert_triage_classifier.packaging import registry as registry_module
from alert_triage_classifier.packaging.registry import register_model_package


@pytest.mark.parametrize("metadata", [None, {"version": "1.2.3"}])
def test_register_model_package_sends_expected_request(metadata):
    config = load_config(env="dev")
    session = boto3.session.Session(region_name=config.aws.region)
    client = session.client("sagemaker")
    stubber = Stubber(client)

    model_data_url = "s3://threat-dev-model-artifacts/models/dev/model.tar.gz"
    tags = registry_module._tag_list(config)  # noqa: SLF001 - inspected for verification

    container_env = {"THREAT_ENV": config.environment}
    if metadata:
        container_env["MODEL_METADATA"] = json.dumps(metadata, default=str)

    expected_params = {
        "ModelPackageGroupName": config.model_registry.package_group_name,
        "ModelApprovalStatus": config.model_registry.approval_status,
        "InferenceSpecification": {
            "Containers": [
                {
                    "Image": config.ml.inference.container_image_uri,
                    "ModelDataUrl": model_data_url,
                    "Environment": container_env,
                }
            ],
            "SupportedContentTypes": ["application/json"],
            "SupportedResponseMIMETypes": ["application/json"],
        },
        "ModelPackageDescription": config.model_registry.description,
        "Tags": tags,
    }

    stubber.add_response(
        "create_model_package",
        service_response={"ModelPackageArn": "arn:aws:sagemaker:us-west-2:111122223333:model-package/test"},
        expected_params=expected_params,
    )

    with stubber:
        arn = register_model_package(
            sm_client=client,
            config=config,
            model_data_url=model_data_url,
            metadata=metadata,
        )

    assert arn.endswith("model-package/test")
