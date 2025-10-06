from __future__ import annotations

from datetime import datetime
from typing import List, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class AlertRecord(BaseModel):
    """Canonical representation of a security alert used across training and inference.

    The schema intentionally mirrors the columns emitted by ``data/generate_synth.py`` so
    we can enforce contracts on synthetic datasets, SageMaker processing jobs, and
    Model Monitor baselines.
    """

    alert_id: UUID
    tenant: str = Field(pattern=r"tenant-\d{3}")
    category: str
    category_display: str
    severity: Literal["critical", "high", "medium", "low"]
    severity_description: str
    confidence: float = Field(ge=0.0, le=1.0)
    risk_score: int = Field(ge=0, le=100)
    detection_source: str
    source_type: str
    asset: str
    mitre_techniques: List[str] = Field(default_factory=list)
    data_classes: List[str] = Field(default_factory=list)
    narrative: str
    recommended_action: str
    occurred_at: datetime
    received_at: datetime
    sla_minutes: int = Field(gt=0)
    cost_impact_usd: float = Field(ge=0.0)
    requires_follow_up: bool
    notes: str | None = None

    @field_validator("mitre_techniques", "data_classes", mode="before")
    @classmethod
    def _split_comma_separated(cls, value: object) -> List[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            if not value.strip():
                return []
            return [item.strip() for item in value.split(",") if item.strip()]
        msg = f"Unsupported type for list coercion: {type(value)!r}"
        raise TypeError(msg)

    @field_validator("requires_follow_up", mode="before")
    @classmethod
    def _bool_from_string(cls, value: object) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"true", "1", "yes", "y"}:
                return True
            if lowered in {"false", "0", "no", "n"}:
                return False
            msg = "Invalid truthy string"
            raise ValueError(msg)
        if isinstance(value, (int, float)):
            return bool(value)
        msg = f"Unsupported type for boolean coercion: {type(value)!r}"
        raise TypeError(msg)

    @model_validator(mode="after")
    def _validate_temporal_order(self) -> "AlertRecord":
        if self.occurred_at > self.received_at:
            msg = "occurred_at must be earlier than or equal to received_at"
            raise ValueError(msg)
        return self
