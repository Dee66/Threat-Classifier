"""Inference handler for the Threat Classifier.

This module mirrors the behaviour expected inside a SageMaker endpoint while
remaining friendly for local demos and CI. Design principles:

* **Governance aware** – respects environment variables so IaC (CDK/Proton)
    can mount and rotate models securely inside private subnets.
* **Operational visibility** – produces structured responses that downstream
    Model Monitor or CloudWatch alarms can consume directly.
* **Cost optimisation** – loads the lightweight scikit-learn baseline produced
    by the training pipeline, keeping cold starts minimal for interviews.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from time import time
from typing import Any, Mapping

from joblib import load

from .schema import ClassifierLabel, HealthResponse, HealthStatus, InferenceRequest, InferenceResponse

logger = logging.getLogger(__name__)

MODEL_CACHE_TTL_SECONDS = 15 * 60  # placeholder for future eviction logic
_LAST_LOAD_TS: float | None = None
_MODEL: Any | None = None
_MODEL_METADATA: Mapping[str, Any] | None = None

MODEL_FILENAME = "model.joblib"
METADATA_FILENAME = "training_metadata.json"
DEFAULT_MODEL_DIRS = (
    lambda: os.getenv("ALERT_CLASSIFIER_MODEL_PATH"),
    lambda: os.getenv("ALERT_CLASSIFIER_MODEL_DIR"),
    lambda: os.getenv("MODEL_DIR", "/opt/ml/model"),
    lambda: "artifacts/model",
)


def _now() -> float:
    return time()


def _should_reload_model() -> bool:
    if _LAST_LOAD_TS is None:
        return True
    return (_now() - _LAST_LOAD_TS) > MODEL_CACHE_TTL_SECONDS


def _resolve_model_path() -> tuple[Path, Path | None]:
    """Resolve the persisted model and optional metadata path.

    Returns:
        Tuple containing the model artefact path and metadata file path (if present).

    Raises:
        FileNotFoundError: If no model artefact can be located.
    """

    for resolver in DEFAULT_MODEL_DIRS:
        candidate = resolver()
        if not candidate:
            continue
        candidate_path = Path(candidate)
        if candidate_path.is_file():
            model_path = candidate_path
            metadata_path = candidate_path.parent / METADATA_FILENAME
        else:
            model_path = candidate_path / MODEL_FILENAME
            metadata_path = candidate_path / METADATA_FILENAME

        if model_path.exists():
            return model_path, metadata_path if metadata_path.exists() else None

    msg = (
        "Model artefact not found. Set ALERT_CLASSIFIER_MODEL_PATH or ensure the "
        "artefact exists under /opt/ml/model."
    )
    raise FileNotFoundError(msg)


def _load_metadata(metadata_path: Path | None) -> Mapping[str, Any]:
    if metadata_path and metadata_path.exists():
        try:
            return json.loads(metadata_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            logger.warning("Failed to parse metadata JSON", extra={"path": str(metadata_path), "error": str(exc)})
    return {}


def _load_underlying_model() -> Any:
    """Load the persisted scikit-learn pipeline and associated metadata."""

    model_path, metadata_path = _resolve_model_path()
    logger.info("Loading model artefact", extra={"model_path": str(model_path)})

    model = load(model_path)

    global _MODEL_METADATA
    _MODEL_METADATA = _load_metadata(metadata_path)

    return model


def load_model() -> Any:
    """Return a cached model instance suitable for inference."""
    global _LAST_LOAD_TS, _MODEL
    if _MODEL is None or _should_reload_model():
        _MODEL = _load_underlying_model()
        _LAST_LOAD_TS = _now()
    return _MODEL


def predict(payload: InferenceRequest, *, model: Any | None = None) -> InferenceResponse:
    """Perform a prediction using the cached model.

    Args:
        payload: Validated inference request.

    Returns:
        Structured response containing labels and metadata ready for SageMaker.
    """

    inference_model: Any = model if model is not None else load_model()

    predictor_name = getattr(inference_model, "__class__", type(inference_model)).__name__
    logger.info(
        "Received inference request",
        extra={"request_id": payload.request_id, "model_loaded": predictor_name},
    )

    if not hasattr(inference_model, "predict_proba"):
        msg = f"Loaded model {predictor_name} does not expose predict_proba"
        logger.error(msg)
        raise RuntimeError(msg)

    probabilities = inference_model.predict_proba([payload.text])[0]
    classes = getattr(inference_model, "classes_", None)
    if classes is None:
        msg = "Model is missing classes_ attribute required for predictions"
        logger.error(msg)
        raise RuntimeError(msg)

    scored = list(zip(classes, probabilities))
    scored.sort(key=lambda item: float(item[1]), reverse=True)

    top_label_value, top_score = scored[0]
    alternatives = scored[1:]

    top = ClassifierLabel(label=str(top_label_value), score=float(top_score))
    alternative_models = [
        ClassifierLabel(label=str(label), score=float(score))
        for label, score in alternatives
    ]

    metadata = _MODEL_METADATA or {}
    model_name = metadata.get("model_id") or metadata.get("framework") or predictor_name

    response = InferenceResponse(
        request_id=payload.request_id,
        top_label=top,
        alternatives=alternative_models,
        model_name=model_name,
        timestamp_iso=datetime.now(timezone.utc).isoformat(),
        explanations=None,
        health=HealthStatus.OK,
    )

    logger.info(
        "Prediction generated",
        extra={
            "request_id": payload.request_id,
            "top_label": response.top_label.label,
            "score": response.top_label.score,
            "alternatives": [alt.label for alt in response.alternatives],
        },
    )

    return response


def health() -> HealthResponse:
    """Return the runtime health document for monitoring hooks."""

    status = HealthStatus.WARMING if _LAST_LOAD_TS is None else HealthStatus.OK
    details = {
        "last_loaded_epoch_seconds": _LAST_LOAD_TS,
        "model_metadata": _MODEL_METADATA or {},
    }
    return HealthResponse(status=status, details=details)
