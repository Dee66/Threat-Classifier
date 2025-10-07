from __future__ import annotations

import pytest
from pydantic import ValidationError

from alert_triage_classifier.config import AppConfig, InferenceSettings, load_config


def _dev_config_dict() -> dict:
    """Return a mutable dict representation of the dev config."""

    config = load_config(env="dev")
    return config.model_dump(mode="python")


def test_cost_tags_require_environment_key():
    raw = _dev_config_dict()
    raw["aws"]["cost_tags"].pop("Environment", None)

    with pytest.raises(ValidationError) as exc:
        AppConfig.model_validate(raw)

    assert "cost_tags must include an Environment key" in str(exc.value)


def test_finops_tags_require_owner_and_cost_center():
    raw = _dev_config_dict()
    raw["finops"]["tags"].pop("Owner", None)

    with pytest.raises(ValidationError) as exc:
        AppConfig.model_validate(raw)

    assert "FinOps tags missing required keys" in str(exc.value)


def test_async_prefix_required_when_async_enabled():
    raw = _dev_config_dict()
    raw["ml"]["inference"]["enable_async"] = True
    raw["ml"]["inference"]["async_output_prefix"] = None

    with pytest.raises(ValidationError) as exc:
        AppConfig.model_validate(raw)

    assert "async_output_prefix must be provided" in str(exc.value)


def test_model_artifact_key_normalizes_leading_slash():
    settings_dict = _dev_config_dict()["ml"]["inference"]
    settings = InferenceSettings(**{**settings_dict, "model_artifact_key": "/models/dev/model.tar.gz"})

    assert settings.model_artifact_key == "models/dev/model.tar.gz"


def test_step_functions_requires_allowed_tenants():
    raw = _dev_config_dict()
    raw["step_functions"]["allowed_tenants"] = []

    with pytest.raises(ValidationError) as exc:
        AppConfig.model_validate(raw)

    assert "At least one allowed tenant" in str(exc.value)
