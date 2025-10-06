from __future__ import annotations

import tarfile
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

import alert_triage_classifier.packaging.artifacts as packaging_module
from alert_triage_classifier.config import AppConfig
from alert_triage_classifier.packaging import (
    build_model_tarball,
    default_output_path,
    upload_to_s3,
)


def test_build_model_tarball_includes_all_files(tmp_path):
    source_dir = tmp_path / "artifacts"
    source_dir.mkdir()
    (source_dir / "model.joblib").write_text("binary", encoding="utf-8")
    (source_dir / "code").mkdir()
    (source_dir / "code" / "inference.py").write_text("print('hi')\n", encoding="utf-8")

    output_path = tmp_path / "model.tar.gz"
    result = build_model_tarball(source_dir, output_path)

    assert result == output_path
    assert output_path.exists()

    with tarfile.open(output_path, "r:gz") as archive:
        members = set(archive.getnames())

    assert "./model.joblib" in members or "model.joblib" in members
    assert "./code/inference.py" in members or "code/inference.py" in members


def test_build_model_tarball_raises_when_directory_empty(tmp_path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(ValueError):
        build_model_tarball(empty_dir, tmp_path / "model.tar.gz")


def test_build_model_tarball_missing_directory(tmp_path):
    missing_dir = tmp_path / "missing"

    with pytest.raises(FileNotFoundError):
        build_model_tarball(missing_dir, tmp_path / "model.tar.gz")


def test_default_output_path_uses_environment():
    cfg = cast(AppConfig, SimpleNamespace(environment="qa"))
    expected = Path("dist/qa/model.tar.gz").resolve()

    assert default_output_path(cfg) == expected


def test_upload_to_s3_uses_encryption_and_tags(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    artifact_path = tmp_path / "model.tar.gz"
    artifact_path.write_bytes(b"abc")

    storage = SimpleNamespace(model_artifacts_bucket="threat-test-artifacts", kms_key_id="arn:aws:kms:us-east-1:123456789012:key/abcd")
    aws = SimpleNamespace(region="us-east-1")
    config = cast(AppConfig, SimpleNamespace(storage=storage, aws=aws, cost_tags={"Environment": "qa", "Owner": "ml"}))

    captured: dict[str, object] = {}

    class FakeS3Client:
        def upload_file(self, filename: str, bucket: str, key: str, ExtraArgs: dict[str, str]):  # noqa: N803 - AWS API expects caps
            captured["filename"] = filename
            captured["bucket"] = bucket
            captured["key"] = key
            captured["extra_args"] = ExtraArgs

    class FakeSession:
        def __init__(self, region_name: str):
            captured["region"] = region_name

        def client(self, service_name: str):
            assert service_name == "s3"
            return FakeS3Client()

    monkeypatch.setattr(packaging_module.boto3.session, "Session", FakeSession)

    upload_to_s3(artifact_path, config=config, s3_key="models/qa/model.tar.gz")

    assert captured["filename"] == str(artifact_path)
    assert captured["bucket"] == "threat-test-artifacts"
    assert captured["key"] == "models/qa/model.tar.gz"

    extra = cast(dict[str, str], captured["extra_args"])
    assert extra["ServerSideEncryption"] == "aws:kms"
    assert extra["SSEKMSKeyId"] == storage.kms_key_id
    tagging = set(extra["Tagging"].split("&"))
    assert tagging == {"Environment=qa", "Owner=ml"}
