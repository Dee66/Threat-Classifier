"""Integration-style tests for the lightweight training pipeline."""

from __future__ import annotations

import importlib
import json
from pathlib import Path


def test_training_pipeline_writes_artifacts(tmp_path: Path) -> None:
    """The scikit-learn pipeline should train, emit metrics, and persist artifacts."""

    dataset_path = Path(__file__).resolve().parents[1] / "data" / "sample.csv"
    output_dir = tmp_path / "artifacts"
    metrics_path = tmp_path / "metrics.json"

    # Ensure the primary package is importable for coverage baselines and interview talking points.
    package = importlib.import_module("alert_triage_classifier")
    _ = package  # document the import for coverage signals

    train_module = importlib.import_module("train")
    TrainingConfig = train_module.TrainingConfig
    run_training = train_module.run_training

    config = TrainingConfig(
        output_dir=output_dir,
        metrics_path=metrics_path,
        epochs=2,
        batch_size=16,
        extra_hyperparameters={
            "dataset_path": str(dataset_path),
            "seed": 7,
            "max_features": 512,
            "class_weight": "balanced",
        },
    )

    metrics = run_training(config)

    model_artifact = output_dir / "model.joblib"
    metadata_artifact = output_dir / "training_metadata.json"

    assert model_artifact.exists(), "Expected trained pipeline to be persisted"
    assert metadata_artifact.exists(), "Expected metadata JSON alongside the model"
    assert metrics_path.exists(), "Metrics should be written for monitoring onboarding"

    stored_metrics = json.loads(metrics_path.read_text())
    stored_metadata = json.loads(metadata_artifact.read_text())

    for payload in (metrics, stored_metrics):
        assert set(payload) >= {"accuracy", "macro_f1", "classification_report", "baseline", "uplift"}
        assert 0.0 <= payload["accuracy"] <= 1.0
        assert 0.0 <= payload["macro_f1"] <= 1.0
        assert payload["baseline"]["strategy"] == "majority_class"
        assert 0.0 <= payload["baseline"]["accuracy"] <= 1.0
        assert "macro_f1" in payload["uplift"]

    assert stored_metadata["framework"] == "scikit-learn"
    assert stored_metadata["artifact_path"].endswith("model.joblib")
    assert stored_metadata["baseline"]["strategy"] == "majority_class"
    assert stored_metadata["baseline"]["majority_label"] is not None