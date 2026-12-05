import io
import json
import sys
import urllib.error
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
import provider_check as preflight


URL = "https://provider.invalid/openai/v2/chat/completions/"
TOKEN = "fixture-secret"


@pytest.fixture
def opener(monkeypatch):
    build = Mock()
    monkeypatch.setattr(preflight.urllib.request, "build_opener", build)
    return build


@pytest.mark.parametrize("url,token,expected", [
    ("", "", "MODEL_URL, MODEL_TOKEN"),
    (URL, "", "missing MODEL_TOKEN"),
    ("", TOKEN, "missing MODEL_URL"),
    ("https://u:pass@provider.invalid/chat/completions", TOKEN, "invalid MODEL_URL"),
    ("http://provider.invalid/chat/completions", TOKEN, "invalid MODEL_URL"),
    ("https://provider.invalid:bad/chat/completions", TOKEN, "invalid MODEL_URL"),
    ("https://provider.invalid/azure-complete", TOKEN, "custom chat endpoint"),
    (URL + "?key=private", TOKEN, "custom chat endpoint"),
])
def test_no_catalogue_request_for_unusable_or_custom_config(opener, url, token, expected):
    message, = preflight.check_provider(url, token, "dialogue", "judge")
    assert message.startswith("::warning::") and expected in message
    assert all(value not in message for value in (TOKEN, "pass@", "?key=", "provider.invalid"))
    opener.assert_not_called()


def test_exact_matches_same_origin_get_only(opener):
    opener.return_value.open.return_value = io.BytesIO(json.dumps({
        "data": [{"id": "Model-X"}, {"id": "Judge"}, {"id": None}],
    }).encode())
    lines = preflight.check_provider(URL, TOKEN, "model-x", "Judge")
    assert "dialogue model ID absent" in lines[0]
    assert lines[1] == "provider: judge model ID listed. Inference untested."
    (request,), kwargs = opener.return_value.open.call_args
    assert request.full_url == "https://provider.invalid/openai/v2/models"
    assert request.get_method() == "GET" and request.data is None
    assert request.get_header("Authorization") == "Bearer " + TOKEN
    assert "Authorization" not in request.headers  # never a redirectable header
    assert 0 < kwargs["timeout"] <= 10
    (handler,), _ = opener.call_args
    assert handler.redirect_request(request, None, 307, "", {}, "https://elsewhere.invalid") is None


@pytest.mark.parametrize("status", [302, 401, 403, 404, 429, 503])
def test_catalogue_http_errors_do_not_claim_inference_failure_or_leak_details(opener, status):
    opener.return_value.open.side_effect = urllib.error.HTTPError(URL, status, TOKEN, {}, None)
    message, = preflight.check_provider(URL, TOKEN, "chat", "judge")
    assert f"HTTP {status}" in message and "unverified" in message
    assert TOKEN not in message and URL not in message


@pytest.mark.parametrize("raw", [b'{', b'[]', b'{"error":"private content"}', b'x' * 2_000_001])
def test_malformed_catalogue_is_unverified(opener, raw):
    opener.return_value.open.return_value = io.BytesIO(raw)
    message, = preflight.check_provider(URL, TOKEN, "chat", "judge")
    assert message.startswith("::warning::") and "unverified" in message
    assert "private content" not in message


def test_transport_failure_is_unverified(opener):
    opener.return_value.open.side_effect = TimeoutError(TOKEN)
    message, = preflight.check_provider(URL, TOKEN, "chat", "judge")
    assert "unavailable" in message and TOKEN not in message


@pytest.mark.parametrize("endpoint", ["https://provider.invalid/custom?api-version=1",
                                      "http://localhost:3000/custom",
                                      "http://127.0.0.2/v1/chat/completions",
                                      "http://[::1]:8000/custom"])
def test_runtime_allows_custom_and_loopback_routes(endpoint):
    assert preflight.validate_endpoint(endpoint)


def test_runtime_refuses_plaintext_remote_even_if_caller_skips_validation(opener):
    request = preflight.urllib.request.Request("http://provider.invalid/custom",
                                              data=b"{}", method="POST")
    with pytest.raises(ValueError, match="invalid provider endpoint"):
        preflight.safe_open(request)
    opener.assert_not_called()
