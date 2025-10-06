from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Sequence

from pydantic import ValidationError

from .schema import AlertRecord
from .taxonomy import load_taxonomy


@dataclass(slots=True)
class ValidationFinding:
    row_number: int
    message: str


class DatasetValidationError(Exception):
    def __init__(self, findings: Sequence[ValidationFinding]) -> None:
        super().__init__("Dataset validation failed")
        self.findings = list(findings)

    def to_dict(self) -> List[dict]:
        return [
            {"row": finding.row_number, "message": finding.message}
            for finding in self.findings
        ]

    def __str__(self) -> str:  # pragma: no cover - debug helper
        details = "; ".join(f"row {finding.row_number}: {finding.message}" for finding in self.findings)
        return f"Dataset validation failed ({details})"


def _validate_against_taxonomy(record: AlertRecord, taxonomy: dict) -> Iterable[ValidationFinding]:
    categories = {category["name"]: category for category in taxonomy.get("categories", [])}
    severities = {severity["name"]: severity for severity in taxonomy.get("severities", [])}
    tenants = set(taxonomy.get("tenants", []))

    findings: List[ValidationFinding] = []
    category = categories.get(record.category)
    if category is None:
        findings.append(ValidationFinding(-1, f"Unknown category '{record.category}'"))
    else:
        if record.severity not in category.get("severity_weights", {}):
            findings.append(
                ValidationFinding(
                    -1,
                    f"Severity '{record.severity}' not allowed for category '{record.category}'",
                )
            )
        if record.detection_source not in category.get("detection_sources", []):
            findings.append(
                ValidationFinding(
                    -1,
                    f"Detection source '{record.detection_source}' not allowed for category '{record.category}'",
                )
            )

    severity_meta = severities.get(record.severity)
    if severity_meta and severity_meta["description"] != record.severity_description:
        findings.append(
            ValidationFinding(
                -1,
                "Severity description mismatch",
            )
        )

    if tenants and record.tenant not in tenants:
        findings.append(ValidationFinding(-1, f"Tenant '{record.tenant}' not recognised"))

    return findings


def validate_csv(dataset_path: Path, *, taxonomy_path: Path | None = None) -> List[AlertRecord]:
    taxonomy = load_taxonomy(taxonomy_path)
    findings: List[ValidationFinding] = []
    records: List[AlertRecord] = []

    with dataset_path.open("r", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for index, row in enumerate(reader, start=2):  # header is row 1
            try:
                record = AlertRecord.model_validate(row)
            except ValidationError as exc:
                for error in exc.errors():
                    msg = f"{error['loc']}: {error['msg']}"
                    findings.append(ValidationFinding(index, msg))
                continue

            row_findings = list(_validate_against_taxonomy(record, taxonomy))
            if row_findings:
                for finding in row_findings:
                    findings.append(
                        ValidationFinding(
                            index if finding.row_number == -1 else finding.row_number,
                            finding.message,
                        )
                    )
                continue

            records.append(record)

    if findings:
        raise DatasetValidationError(findings)

    return records


def validate_jsonl(dataset_path: Path, *, taxonomy_path: Path | None = None) -> List[AlertRecord]:
    taxonomy = load_taxonomy(taxonomy_path)
    findings: List[ValidationFinding] = []
    records: List[AlertRecord] = []

    with dataset_path.open("r", encoding="utf-8") as handle:
        for index, line in enumerate(handle, start=1):
            data = json.loads(line)
            try:
                record = AlertRecord.model_validate(data)
            except ValidationError as exc:
                for error in exc.errors():
                    msg = f"{error['loc']}: {error['msg']}"
                    findings.append(ValidationFinding(index, msg))
                continue

            row_findings = list(_validate_against_taxonomy(record, taxonomy))
            if row_findings:
                for finding in row_findings:
                    findings.append(
                        ValidationFinding(
                            index if finding.row_number == -1 else finding.row_number,
                            finding.message,
                        )
                    )
                continue

            records.append(record)

    if findings:
        raise DatasetValidationError(findings)

    return records
