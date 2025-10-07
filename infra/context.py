"""Shared infrastructure context helpers."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Mapping

import aws_cdk as cdk
from alert_triage_classifier.config import AppConfig


@dataclass(frozen=True)
class StackContext:
    """Logical environment metadata derived from the shared configuration."""

    app_config: AppConfig
    application_name: str = "ThreatClassifier"

    def tags(self) -> Mapping[str, str]:
        tags = dict(self.app_config.cost_tags)
        tags.setdefault("App", self.application_name)
        tags.setdefault("Env", self.app_config.environment)
        tags.setdefault("Owner", tags.get("Owner", "ThreatClassifierTeam"))
        return tags

    @property
    def environment(self) -> str:
        return self.app_config.environment

    @property
    def networking(self):
        return self.app_config.networking

    @property
    def storage(self):
        return self.app_config.storage

    @property
    def monitoring(self):
        return self.app_config.monitoring

    @property
    def finops(self):
        return self.app_config.finops

    @property
    def ml(self):
        return self.app_config.ml

    @property
    def aws(self):
        return self.app_config.aws

    @property
    def step_functions(self):
        return self.app_config.step_functions


class StatusEmitter:
    """Utility that logs and annotates CDK synthesis progress."""

    def __init__(self, stack: cdk.Stack, logger: logging.Logger | None = None) -> None:
        self._stack = stack
        self._logger = logger or logging.getLogger(stack.__class__.__name__)

    def signal(self, phase: str, message: str) -> None:
        entry = f"[{phase}] {message}"
        self._logger.info(entry)
        cdk.Annotations.of(self._stack).add_info(entry)
