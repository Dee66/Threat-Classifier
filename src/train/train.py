"""Cost-aware training pipeline for the Threat Classifier.

The implementation favours lightweight, dependency-minimal training so unit
tests and local demos remain fast. For interview purposes we simulate the
SageMaker workflow by fine-tuning a scikit-learn pipeline on the synthetic
dataset shipped in ``data/sample.csv``. The contract is intentionally
config-driven so future work can swap in Hugging Face/``accelerate`` while
preserving cost guardrails and telemetry capture.
"""

from __future__ import annotations

import csv
import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from joblib import dump
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TrainingConfig:
    """Configuration options controlling the training job.

    Attributes:
        model_id: Hugging Face model identifier used as the baseline checkpoint.
        output_dir: Location where the trained model artifacts will be written.
        epochs: Number of epochs to train for.
        learning_rate: Optimizer learning rate.
        batch_size: Per-device batch size.
        tokenizer_max_length: Maximum sequence length for tokenization.
        use_multiprocessing: Toggle for dataset preprocessing parallelism.
        metrics_path: Destination for training/evaluation metrics.
    """

    model_id: str = "distilbert-base-uncased"
    output_dir: Path = Path("artifacts/model")
    epochs: int = 3
    learning_rate: float = 5e-5
    batch_size: int = 32
    tokenizer_max_length: int = 256
    use_multiprocessing: bool = True
    metrics_path: Path = Path("artifacts/metrics.json")
    extra_hyperparameters: dict[str, Any] = field(default_factory=dict)

    @property
    def dataset_path(self) -> Path:
        dataset = self.extra_hyperparameters.get("dataset_path")
        if dataset is None:
            return Path("data/sample.csv")
        return Path(dataset)

    @property
    def random_seed(self) -> int:
        return int(self.extra_hyperparameters.get("seed", 13))

    @property
    def max_features(self) -> int:
        return int(self.extra_hyperparameters.get("max_features", 2000))


@dataclass(slots=True)
class BaselineHeuristic:
    """Simple deterministic baseline for interview-ready comparisons."""

    strategy: str = "majority_class"
    majority_label: str | None = None
    support_ratio: float | None = None

    def fit(self, labels: Sequence[str]) -> None:
        if not labels:
            msg = "Cannot fit baseline heuristic without labels"
            raise ValueError(msg)

        counts = Counter(labels)
        total = len(labels)
        majority_label, majority_count = max(counts.items(), key=lambda item: (item[1], item[0]))
        self.majority_label = majority_label
        self.support_ratio = majority_count / total if total else None

    def predict(self, features: Sequence[Any]) -> list[str]:
        if self.majority_label is None:
            msg = "Baseline heuristic must be fitted before prediction"
            raise RuntimeError(msg)
        return [self.majority_label for _ in features]

    def metadata(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "majority_label": self.majority_label,
            "support_ratio": self.support_ratio,
        }


