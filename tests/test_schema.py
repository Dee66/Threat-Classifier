from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from alert_triage_classifier.data.schema import AlertRecord
from alert_triage_classifier.data.taxonomy import load_taxonomy


@pytest.fixture(name="base_payload")
def _base_payload() -> dict:
    taxonomy = load_taxonomy()
    category = next(cat for cat in taxonomy["categories"] if cat["name"] == "phishing-campaign")
    severity = "medium"
    severity_meta = next(sev for sev in taxonomy["severities"] if sev["name"] == severity)
    source_name = category["detection_sources"][0]
    source_meta = next(src for src in taxonomy["sources"] if src["name"] == source_name)
    now = datetime.now(timezone.utc)

    return {
        "alert_id": uuid.uuid4(),
        "tenant": taxonomy["tenants"][0],
        "category": category["name"],
        "category_display": category["display_name"],
        "severity": severity,
        "severity_description": severity_meta["description"],
        "confidence": 0.85,
        "risk_score": 47,
        "detection_source": source_name,
        "source_type": source_meta["type"],
        "asset": category["assets"][0],
        "mitre_techniques": category["mitre_techniques"],
        "data_classes": category["data_classes"],
        "narrative": category["narratives"][0],
        "recommended_action": category["default_actions"][0],
        "occurred_at": now - timedelta(minutes=10),
        "received_at": now,
        "sla_minutes": severity_meta["response_sla_minutes"],
        "cost_impact_usd": 1234.56,
        "requires_follow_up": True,
        "notes": "Unit test payload",
    }


def test_alert_record_coerces_lists_and_bool(base_payload):
    payload = base_payload | {
        "mitre_techniques": "T1566, T1078",
        "data_classes": "Email Headers, User Reports",
        "requires_follow_up": "yes",
    }

    record = AlertRecord.model_validate(payload)

    assert record.mitre_techniques == ["T1566", "T1078"]
    assert record.data_classes == ["Email Headers", "User Reports"]
    assert record.requires_follow_up is True


def test_alert_record_numeric_bool_coercion(base_payload):
    payload = base_payload | {"requires_follow_up": 0}

    record = AlertRecord.model_validate(payload)

    assert record.requires_follow_up is False


def test_alert_record_invalid_list_type(base_payload):
    payload = base_payload | {"mitre_techniques": {"bad": "type"}}

    with pytest.raises(TypeError):
        AlertRecord.model_validate(payload)


def test_alert_record_invalid_requires_follow_up_string(base_payload):
    payload = base_payload | {"requires_follow_up": "maybe"}

    with pytest.raises(ValueError):
        AlertRecord.model_validate(payload)


def test_alert_record_invalid_requires_follow_up_type(base_payload):
    payload = base_payload | {"requires_follow_up": {"truthy": True}}

    with pytest.raises(TypeError):
        AlertRecord.model_validate(payload)


def test_alert_record_temporal_order_violation(base_payload):
    payload = base_payload | {"occurred_at": base_payload["received_at"], "received_at": base_payload["occurred_at"]}

    with pytest.raises(ValueError, match="occurred_at must be earlier"):
        AlertRecord.model_validate(payload)