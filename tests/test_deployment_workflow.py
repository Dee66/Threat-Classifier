from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List

import pytest

from alert_triage_classifier.config import AppConfig

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODULE_PATH = ROOT / "scripts" / "deployment_workflow.py"
SPEC = importlib.util.spec_from_file_location("deployment_workflow", MODULE_PATH)
if SPEC is None or SPEC.loader is None:  # pragma: no cover - defensive guard
    raise RuntimeError("Unable to load deployment workflow module")
workflow = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(workflow)


@pytest.fixture()
def config() -> AppConfig:
    return SimpleNamespace(  # type: ignore[return-value]
        environment="dev",
        aws=SimpleNamespace(account_id="123456789012", region="us-east-1"),
        storage=SimpleNamespace(model_artifacts_bucket="threat-artifacts", kms_key_id="arn:aws:kms:us-east-1:123456789012:key/test"),
        ml=SimpleNamespace(
            inference=SimpleNamespace(model_artifact_key="models/dev/model.tar.gz"),
            training=SimpleNamespace(metrics_path_obj=Path("/nonexistent/metrics.json")),
        ),
    )


def test_deploy_stack_dry_run(monkeypatch: pytest.MonkeyPatch, config: AppConfig, tmp_path: Path) -> None:
    captured: dict[str, Any] = {}

    def fake_package_artifacts(app_config: AppConfig, *, upload: bool, register: bool) -> tuple[Path, None]:
        captured["package_config"] = app_config
        captured["upload"] = upload
        captured["register"] = register
        return (tmp_path / "model.tar.gz", None)

    def fake_synthesize(app_config: AppConfig) -> None:
        captured["synth_config"] = app_config

    monkeypatch.setattr(workflow, "_package_artifacts", fake_package_artifacts)
    monkeypatch.setattr(workflow, "synthesize_stack", fake_synthesize)
    monkeypatch.setattr(workflow, "_run_subprocess", pytest.fail)

    stack_id = workflow.deploy_stack(config, upload=False, execute=False)

    assert stack_id == "ThreatClassifierStack-dev"
    assert captured["package_config"] is config
    assert captured["upload"] is False
    assert captured["register"] is False
    assert captured["synth_config"] is config


def test_deploy_stack_requires_confirmation(monkeypatch: pytest.MonkeyPatch, config: AppConfig, tmp_path: Path) -> None:
    monkeypatch.setattr(workflow, "_package_artifacts", lambda *_args, **_kwargs: (tmp_path / "model.tar.gz", None))
    monkeypatch.setattr(workflow, "synthesize_stack", lambda *_args, **_kwargs: None)

    with pytest.raises(RuntimeError) as excinfo:
        workflow.deploy_stack(config, upload=True, execute=True)

    assert "THREAT_DEPLOY_CONFIRM" in str(excinfo.value)


def test_deploy_stack_executes_when_confirmed(monkeypatch: pytest.MonkeyPatch, config: AppConfig, tmp_path: Path) -> None:
    monkeypatch.setattr(workflow, "_package_artifacts", lambda *_args, **_kwargs: (tmp_path / "model.tar.gz", None))
    monkeypatch.setattr(workflow, "synthesize_stack", lambda *_args, **_kwargs: None)

    recorded: List[List[str]] = []

    def fake_run(command: List[str]) -> None:
        recorded.append(command)

    monkeypatch.setenv(workflow.DEPLOY_CONFIRM_ENV, "I_UNDERSTAND_THE_COST")
    monkeypatch.setattr(workflow, "_run_subprocess", fake_run)

    stack_id = workflow.deploy_stack(config, upload=True, execute=True)

    assert recorded == [["npx", "cdk", "deploy", stack_id, "--require-approval", "never"]]


def test_destroy_stack_requires_confirmation(monkeypatch: pytest.MonkeyPatch, config: AppConfig) -> None:
    monkeypatch.setattr(workflow, "synthesize_stack", lambda *_args, **_kwargs: None)

    with pytest.raises(RuntimeError) as excinfo:
        workflow.destroy_stack(config, execute=True)

    assert "THREAT_DESTROY_CONFIRM" in str(excinfo.value)


def test_destroy_stack_executes_when_confirmed(monkeypatch: pytest.MonkeyPatch, config: AppConfig) -> None:
    monkeypatch.setattr(workflow, "synthesize_stack", lambda *_args, **_kwargs: None)

    recorded: List[List[str]] = []

    def fake_run(command: List[str]) -> None:
        recorded.append(command)

    monkeypatch.setenv(workflow.DESTROY_CONFIRM_ENV, "I_UNDERSTAND_THE_RISKS")
    monkeypatch.setenv(workflow.CDK_BIN_ENV, "npm")
    monkeypatch.setattr(workflow, "_run_subprocess", fake_run)

    stack_id = workflow.destroy_stack(config, execute=True)

    assert stack_id == "ThreatClassifierStack-dev"
    assert recorded == [["npm", "cdk", "destroy", stack_id, "--force"]]