def _prepare_datasets(config: TrainingConfig) -> tuple[Any, Any]:
    """Load alert narratives and construct train/validation splits."""

    dataset_path = config.dataset_path
    if not dataset_path.exists():
        msg = f"Dataset not found at {dataset_path}"
        raise FileNotFoundError(msg)

    texts: list[str] = []
    labels: list[str] = []

    with dataset_path.open(encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            narrative = row.get("narrative")
            severity = row.get("severity")
            if not narrative or not severity:
                continue
            texts.append(narrative)
            labels.append(severity)

    if len(texts) < 4:
        msg = "Insufficient training records; need at least 4 rows"
        raise ValueError(msg)

    stratify = labels if len(set(labels)) > 1 else None
    train_texts, test_texts, train_labels, test_labels = train_test_split(
        texts,
        labels,
        test_size=0.2,
        random_state=config.random_seed,
        stratify=stratify,
    )

    logger.info(
        "Prepared dataset | train=%s validation=%s classes=%s",
        len(train_texts),
        len(test_texts),
        sorted(set(labels)),
    )

    return (train_texts, train_labels), (test_texts, test_labels)


def _initialize_model(config: TrainingConfig) -> Any:
    """Create a TF-IDF + Logistic Regression pipeline for severity classification."""

    class_weight = config.extra_hyperparameters.get("class_weight", "balanced")
    max_iter = int(config.extra_hyperparameters.get("max_iter", max(200, config.epochs * 100)))

    pipeline = Pipeline(
        steps=[
            (
                "tfidf",
                TfidfVectorizer(
                    max_features=config.max_features,
                    ngram_range=(1, 2),
                    min_df=1,
                ),
            ),
            (
                "clf",
                LogisticRegression(
                    max_iter=max_iter,
                    class_weight=class_weight,
                ),
            ),
        ]
    )

    logger.info("Initialised TF-IDF logistic regression pipeline (max_features=%s)", config.max_features)
    return pipeline


def _train(model: Any, datasets: tuple[Any, Any], config: TrainingConfig) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fit the pipeline, compare against a baseline, and return metrics + metadata."""

    (train_texts, train_labels), (test_texts, test_labels) = datasets

    logger.info(
        "Training model | epochs=%s batch_size=%s train_records=%s",
        config.epochs,
        config.batch_size,
        len(train_texts),
    )

    model.fit(train_texts, train_labels)
    predictions = model.predict(test_texts)

    accuracy = float(accuracy_score(test_labels, predictions))
    macro_f1 = float(f1_score(test_labels, predictions, average="macro", zero_division=0))
    report = classification_report(test_labels, predictions, output_dict=True, zero_division=0)

    baseline = BaselineHeuristic()
    baseline.fit(train_labels)
    baseline_predictions = baseline.predict(test_texts)
    baseline_accuracy = float(accuracy_score(test_labels, baseline_predictions))
    baseline_macro_f1 = float(f1_score(test_labels, baseline_predictions, average="macro", zero_division=0))
    baseline_report = classification_report(
        test_labels,
        baseline_predictions,
        output_dict=True,
        zero_division=0,
    )

    metrics: dict[str, Any] = {
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "classes": sorted({*train_labels, *test_labels}),
        "support": len(test_labels),
        "hyperparameters": {
            "epochs": config.epochs,
            "learning_rate": config.learning_rate,
            "batch_size": config.batch_size,
            "tokenizer_max_length": config.tokenizer_max_length,
            **config.extra_hyperparameters,
        },
        "classification_report": report,
        "baseline": {
            "strategy": baseline.strategy,
            "majority_label": baseline.majority_label,
            "support_ratio": baseline.support_ratio,
            "accuracy": baseline_accuracy,
            "macro_f1": baseline_macro_f1,
            "classification_report": baseline_report,
        },
        "uplift": {
            "accuracy": accuracy - baseline_accuracy,
            "macro_f1": macro_f1 - baseline_macro_f1,
        },
    }

    logger.info("Training metrics | accuracy=%.3f macro_f1=%.3f", accuracy, macro_f1)
    return metrics, baseline.metadata()


def _persist_artifacts(model: Any, config: TrainingConfig, baseline_metadata: dict[str, Any]) -> None:
    """Persist the trained pipeline and metadata to disk."""

    model_path = config.output_dir / "model.joblib"
    metadata_path = config.output_dir / "training_metadata.json"

    dump(model, model_path)

    metadata = {
        "model_id": config.model_id,
        "framework": "scikit-learn",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifact_path": str(model_path),
        "hyperparameters": {
            "epochs": config.epochs,
            "learning_rate": config.learning_rate,
            "batch_size": config.batch_size,
            **config.extra_hyperparameters,
        },
        "baseline": baseline_metadata,
    }

    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    logger.info("Persisted model artifact to %s", model_path)


def run_training(config: TrainingConfig | None = None) -> dict[str, Any]:
    """Orchestrate the end-to-end training workflow.

    Steps:
        1. Prepare datasets (multi-threaded preprocessing optional).
        2. Initialize the feature extractor + classifier pipeline.
        3. Execute training/evaluation loops capturing metrics for governance.
        4. Persist serialised artifacts to the configured output directory.
        5. Emit metrics JSON for downstream dashboards/Model Monitor baselines.

    Returns:
        Dictionary of training and evaluation metrics.
    """

    config = config or TrainingConfig()
    config.output_dir.mkdir(parents=True, exist_ok=True)
    config.metrics_path.parent.mkdir(parents=True, exist_ok=True)

    logger.info("Running training with config: %s", config)

    with ThreadPoolExecutor(max_workers=4) as executor:
        datasets_future = executor.submit(_prepare_datasets, config)
        model_future = executor.submit(_initialize_model, config)

    datasets = datasets_future.result()
    model = model_future.result()

    metrics, baseline_metadata = _train(model, datasets, config)
    _persist_artifacts(model, config, baseline_metadata)

    config.metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    logger.info("Training complete; metrics stored at %s", config.metrics_path)
    return metrics


__all__ = ["TrainingConfig", "run_training"]
