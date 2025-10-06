from __future__ import annotations

import csv
import json
import runpy
from datetime import datetime, timezone
from pathlib import Path

from alert_triage_classifier.data.taxonomy import load_taxonomy

MODULE_GLOBALS = runpy.run_path(str(Path("data/generate_synth.py")))
generate_alerts = MODULE_GLOBALS["generate_alerts"]
main = MODULE_GLOBALS["main"]


def test_generate_alerts_deterministic():
    taxonomy = load_taxonomy(Path("data/taxonomy.json"))
    base_time = datetime(2025, 1, 1, tzinfo=timezone.utc)

    alerts = generate_alerts(taxonomy, 5, seed=123, lookback_hours=4, base_time=base_time)
    alerts_again = generate_alerts(taxonomy, 5, seed=123, lookback_hours=4, base_time=base_time)

    assert alerts == alerts_again
    assert len(alerts) == 5
    assert {alert["severity"] for alert in alerts} <= {"critical", "high", "medium", "low"}
    assert all(alert["tenant"].startswith("tenant-") for alert in alerts)


def test_cli_writes_csv(tmp_path):
    output = tmp_path / "alerts.csv"
    exit_code = main([
        "--count",
        "12",
        "--format",
        "csv",
        "--output",
        str(output),
        "--seed",
        "77",
        "--lookback-hours",
        "8",
    ])

    assert exit_code == 0
    with output.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 12
    assert {row["category"] for row in rows}


def test_cli_writes_jsonl(tmp_path):
    output = tmp_path / "alerts.jsonl"
    exit_code = main([
        "--count",
        "3",
        "--format",
        "jsonl",
        "--output",
        str(output),
        "--seed",
        "19",
    ])

    assert exit_code == 0
    with output.open(encoding="utf-8") as handle:
        payloads = [json.loads(line) for line in handle]
    assert len(payloads) == 3
    assert all("recommended_action" in payload for payload in payloads)
