from __future__ import annotations

import pytest

from inference.schema import InferenceRequest


def test_inference_request_strips_whitespace() -> None:
    request = InferenceRequest(request_id="abc", text="   phishing email detected   ")
    assert request.text == "phishing email detected"


def test_inference_request_rejects_blank_text() -> None:
    with pytest.raises(ValueError):
        InferenceRequest(request_id="abc", text="   ")


def test_inference_request_allows_optional_metadata() -> None:
    metadata = {"tenant": "acme", "source": "dlp"}
    request = InferenceRequest(request_id="abc", text="payload", metadata=metadata)
    assert request.metadata == metadata
