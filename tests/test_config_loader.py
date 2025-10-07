from __future__ import annotations
from textwrap import dedent
import pytest
from alert_triage_classifier.config import (
    CONFIG_ENV_VAR,
    CONFIG_PATH_ENV_VAR,
    active_environment,
    clear_config_cache,
    get_config,
    load_config,
)
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def _reset_config_cache():
    clear_config_cache()
    yield
    clear_config_cache()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    monkeypatch.delenv(CONFIG_PATH_ENV_VAR, raising=False)


def test_load_config_default_environment():
    config = load_config(env="dev")

    assert config.environment == "dev"
    assert config.aws.region == "us-west-2"
    assert "sagemaker_execution" in config.aws.iam_roles
    assert config.monitoring.cloudwatch_alarm_names
    assert config.ml.training.output_path.name == "model"
    assert config.model_registry.package_group_name == "ThreatClassifierModelPackageGroup"


def test_load_config_uses_environment_variable(monkeypatch):
    monkeypatch.setenv(CONFIG_ENV_VAR, "prod")

    config = get_config()

    assert config.environment == "prod"
    assert config.aws.region == "us-east-1"


def test_load_config_missing_file_raises():
    with pytest.raises(FileNotFoundError):
        load_config(env="nonexistent")


def test_load_config_is_cached():
    first = load_config(env="dev")
    second = load_config(env="dev")

    assert first is second


def test_load_config_with_custom_path(tmp_path: Path):
    dev_config = Path("config/dev.yml").read_text(encoding="utf-8")
    custom = tmp_path / "custom.yml"
    custom.write_text(dev_config.replace("environment: dev", "environment: staging"), encoding="utf-8")

    config = load_config(env="staging", config_path=custom)

    assert config.environment == "staging"
    assert config.aws.region == "us-west-2"


def test_cost_tags_merge_finops_and_aws_tags():
    config = load_config(env="dev")

    assert config.cost_tags["Environment"] == "dev"
    assert config.cost_tags["CostCenter"] == "SEC-OPS"
    assert "Project" in config.cost_tags


def test_active_environment_defaults_to_dev(monkeypatch):
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)
    assert active_environment() == "dev"

    monkeypatch.setenv(CONFIG_ENV_VAR, "prod")
    assert active_environment() == "prod"


def test_config_path_environment_override(monkeypatch, tmp_path: Path):
    dev_config = Path("config/dev.yml").read_text(encoding="utf-8")
    custom = tmp_path / "qa.yml"
    custom.write_text(dev_config.replace("environment: dev", "environment: qa"), encoding="utf-8")

    monkeypatch.setenv(CONFIG_PATH_ENV_VAR, str(custom))

    config = get_config()

    assert config.environment == "qa"


def test_config_extends_supports_deep_merge(monkeypatch, tmp_path: Path):
    base_instance_type = load_config(env="dev").ml.inference.instance_type
    clear_config_cache()

    override = tmp_path / "qa.yml"
    override.write_text(
        dedent(
            f"""
            extends: {Path('config/dev.yml').resolve()}
            environment: qa
            ml:
              inference:
                                endpoint_name: threat-qa-endpoint
            monitoring:
                            model_monitor_schedule: threat-qa-monitor
            """
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv(CONFIG_PATH_ENV_VAR, str(override))

    config = get_config()

    assert config.environment == "qa"
    assert config.ml.inference.endpoint_name == "threat-qa-endpoint"
    assert config.ml.inference.instance_type == base_instance_type  # inherited from base config
    assert config.monitoring.model_monitor_schedule == "threat-qa-monitor"


def test_config_extends_cycle_detected(monkeypatch, tmp_path: Path):
    base = tmp_path / "base.yml"
    other = tmp_path / "other.yml"
    base.write_text("extends: other.yml\n", encoding="utf-8")
    other.write_text("extends: base.yml\n", encoding="utf-8")

    monkeypatch.setenv(CONFIG_PATH_ENV_VAR, str(base))

    with pytest.raises(ValueError, match="Circular config extends"):
        get_config()


def test_unknown_keys_are_rejected(monkeypatch, tmp_path: Path):
    override = tmp_path / "invalid.yml"
    override.write_text(
        dedent(
            f"""
            extends: {Path('config/dev.yml').resolve()}
            ml:
              unexpected_section: true
            """
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv(CONFIG_PATH_ENV_VAR, str(override))

    with pytest.raises(ValidationError) as exc_info:
        get_config()

    assert "unexpected_section" in str(exc_info.value)
