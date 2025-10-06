from __future__ import annotations

import csv
import json
import runpy
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alert_triage_classifier.data.schema import AlertRecord
from alert_triage_classifier.data.taxonomy import load_taxonomy
from alert_triage_classifier.data.validation import (
    ValidationFinding,
    DatasetValidationError,
    validate_csv,
    validate_jsonl,
)

VALIDATE_DATASET_MODULE = runpy.run_path(str(Path("data/validate_dataset.py")))
validate_dataset_main = VALIDATE_DATASET_MODULE["main"]
GENERATE_SYNTH_MODULE = runpy.run_path(str(Path("data/generate_synth.py")))
generate_alerts = GENERATE_SYNTH_MODULE["generate_alerts"]


def test_validate_csv_accepts_sample_dataset():
    dataset_path = Path("data/sample.csv")
    records = validate_csv(dataset_path)

    assert len(records) >= 1
    assert isinstance(records[0], AlertRecord)
    assert all(0.0 <= record.confidence <= 1.0 for record in records)


def test_validate_csv_rejects_invalid_row(tmp_path):
    dataset = tmp_path / "bad.csv"
    with dataset.open("w", encoding="utf-8", newline="") as handle:
        fieldnames = [
            "alert_id",
            "tenant",
            "category",
            "category_display",
            "severity",
            "severity_description",
            "confidence",
            "risk_score",
            "detection_source",
            "source_type",
            "asset",
            "mitre_techniques",
            "data_classes",
            "narrative",
            "recommended_action",
            "occurred_at",
            "received_at",
            "sla_minutes",
            "cost_impact_usd",
            "requires_follow_up",
            "notes",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(
            {
                "alert_id": "not-a-uuid",
                "tenant": "tenant-999",
                "category": "made-up",
                "category_display": "Fake",
                "severity": "ultra",
                "severity_description": "",
                "confidence": "2.5",
                "risk_score": "101",
                "detection_source": "unknown",
                "source_type": "",
                "asset": "",
                "mitre_techniques": "",
                "data_classes": "",
                "narrative": "",
                "recommended_action": "",
                "occurred_at": "2025-01-01T00:00:00+00:00",
                "received_at": "2024-12-31T00:00:00+00:00",
                "sla_minutes": "0",
                "cost_impact_usd": "-5",
                "requires_follow_up": "maybe",
                "notes": "",
            }
        )

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_csv(dataset)

    messages = {finding.message for finding in exc_info.value.findings}
    assert any("uuid" in message.lower() for message in messages)
    assert any("confidence" in message.lower() for message in messages)
    assert any("severity" in message.lower() for message in messages)


def test_validate_dataset_cli_success():
    exit_code = validate_dataset_main(["data/sample.csv"])
    assert exit_code == 0


def test_validate_dataset_cli_failure(tmp_path):
    dataset = tmp_path / "broken.csv"
    with dataset.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["alert_id", "tenant"])
        writer.writerow(["bad", "tenant-001"])

    exit_code = validate_dataset_main([str(dataset)])
    assert exit_code == 1


def test_validate_jsonl_accepts_generated_alerts(tmp_path):
    dataset = tmp_path / "alerts.jsonl"
    taxonomy = load_taxonomy(Path("data/taxonomy.json"))
    alerts = generate_alerts(taxonomy, 4, seed=999, lookback_hours=1)

    with dataset.open("w", encoding="utf-8") as handle:
        for alert in alerts:
            handle.write(json.dumps(alert))
            handle.write("\n")

    records = validate_jsonl(dataset)

    assert len(records) == 4
    assert all(isinstance(record, AlertRecord) for record in records)


def test_validate_jsonl_reports_errors(tmp_path):
    dataset = tmp_path / "bad.jsonl"
    with dataset.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps({"alert_id": "abc", "tenant": "unknown"}))
        handle.write("\n")

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_jsonl(dataset)

    messages = [finding.message for finding in exc_info.value.findings]
    assert any("uuid" in message.lower() for message in messages)


def test_validation_error_to_dict():
    findings = [ValidationFinding(row_number=5, message="Bad tenant"), ValidationFinding(row_number=8, message="Oops")]
    error = DatasetValidationError(findings)

    assert error.to_dict() == [
        {"row": 5, "message": "Bad tenant"},
        {"row": 8, "message": "Oops"},
    ]


def test_validate_csv_reports_taxonomy_errors(tmp_path):
    taxonomy = load_taxonomy(Path("data/taxonomy.json"))
    record = _build_valid_record(taxonomy)
    record["detection_source"] = "rogue-source"

    dataset = tmp_path / "taxonomy.csv"
    with dataset.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(record.keys()))
        writer.writeheader()
        writer.writerow({key: _serialise_for_csv(value) for key, value in record.items()})

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_csv(dataset)

    messages = {finding.message for finding in exc_info.value.findings}
    assert any("Detection source" in message for message in messages)


def test_validate_jsonl_reports_taxonomy_errors(tmp_path):
    taxonomy = load_taxonomy(Path("data/taxonomy.json"))
    record = _build_valid_record(taxonomy)
    record["severity_description"] = "Out-of-date description"

    dataset = tmp_path / "taxonomy.jsonl"
    with dataset.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(record))
        handle.write("\n")

    with pytest.raises(DatasetValidationError) as exc_info:
        validate_jsonl(dataset)

    messages = {finding.message for finding in exc_info.value.findings}
    assert any("Severity description mismatch" in message for message in messages)


def _build_valid_record(taxonomy_dict: dict) -> dict:
    category = taxonomy_dict["categories"][0]
    severity = next(iter(category["severity_weights"].keys()))
    severity_meta = next(item for item in taxonomy_dict["severities"] if item["name"] == severity)
    detection_source = category["detection_sources"][0]
    source_meta = next(item for item in taxonomy_dict["sources"] if item["name"] == detection_source)
    tenant = taxonomy_dict.get("tenants", ["tenant-001"])[0]
    occurred_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    received_at = datetime.now(timezone.utc)

    return {
        "alert_id": str(uuid.uuid4()),
        "tenant": tenant,
        "category": category["name"],
        "category_display": category["display_name"],
        "severity": severity,
        "severity_description": severity_meta["description"],
        "confidence": 0.9,
        "risk_score": 75,
        "detection_source": detection_source,
        "source_type": source_meta["type"],
        "asset": category["assets"][0],
        "mitre_techniques": category.get("mitre_techniques", []),
        "data_classes": category.get("data_classes", []),
        "narrative": category["narratives"][0],
        "recommended_action": category["default_actions"][0],
        "occurred_at": occurred_at.isoformat(),
        "received_at": received_at.isoformat(),
        "sla_minutes": severity_meta["response_sla_minutes"],
        "cost_impact_usd": 5000.0,
        "requires_follow_up": True,
        "notes": "taxonomy validation test",
    }


def _serialise_for_csv(value: object) -> str:
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)