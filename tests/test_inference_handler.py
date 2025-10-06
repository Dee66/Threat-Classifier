"""Tests for the inference handler ensuring CI-ready behaviour."""

from __future__ import annotations

import importlib
from datetime import datetime
from pathlib import Path

import pytest

from inference import handler as handler_module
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
		epochs=2,
		batch_size=16,
		extra_hyperparameters={
			"dataset_path": str(dataset_path),
			"seed": 11,
			"max_features": 256,
		},
	)

	run_training(config)
	return output_dir


@pytest.fixture()
def fresh_handler(monkeypatch: pytest.MonkeyPatch, trained_model_dir: Path):
	monkeypatch.setenv("ALERT_CLASSIFIER_MODEL_DIR", str(trained_model_dir))
	module = importlib.reload(handler_module)
	yield module
	importlib.reload(handler_module)


def test_predict_returns_ranked_labels(fresh_handler) -> None:
	request = InferenceRequest(request_id="req-123", text="EDR quarantined ransomware executable")

	response = fresh_handler.predict(request)

	assert response.request_id == "req-123"
	assert 0.0 <= response.top_label.score <= 1.0
	assert response.alternatives, "Expected at least one alternative label for explainability"

	# Scores should be sorted in descending order
	scores = [response.top_label.score, *[alt.score for alt in response.alternatives]]
	assert scores == sorted(scores, reverse=True)

	# Metadata bridges back to training for Model Monitor scenarios
	assert response.model_name in {"distilbert-base-uncased", "scikit-learn"}
	datetime.fromisoformat(response.timestamp_iso)


def test_health_transitions_after_model_load(fresh_handler) -> None:
	before = fresh_handler.health()
	assert before.status == HealthStatus.WARMING

	request = InferenceRequest(request_id="req-456", text="IAM policy overly permissive with * actions")
	fresh_handler.predict(request)

	after = fresh_handler.health()
	assert after.status == HealthStatus.OK
	assert after.details["model_metadata"].get("model_id") == "distilbert-base-uncased"
	assert after.details["model_metadata"].get("framework") == "scikit-learn"


def test_predict_errors_when_model_lacks_predict_proba(fresh_handler) -> None:
	class NoProbaModel:
		classes_ = ["low", "medium", "high"]

	request = InferenceRequest(request_id="req-error-1", text="SOC escalated alert")

	with pytest.raises(RuntimeError, match="does not expose predict_proba"):
		fresh_handler.predict(request, model=NoProbaModel())


def test_predict_errors_when_model_missing_classes(fresh_handler) -> None:
	class NoClassesModel:
		def predict_proba(self, payload):
			return [[0.2, 0.8]]

	request = InferenceRequest(request_id="req-error-2", text="Suspicious login detected")

	with pytest.raises(RuntimeError, match="missing classes_"):
		fresh_handler.predict(request, model=NoClassesModel())
