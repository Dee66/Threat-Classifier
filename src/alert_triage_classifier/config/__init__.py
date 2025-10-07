from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONFIG_ENV_VAR = "THREAT_ENV"
CONFIG_PATH_ENV_VAR = "THREAT_CONFIG_PATH"
DEFAULT_ENVIRONMENT = "dev"
_CONFIG_ROOT = Path(__file__).resolve().parents[3] / "config"


def _deep_merge_dict(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged: Dict[str, Any] = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_raw_config(path: Path, seen: set[Path] | None = None) -> Dict[str, Any]:
    resolved = path.resolve()
    tracker = seen or set()
    if resolved in tracker:
        msg = f"Circular config extends detected at: {resolved}"
        raise ValueError(msg)
    tracker.add(resolved)

    if not resolved.exists():
        msg = f"Config file not found: {resolved}"
        raise FileNotFoundError(msg)

    raw: Dict[str, Any] = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
    extends = raw.pop("extends", None)

    if extends:
        extends_path = Path(extends)
        if not extends_path.is_absolute():
            extends_path = resolved.parent / extends_path
        parent = _load_raw_config(extends_path, tracker)
        raw = _deep_merge_dict(parent, raw)

    tracker.remove(resolved)
    return raw


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AwsConfig(StrictBaseModel):
    account_id: str = Field(pattern=r"^\d{12}$")
    region: str = Field(pattern=r"^[a-z]{2}-[a-z]+-\d$")
    iam_roles: Dict[str, str]
    kms_key_alias: str
    cost_tags: Dict[str, str]

    @field_validator("iam_roles")
    @classmethod
    def _validate_iam_roles(cls, value: Dict[str, str]) -> Dict[str, str]:
        if not value:
            msg = "iam_roles must include at least one role mapping"
            raise ValueError(msg)
        return value

    @field_validator("kms_key_alias")
    @classmethod
    def _validate_kms_alias(cls, value: str) -> str:
        if not value.startswith("alias/"):
            msg = "kms_key_alias must reference an alias/* value"
            raise ValueError(msg)
        return value

    @field_validator("cost_tags")
    @classmethod
    def _validate_cost_tags(cls, value: Dict[str, str]) -> Dict[str, str]:
        if "Environment" not in value:
            msg = "cost_tags must include an Environment key for FinOps reporting"
            raise ValueError(msg)
        return value


class NetworkingConfig(StrictBaseModel):
    vpc_id: str = Field(pattern=r"^vpc-[a-z0-9]+$")
    private_subnet_ids: list[str]
    security_group_ids: list[str]

    @field_validator("private_subnet_ids", "security_group_ids")
    @classmethod
    def _ensure_non_empty(cls, value: list[str]) -> list[str]:
        if not value:
            msg = "Networking lists must not be empty to guarantee VPC-only deployments"
            raise ValueError(msg)
        return value


class StorageConfig(StrictBaseModel):
    data_bucket: str
    feature_store_bucket: str
    model_artifacts_bucket: str
    logs_bucket: str
    kms_key_id: str
    lifecycle_retention_days: int = Field(default=90, gt=0, le=365)
    enable_intelligent_tiering: bool = True
    transition_to_ia_days: int = Field(default=30, gt=0)
    transition_to_glacier_days: int = Field(default=60, gt=0)
    delete_incomplete_multipart_days: int = Field(default=7, gt=0)

    @field_validator("data_bucket", "feature_store_bucket", "model_artifacts_bucket", "logs_bucket")
    @classmethod
    def _validate_bucket_name(cls, value: str) -> str:
        if not value or " " in value:
            msg = "S3 bucket names must be lower-case without spaces"
            raise ValueError(msg)
        return value

    @field_validator("kms_key_id")
    @classmethod
    def _validate_kms_key(cls, value: str) -> str:
        if ":key/" not in value:
            msg = "kms_key_id must be a full KMS key ARN"
            raise ValueError(msg)
        return value


class MonitoringConfig(StrictBaseModel):
    model_monitor_schedule: str
    cloudwatch_alarm_names: list[str]
    sns_topics: Dict[str, str]
    eventbridge_bus: str
    cloudtrail_enabled: bool = True
    cloudtrail_log_retention_days: int = Field(default=90, gt=0, le=365)
    cloudtrail_include_management_events: bool = True
    cloudtrail_include_data_events: bool = True
    cloudtrail_enable_s3_data_events: bool = True
    cloudtrail_enable_stepfunctions_events: bool = True

    @field_validator("cloudwatch_alarm_names")
    @classmethod
    def _ensure_alarm_names(cls, value: list[str]) -> list[str]:
        if not value:
            msg = "At least one CloudWatch alarm must be defined"
            raise ValueError(msg)
        return value

    @field_validator("sns_topics")
    @classmethod
    def _ensure_topics(cls, value: Dict[str, str]) -> Dict[str, str]:
        if not value:
            msg = "sns_topics cannot be empty"
            raise ValueError(msg)
        return value


class FinOpsConfig(StrictBaseModel):
    cost_center: str
    budget_threshold_usd: float = Field(gt=0)
    tags: Dict[str, str]
    shutdown_schedule: str = "cron(0 20 ? * MON-FRI *)"
    restart_schedule: str = "cron(0 8 ? * MON-FRI *)"
    auto_shutdown_enabled: bool = True

    @field_validator("tags")
    @classmethod
    def _validate_finops_tags(cls, value: Dict[str, str]) -> Dict[str, str]:
        required = {"Owner", "Environment", "CostCenter"}
        if not required.issubset(value):
            missing = ", ".join(sorted(required - set(value)))
            msg = f"FinOps tags missing required keys: {missing}"
            raise ValueError(msg)
        return value


class TrainingSettings(StrictBaseModel):
    model_id: str
    output_dir: str
    metrics_path: str
    epochs: int = Field(gt=0)
    learning_rate: float = Field(gt=0)
    batch_size: int = Field(gt=0)
    tokenizer_max_length: int = Field(gt=0)
    use_multiprocessing: bool
    instance_type: str
    volume_size_gb: int = Field(gt=0)
    max_runtime_sec: int = Field(gt=0)

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir)

    @property
    def metrics_path_obj(self) -> Path:
        return Path(self.metrics_path)


