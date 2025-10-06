from __future__ import annotations

import pytest
from alert_triage_classifier import cli


@pytest.mark.parametrize(
    "fn",
    [cli.deploy, cli.teardown],
)
def test_cli_placeholders_raise(fn) -> None:
    with pytest.raises(NotImplementedError):
        fn()


def test_cli_train_surface_not_implemented(monkeypatch) -> None:
    captured_config = {}

    def _fake_run_training(config) -> None:  # pragma: no cover - simple stub
        captured_config["config"] = config
        raise NotImplementedError("training stub")

    monkeypatch.setattr(cli, "run_training", _fake_run_training)

    with pytest.raises(NotImplementedError):
        cli.train()

    assert captured_config["config"].model_id == "distilbert-base-uncased"
