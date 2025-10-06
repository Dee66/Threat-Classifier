from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from alert_triage_classifier import cli


@pytest.fixture()
def dummy_config() -> SimpleNamespace:
    storage = SimpleNamespace(
        model_artifacts_bucket="threat-dev-model-artifacts",
        kms_key_id="arn:aws:kms:us-east-1:123456789012:key/abc123",
    )
    aws = SimpleNamespace(region="us-east-1")
    training = SimpleNamespace(output_dir="/tmp/training-output")
    inference = SimpleNamespace(model_artifact_key="models/model.tar.gz")
    ml = SimpleNamespace(training=training, inference=inference)
    cost_tags = {"Environment": "dev"}
    return SimpleNamespace(environment="dev", storage=storage, aws=aws, ml=ml, cost_tags=cost_tags)


def test_package_cli_skips_upload(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, dummy_config: SimpleNamespace) -> None:
    source_dir = tmp_path / "artifacts"
    output_path = tmp_path / "dist" / "model.tar.gz"

    monkeypatch.setattr(cli, "get_config", lambda: dummy_config)
    monkeypatch.setattr(cli, "resolve_package_source_dir", lambda config, explicit: source_dir)
    monkeypatch.setattr(cli, "packaging_default_output_path", lambda config: output_path)

    captured: dict[str, Path] = {}

    def fake_build(src: Path, dest: Path) -> Path:
        captured["source"] = src
        captured["dest"] = dest
        return dest

    upload_called = {}

    monkeypatch.setattr(cli, "build_model_tarball", fake_build)
    monkeypatch.setattr(cli, "upload_to_s3", lambda *args, **kwargs: upload_called.setdefault("called", True))
    monkeypatch.delenv(cli.PACKAGE_UPLOAD_ENV, raising=False)

    cli.package()

    assert captured["source"] == source_dir
    assert captured["dest"] == output_path
    assert "called" not in upload_called


def test_package_cli_with_upload(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, dummy_config: SimpleNamespace) -> None:
    source_override = (tmp_path / "custom" / "artifacts").resolve()
    output_override = (tmp_path / "custom" / "model.tar.gz").resolve()
    s3_key_override = "/promotions/2025-10-06/model.tar.gz"

    monkeypatch.setenv(cli.PACKAGE_UPLOAD_ENV, "true")
    monkeypatch.setenv(cli.PACKAGE_SOURCE_DIR_ENV, str(source_override))
    monkeypatch.setenv(cli.PACKAGE_OUTPUT_PATH_ENV, str(output_override))
    monkeypatch.setenv(cli.PACKAGE_S3_KEY_ENV, s3_key_override)

    monkeypatch.setattr(cli, "get_config", lambda: dummy_config)

    def fake_resolve(config, explicit):
        assert explicit == source_override
        return explicit

    monkeypatch.setattr(cli, "resolve_package_source_dir", fake_resolve)

    def fake_build(src: Path, dest: Path) -> Path:
        assert src == source_override
        assert dest == output_override
        return dest

    upload_params: dict[str, object] = {}

    def fake_upload(tarball: Path, *, config, s3_key: str) -> None:  # type: ignore[no-untyped-def]
        upload_params["tarball"] = tarball
        upload_params["config"] = config
        upload_params["s3_key"] = s3_key

    monkeypatch.setattr(cli, "build_model_tarball", fake_build)
    monkeypatch.setattr(cli, "upload_to_s3", fake_upload)

    cli.package()

    assert upload_params["tarball"] == output_override
    assert upload_params["config"] is dummy_config
    assert upload_params["s3_key"] == s3_key_override.lstrip("/")