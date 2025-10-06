"""Inference runtime scaffolding for the Threat Classifier."""

from __future__ import annotations

from .handler import load_model, predict
from .schema import HealthStatus, InferenceRequest, InferenceResponse

__all__ = [
    "InferenceRequest",
    "InferenceResponse",
    "HealthStatus",
    "load_model",
    "predict",
]
