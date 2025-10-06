"""Pydantic contracts for the SageMaker inference runtime."""

from __future__ import annotations

from enum import Enum
from typing import Any, Mapping

from pydantic import BaseModel, Field, field_validator


class HealthStatus(str, Enum):
    """Lifecycle states surfaced via health checks."""

    OK = "ok"
    WARMING = "warming"
    DEGRADED = "degraded"
    ERROR = "error"


class InferenceRequest(BaseModel):
    """Payload expected by the inference handler."""

    request_id: str = Field(..., description="Unique identifier supplied by the caller.")
    text: str = Field(..., min_length=1, description="Alert text to classify.")
    metadata: Mapping[str, Any] | None = Field(
        default=None,
        description="Optional context such as tenant, source system, or playbook hints.",
    )

    @field_validator("text")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            msg = "text must contain non-whitespace characters"
            raise ValueError(msg)
        return cleaned


class ClassifierLabel(BaseModel):
    """Structured output for each predicted label."""

    label: str
    score: float = Field(..., ge=0.0, le=1.0)


class InferenceResponse(BaseModel):
    """Model response contract."""

    request_id: str
    top_label: ClassifierLabel
    alternatives: list[ClassifierLabel] = Field(default_factory=list)
    model_name: str = Field(default="distilbert-base-uncased")
    timestamp_iso: str
    explanations: Mapping[str, Any] | None = None
    health: HealthStatus = HealthStatus.OK


class HealthResponse(BaseModel):
    """Response document for health checks."""

    status: HealthStatus
    details: Mapping[str, Any] = Field(default_factory=dict)
