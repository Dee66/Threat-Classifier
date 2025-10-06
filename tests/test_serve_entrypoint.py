"""Tests for the SageMaker-compatible serving entry points."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from inference import serve
from inference.schema import HealthStatus, InferenceRequest
from train import TrainingConfig, run_training


@pytest.fixture()
def trained_model_dir(tmp_path: Path) -> Path:
    dataset_path = Path(__file__).resolve().parents[1] / "data" / "sample.csv"
    output_dir = tmp_path / "model"
    metrics_path = tmp_path / "metrics.json"

    config = TrainingConfig(
        output_dir=output_dir,
        metrics_path=metrics_path,
        epochs=1,
        batch_size=16,
        extra_hyperparameters={
            "dataset_path": str(dataset_path),
            "seed": 5,
            "max_features": 256,
        },
    )

    run_training(config)
    return output_dir


def test_model_fn_loads_pipeline(trained_model_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALERT_CLASSIFIER_MODEL_DIR", raising=False)
    model = serve.model_fn(str(trained_model_dir))

    assert hasattr(model, "predict_proba")
    assert os.environ["ALERT_CLASSIFIER_MODEL_DIR"] == str(trained_model_dir)


def test_full_inference_flow(trained_model_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALERT_CLASSIFIER_MODEL_DIR", str(trained_model_dir))
    model = serve.model_fn(str(trained_model_dir))

    raw_input = json.dumps({"request_id": "req-789", "text": "SaaS DLP detected sensitive file shared externally"})
    request = serve.input_fn(raw_input, "application/json")
    response = serve.predict_fn(request, model)

    assert response.request_id == "req-789"
    assert response.health == HealthStatus.OK
    assert response.top_label.score >= response.alternatives[-1].score if response.alternatives else True

    serialized = serve.output_fn(response, "application/json")
    parsed = json.loads(serialized)

    assert parsed["request_id"] == "req-789"
    assert "top_label" in parsed
    assert "model_name" in parsed


def test_input_fn_rejects_wrong_content_type(trained_model_dir: Path) -> None:
    with pytest.raises(ValueError):
        serve.input_fn("{}", "text/plain")


def test_output_fn_rejects_invalid_accept(trained_model_dir: Path) -> None:
    request = InferenceRequest(request_id="req-000", text="EDR quarantined ransomware executable")

    model = serve.model_fn(str(trained_model_dir))
    response = serve.predict_fn(request, model)

    with pytest.raises(ValueError):
        serve.output_fn(response, "text/plain")