class InferenceSettings(StrictBaseModel):
    endpoint_name: str
    instance_type: str
    initial_instance_count: int = Field(gt=0)
    data_capture_percentage: int = Field(ge=0, le=100)
    enable_async: bool
    model_artifact_key: str
    model_package_arn: str | None = None
    container_image_uri: str
    async_output_prefix: str | None = None

    @field_validator("model_artifact_key")
    @classmethod
    def _validate_model_artifact_key(cls, value: str) -> str:
        if value.startswith("s3://"):
            msg = "model_artifact_key must be a key within the model artifacts bucket, not a full S3 URI"
            raise ValueError(msg)
        if value.strip() == "":
            msg = "model_artifact_key cannot be empty"
            raise ValueError(msg)
        return value.lstrip("/")

    @field_validator("container_image_uri")
    @classmethod
    def _validate_container_image(cls, value: str) -> str:
        if ".amazonaws.com/" not in value:
            msg = "container_image_uri must point to an ECR image URI"
            raise ValueError(msg)
        return value

    @field_validator("async_output_prefix")
    @classmethod
    def _validate_async_prefix(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if value.startswith("s3://"):
            msg = "async_output_prefix should be a prefix, not a full S3 URI"
            raise ValueError(msg)
        return value.strip("/")

    @field_validator("model_package_arn")
    @classmethod
    def _validate_model_package_arn(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not value.startswith("arn:aws:sagemaker:"):
            msg = "model_package_arn must be a valid SageMaker Model Package ARN"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _ensure_async_prefix_present(self) -> "InferenceSettings":
        if self.enable_async and not self.async_output_prefix:
            msg = "async_output_prefix must be provided when async inference is enabled"
            raise ValueError(msg)
        return self


class DataSourcesConfig(StrictBaseModel):
    taxonomy_s3_uri: str
    baseline_s3_uri: str

    @field_validator("taxonomy_s3_uri", "baseline_s3_uri")
    @classmethod
    def _validate_s3_uri(cls, value: str) -> str:
        if not value.startswith("s3://"):
            msg = "Data source locations must be S3 URIs"
            raise ValueError(msg)
        return value


class MlConfig(StrictBaseModel):
    model_package_group: str
    feature_group_name: str
    offline_store_s3_uri: str
    training: TrainingSettings
    inference: InferenceSettings
    data_sources: DataSourcesConfig

    @field_validator("offline_store_s3_uri")
    @classmethod
    def _validate_offline_store_uri(cls, value: str) -> str:
        if not value.startswith("s3://"):
            msg = "offline_store_s3_uri must be an S3 URI"
            raise ValueError(msg)
        return value


class ModelRegistrySettings(StrictBaseModel):
    package_group_name: str
    approval_status: Literal["Approved", "PendingManualApproval", "Rejected"] = "PendingManualApproval"
    description: str | None = None


class StepFunctionsConfig(StrictBaseModel):
    state_machine_name: str
    result_queue_name: str
    dead_letter_queue_name: str
    log_retention_days: int = Field(gt=0, le=365)
    result_retention_days: int = Field(gt=0, le=14)
    poll_interval_seconds: int = Field(gt=0, le=300)
    invocation_timeout_seconds: int = Field(gt=0, le=600)
    payload_size_kb_limit: int = Field(gt=0, le=2048)
    tracing_enabled: bool = True
    allowed_tenants: list[str] = Field(default_factory=list)

    @field_validator("state_machine_name", "result_queue_name", "dead_letter_queue_name")
    @classmethod
    def _validate_names(cls, value: str) -> str:
        if not value or value.strip() == "":
            msg = "Step Functions resource names must be non-empty"
            raise ValueError(msg)
        return value

    @field_validator("allowed_tenants")
    @classmethod
    def _validate_allowed_tenants(cls, value: list[str]) -> list[str]:
        if not value:
            msg = "At least one allowed tenant must be defined to enforce routing guardrails"
            raise ValueError(msg)
        return value


class AppConfig(StrictBaseModel):
    environment: str = Field(pattern=r"^[a-z0-9-]+$")
    aws: AwsConfig
    networking: NetworkingConfig
    storage: StorageConfig
    monitoring: MonitoringConfig
    finops: FinOpsConfig
    ml: MlConfig
    model_registry: ModelRegistrySettings
    step_functions: StepFunctionsConfig

    @model_validator(mode="after")
    def _ensure_vpc_only(self) -> "AppConfig":
        if not self.networking.private_subnet_ids:
            msg = "At least one private subnet is required for secure SageMaker jobs"
            raise ValueError(msg)
        return self

    @property
    def cost_tags(self) -> Dict[str, str]:
        return {**self.aws.cost_tags, **self.finops.tags}


@lru_cache(maxsize=8)
def _load_from_path(config_path: str) -> AppConfig:
    path = Path(config_path).resolve()
    raw = _load_raw_config(path)
    raw.setdefault("environment", path.stem)
    return AppConfig.model_validate(raw)


def _resolve_path(env: str | None, config_path: str | None) -> tuple[str, Path]:
    if config_path:
        path = Path(config_path)
        if not path.is_absolute():
            path = (_CONFIG_ROOT / path).resolve()
        env_name = env or path.stem
        return env_name, path

    env_name = (env or os.getenv(CONFIG_ENV_VAR) or DEFAULT_ENVIRONMENT).lower()
    candidate = _CONFIG_ROOT / f"{env_name}.yml"
    return env_name, candidate.resolve()


def load_config(env: str | None = None, *, config_path: str | Path | None = None) -> AppConfig:
    override_path = os.getenv(CONFIG_PATH_ENV_VAR)
    explicit_path = str(config_path) if config_path else override_path
    _, path = _resolve_path(env, explicit_path)
    return _load_from_path(str(path))


def get_config() -> AppConfig:
    return load_config()


def clear_config_cache() -> None:
    _load_from_path.cache_clear()


def active_environment() -> str:
    env_name, _ = _resolve_path(None, None)
    return env_name


__all__ = [
    "AppConfig",
    "AwsConfig",
    "NetworkingConfig",
    "StorageConfig",
    "MonitoringConfig",
    "FinOpsConfig",
    "MlConfig",
    "ModelRegistrySettings",
    "StepFunctionsConfig",
    "TrainingSettings",
    "InferenceSettings",
    "DataSourcesConfig",
    "CONFIG_ENV_VAR",
    "CONFIG_PATH_ENV_VAR",
    "DEFAULT_ENVIRONMENT",
    "load_config",
    "get_config",
    "clear_config_cache",
    "active_environment",
]
