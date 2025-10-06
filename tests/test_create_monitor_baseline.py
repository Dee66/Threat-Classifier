from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

# Ensure the project root is importable when pytest runs from a Poetry-managed venv.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import scripts.create_monitor_baseline as baseline
from alert_triage_classifier.config import AppConfig


def test_parse_s3_uri_valid() -> None:
    bucket, key = baseline.parse_s3_uri("s3://example-bucket/path/to/file.csv")
    assert bucket == "example-bucket"
    assert key == "path/to/file.csv"


@pytest.mark.parametrize(
    "uri",
    ["https://example.com/object", "s3:///missing/bucket", "s3://bucket"],
)
def test_parse_s3_uri_invalid(uri: str) -> None:
    with pytest.raises(ValueError):
        baseline.parse_s3_uri(uri)


@pytest.mark.parametrize(
    ("dataset_key", "expected"),
    [
        ("path/to/file.csv", "path/to"),
        ("folder/", "folder"),
        ("file.csv", ""),
    ],
)
def test_baseline_prefix(dataset_key: str, expected: str) -> None:
    assert baseline.baseline_prefix(dataset_key) == expected


def test_ensure_baseline_dataset_uploads(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    uploaded: dict[str, Any] = {}

    class FakeBotoSession:
        def client(self, service_name: str):
            assert service_name == "s3"

            class FakeClient:
                def upload_file(self, filename: str, bucket: str, key: str) -> None:
                    uploaded["filename"] = filename
                    uploaded["bucket"] = bucket
                    uploaded["key"] = key

            return FakeClient()

    class FakeSession:
        boto_session = FakeBotoSession()

    dataset_path = tmp_path / "baseline.csv"
    dataset_path.write_text("id,value\n1,foo\n", encoding="utf-8")

    session = FakeSession()

    baseline.ensure_baseline_dataset(session, dataset_path, "s3://my-bucket/baseline/data.csv")

    assert uploaded["filename"] == str(dataset_path)
    assert uploaded["bucket"] == "my-bucket"
    assert uploaded["key"] == "baseline/data.csv"


def test_run_baseline_job_uses_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, Any] = {}

    class FakeMonitor:
        def __init__(self, **kwargs: Any) -> None:
            calls.update(kwargs)

        def suggest_baseline(self, **kwargs: Any) -> None:
            calls["suggest_kwargs"] = kwargs

    def fake_default_monitor(**kwargs: Any) -> FakeMonitor:
        return FakeMonitor(**kwargs)

    monkeypatch.setattr(baseline, "DefaultModelMonitor", fake_default_monitor)

    session = SimpleNamespace()
    config = cast(
        AppConfig,
        SimpleNamespace(
        aws=SimpleNamespace(iam_roles={"monitoring_role": "arn:aws:iam::123:role/monitor"}),
        environment="dev",
        ),
    )

    baseline.run_baseline_job(
        session=session,
        config=config,
        dataset_uri="s3://bucket/path/data.csv",
        output_prefix="bucket/path",
    )

    assert calls["role"] == "arn:aws:iam::123:role/monitor"
    assert calls["instance_type"] == "ml.m5.large"
    suggest = calls["suggest_kwargs"]
    assert suggest["baseline_dataset"] == "s3://bucket/path/data.csv"
    assert suggest["output_s3_uri"] == "s3://bucket/path"
    assert suggest["wait"] is True
    assert suggest["job_name"].startswith("dev-")