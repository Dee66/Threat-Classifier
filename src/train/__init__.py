"""Training workflow entry points for the Threat Classifier."""

from __future__ import annotations

from .train import TrainingConfig, run_training

__all__ = ["TrainingConfig", "run_training"]
