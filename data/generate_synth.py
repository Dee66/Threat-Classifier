"""Synthetic alert dataset generator for local experimentation and interview demos.

The generator uses the curated taxonomy in ``data/taxonomy.json`` to emit stratified
records. This helps us rehearse downstream SageMaker pipelines without touching
sensitive telemetry. Outputs are deterministic when ``--seed`` is provided so we can
recreate baselines for SageMaker Model Monitor or roll back experiments quickly.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, MutableMapping, Sequence

from alert_triage_classifier.data.taxonomy import DEFAULT_TAXONOMY_PATH, load_taxonomy

LOGGER = logging.getLogger("alert_triage.synthetic")
_DEFAULT_OUTPUT = Path(__file__).resolve().parent / "synthetics" / "alerts.csv"
_TAXONOMY_PATH = DEFAULT_TAXONOMY_PATH


@dataclass(frozen=True)
class GeneratorConfig:
    """User-controlled knobs for the generator."""

    count: int
    output: Path
    fmt: str
    seed: int | None
    lookback_hours: int
    taxonomy_path: Path


def parse_args(cli_args: Sequence[str] | None = None) -> GeneratorConfig:
    parser = argparse.ArgumentParser(
        description=(
            "Emit synthetic alert records aligned to the taxonomy for cost-aware SageMaker demos."
        )
    )
    parser.add_argument("--count", type=int, default=250, help="Number of alerts to generate")
    parser.add_argument(
        "--output",
        type=Path,
        default=_DEFAULT_OUTPUT,
        help="Destination file path (will be created along with parent directories)",
    )
    parser.add_argument("--format", choices=("csv", "jsonl"), default="csv", help="Output serialization format")
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed for reproducibility")
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=72,
        help="Window (in hours) for distributing alert timestamps into the past",
    )
    parser.add_argument(
        "--taxonomy-path",
        type=Path,
        default=_TAXONOMY_PATH,
        help="Path to taxonomy JSON file (override to test alternate distributions)",
    )

    args = parser.parse_args(cli_args)
    return GeneratorConfig(
        count=args.count,
        output=args.output,
        fmt=args.format,
        seed=args.seed,
        lookback_hours=args.lookback_hours,
        taxonomy_path=args.taxonomy_path,
    )


def _weighted_choice(items: Sequence[Any], weights: Sequence[float], rng: random.Random) -> Any:
    if len(items) != len(weights):
        msg = f"items ({len(items)}) and weights ({len(weights)}) must align"
        raise ValueError(msg)
    total = sum(weights)
    if total <= 0:
        msg = "Weights must sum to a positive value"
        raise ValueError(msg)
    return rng.choices(items, weights=weights, k=1)[0]


def _severity_score(severity: str) -> int:
    scale = {"critical": 100, "high": 80, "medium": 55, "low": 30}
    return scale.get(severity, 40)


def _cost_range(severity: str) -> tuple[float, float]:
    mapping = {
        "critical": (15000.0, 45000.0),
        "high": (7000.0, 20000.0),
        "medium": (2500.0, 9000.0),
        "low": (500.0, 2500.0),
    }
    return mapping.get(severity, (1000.0, 5000.0))


def generate_alerts(
    taxonomy: MutableMapping[str, Any],
    count: int,
    *,
    seed: int | None = None,
    lookback_hours: int = 72,
    base_time: datetime | None = None,
) -> List[Dict[str, Any]]:
    rng = random.Random(seed)

    categories: Sequence[MutableMapping[str, Any]] = taxonomy["categories"]
    category_weights = [cat["likelihood"] for cat in categories]
    sources = {source["name"]: source for source in taxonomy["sources"]}
    severities = {severity["name"]: severity for severity in taxonomy["severities"]}
    tenants: Sequence[str] = taxonomy.get("tenants", ["tenant-001"])

    now = base_time or datetime.now(timezone.utc)
    alerts: List[Dict[str, Any]] = []
    for _ in range(count):
        category = _weighted_choice(categories, category_weights, rng)

        severity_keys = list(category["severity_weights"].keys())
        severity_weights = list(category["severity_weights"].values())
        severity = _weighted_choice(severity_keys, severity_weights, rng)
        severity_meta = severities[severity]

        detection_source = rng.choice(category["detection_sources"])
        source_meta = sources[detection_source]
        narrative = rng.choice(category["narratives"])
        action = rng.choice(category["default_actions"])
        asset = rng.choice(category["assets"])
        tenant = rng.choice(tenants)

        minutes_offset = rng.randint(0, max(1, lookback_hours * 60))
        occurred_at = now - timedelta(minutes=minutes_offset)

        confidence = round(rng.uniform(0.55, 0.99), 2)
        risk_score = int(round(confidence * _severity_score(severity)))
        cost_low, cost_high = _cost_range(severity)
        cost_estimate = round(rng.uniform(cost_low, cost_high), 2)
        requires_follow_up = severity in {"critical", "high"} or risk_score >= 60

        alert = {
            "alert_id": str(uuid_from_random(rng)),
            "tenant": tenant,
            "category": category["name"],
            "category_display": category["display_name"],
            "severity": severity,
            "severity_description": severity_meta["description"],
            "confidence": confidence,
            "risk_score": risk_score,
            "detection_source": detection_source,
            "source_type": source_meta["type"],
            "asset": asset,
            "narrative": narrative,
            "recommended_action": action,
            "mitre_techniques": category.get("mitre_techniques", []),
            "data_classes": category.get("data_classes", []),
            "occurred_at": occurred_at.isoformat(),
            "received_at": now.isoformat(),
            "sla_minutes": severity_meta["response_sla_minutes"],
            "cost_impact_usd": cost_estimate,
            "requires_follow_up": requires_follow_up,
            "notes": f"Synthetic {category['display_name']} scenario",
        }
        alerts.append(alert)

    return alerts


def uuid_from_random(rng: random.Random) -> uuid.UUID:
    return uuid.UUID(int=rng.getrandbits(128))


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def write_csv(alerts: Iterable[Dict[str, Any]], output: Path) -> None:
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

    _ensure_parent(output)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for alert in alerts:
            row = alert.copy()
            row["mitre_techniques"] = ",".join(alert["mitre_techniques"])
            row["data_classes"] = ",".join(alert["data_classes"])
            row["requires_follow_up"] = str(alert["requires_follow_up"]).lower()
            writer.writerow(row)


def write_jsonl(alerts: Iterable[Dict[str, Any]], output: Path) -> None:
    _ensure_parent(output)
    with output.open("w", encoding="utf-8") as handle:
        for alert in alerts:
            handle.write(json.dumps(alert, separators=(",", ":"), sort_keys=True))
            handle.write("\n")


def main(cli_args: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    cfg = parse_args(cli_args)
    taxonomy = load_taxonomy(cfg.taxonomy_path)
    alerts = generate_alerts(
        taxonomy,
        cfg.count,
        seed=cfg.seed,
        lookback_hours=cfg.lookback_hours,
    )

    if cfg.fmt == "csv":
        write_csv(alerts, cfg.output)
    else:
        write_jsonl(alerts, cfg.output)

    LOGGER.info(
        "Generated %s synthetic alerts (format=%s, seed=%s) -> %s",
        len(alerts),
        cfg.fmt,
        cfg.seed,
        cfg.output,
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised via CLI
    raise SystemExit(main())
