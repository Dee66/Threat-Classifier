from __future__ import annotations

import json
from pathlib import Path

import pytest

from inference import handler, serve
from inference.schema import HealthStatus, InferenceRequest
from train import TrainingConfig, run_training


@pytest.fixture(scope="module")
def integration_model_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    workspace = tmp_path_factory.mktemp("integration-model")
    dataset_path = Path(__file__).resolve().parents[2] / "data" / "sample.csv"
    output_dir = workspace / "model"
    metrics_path = workspace / "metrics.json"

    config = TrainingConfig(
        output_dir=output_dir,
        metrics_path=metrics_path,
        epochs=1,
        batch_size=16,
        extra_hyperparameters={
            "dataset_path": str(dataset_path),
            "seed": 7,
            "max_features": 256,
        },
    )

    run_training(config)
    return output_dir


def test_end_to_end_local_inference(monkeypatch: pytest.MonkeyPatch, integration_model_dir: Path) -> None:
    monkeypatch.setenv("ALERT_CLASSIFIER_MODEL_DIR", str(integration_model_dir))

    model = serve.model_fn(str(integration_model_dir))

    raw_request = json.dumps({
        "request_id": "integration-001",
        "text": "SaaS DLP detected sensitive file shared externally",
        "metadata": {"tenant": "acme", "source": "dlp"},
    })

    request = serve.input_fn(raw_request, "application/json")
    assert isinstance(request, InferenceRequest)

    response = serve.predict_fn(request, model)
    assert response.request_id == "integration-001"
    assert response.health == HealthStatus.OK
    assert response.alternatives or response.top_label.score >= 0.0

    serialized = serve.output_fn(response, "application/json")
    parsed = json.loads(serialized)
    assert parsed["request_id"] == "integration-001"
    assert parsed["top_label"]["score"] <= 1.0

    health = handler.health()
    assert health.status == HealthStatus.OK
    assert "model_metadata" in health.details
