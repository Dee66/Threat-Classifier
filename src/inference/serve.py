"""SageMaker-compatible entry points that bridge to the local inference handler.

This module aims to keep the deployment story interview-ready by mirroring the
SageMaker PyTorch/XGBoost serving contract while honouring our security and
FinOps guardrails:

* Model artefacts are only resolved from VPC-scoped storage paths passed into
  ``model_fn`` – no public downloads.
* Environment variables are set explicitly so CDK/Proton templates can inject
  encrypted S3 locations and rotate them without code changes.
* Responses stay aligned with the structured schema used for monitoring and
  rollback automation.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from .handler import load_model, predict
from .schema import InferenceRequest, InferenceResponse

logger = logging.getLogger(__name__)

SUPPORTED_CONTENT_TYPES = {"application/json"}
SUPPORTED_ACCEPT_TYPES = {"application/json"}


def _ensure_environment_model_dir(model_dir: str) -> None:
    os.environ.setdefault("MODEL_DIR", model_dir)
    os.environ["ALERT_CLASSIFIER_MODEL_DIR"] = model_dir


def model_fn(model_dir: str) -> Any:
    """Load the persisted pipeline from the SageMaker model directory."""

    logger.info("model_fn invoked", extra={"model_dir": model_dir})
    _ensure_environment_model_dir(model_dir)
    return load_model()


def input_fn(input_data: Any, content_type: str) -> InferenceRequest:
    """Deserialize the incoming payload into an ``InferenceRequest``."""

    if content_type not in SUPPORTED_CONTENT_TYPES:
        msg = f"Unsupported content type: {content_type}"
        raise ValueError(msg)

    if isinstance(input_data, (bytes, bytearray)):
        payload = json.loads(input_data.decode("utf-8"))
    elif isinstance(input_data, str):
        payload = json.loads(input_data)
    elif isinstance(input_data, dict):
        payload = input_data
    else:
        msg = f"Unsupported input type: {type(input_data).__name__}"
        raise TypeError(msg)

    request = InferenceRequest.model_validate(payload)
    logger.debug("Deserialized request", extra={"request_id": request.request_id})
    return request


def predict_fn(input_object: InferenceRequest, model: Any) -> InferenceResponse:
    """Run inference using the cached scikit-learn pipeline."""

    if not isinstance(input_object, InferenceRequest):
        msg = "predict_fn expects an InferenceRequest instance"
        raise TypeError(msg)

    response = predict(input_object, model=model)
    logger.debug(
        "Generated prediction",
        extra={
            "request_id": response.request_id,
            "top_label": response.top_label.label,
            "score": response.top_label.score,
        },
    )
    return response


def output_fn(prediction: InferenceResponse, accept: str) -> str:
    """Serialize the response to JSON for the SageMaker runtime."""

    if accept not in SUPPORTED_ACCEPT_TYPES:
        msg = f"Unsupported accept type: {accept}"
        raise ValueError(msg)

    if not isinstance(prediction, InferenceResponse):
        msg = "output_fn expects an InferenceResponse instance"
        raise TypeError(msg)

    payload = prediction.model_dump()
    return json.dumps(payload)
