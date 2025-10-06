from __future__ import annotations

import json

import pytest

from alert_triage_classifier.data import taxonomy


@pytest.fixture(autouse=True)
def _clear_cache():
    taxonomy.load_taxonomy.cache_clear()
    yield
    taxonomy.load_taxonomy.cache_clear()


def test_load_taxonomy_uses_cache(tmp_path, monkeypatch):
    custom_default = tmp_path / "taxonomy.json"
    payload = {"tenants": ["tenant-123"], "categories": [], "severities": []}
    custom_default.write_text(json.dumps(payload), encoding="utf-8")

    monkeypatch.setattr(taxonomy, "DEFAULT_TAXONOMY_PATH", custom_default)
    first = taxonomy.load_taxonomy()
    second = taxonomy.load_taxonomy()

    assert first is second
    assert second["tenants"] == ["tenant-123"]


def test_load_taxonomy_with_explicit_path(tmp_path, monkeypatch):
    default_path = tmp_path / "default.json"
    override_path = tmp_path / "override.json"
    default_payload = {"tenants": ["tenant-001"], "categories": [], "severities": []}
    override_payload = {"tenants": ["tenant-777"], "categories": [], "severities": []}
    default_path.write_text(json.dumps(default_payload), encoding="utf-8")
    override_path.write_text(json.dumps(override_payload), encoding="utf-8")

    monkeypatch.setattr(taxonomy, "DEFAULT_TAXONOMY_PATH", default_path)
    default = taxonomy.load_taxonomy()
    override = taxonomy.load_taxonomy(override_path)

    assert default is not override
    assert default["tenants"] == ["tenant-001"]
    assert override["tenants"] == ["tenant-777"]
    assert taxonomy.load_taxonomy(override_path) is override
