"""Offline smoke test. Requires pytest, fastapi and httpx."""
import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest


def test_audit(monkeypatch, tmp_path, capsys):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    root = Path(__file__).resolve().parents[1] / "dual"
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.setenv("HF_TOKEN", "private-marker")
    monkeypatch.setenv("VERSE_STATE", str(tmp_path / "budget.json"))
    for name in ("gradio", "uvicorn", "app"):
        monkeypatch.setitem(sys.modules, name, Mock())
    sys.modules["gradio"].mount_gradio_app.side_effect = lambda app, *a, **kw: app
    spec = importlib.util.spec_from_file_location("audit_server", root / "server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    live = module.verse_live
    monkeypatch.setattr(live, "BUDGET", type(live.BUDGET)(tmp_path / "state.json"))
    post = Mock(return_value={"choices": [{"message": {"content": "{}"}}],
                              "usage": {"prompt_tokens": 1200, "completion_tokens": 200}})
    monkeypatch.setattr(live, "_post", post)
    client = TestClient(module.server)
    url = "/api/verse/turn?private-marker"
    capsys.readouterr()
    response = client.post(url, json={"prompt": "You are ASCI private-marker"})
    assert response.status_code == 200
    assert client.post(url, content=b"bad").status_code == 400
    assert client.post(url, content=b"x" * 160001).status_code == 413
    assert client.post("/astra/private-marker").status_code == 404
    post.assert_called_once()
    lines = capsys.readouterr().out
    assert "private-marker" not in lines
    events = [json.loads(line) for line in lines.splitlines()]
    assert [e["status"] for e in events] == [200, 400, 413, 404]
    assert events[0]["id"] == response.headers["X-Dual-Request-ID"]
    assert events[0]["prompt_tokens"] + events[0]["completion_tokens"] == 1400
    assert all("attempted" not in event for event in events[1:])


def load_server(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    root = Path(__file__).resolve().parents[1] / "dual"
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    monkeypatch.setenv("VERSE_STATE", str(tmp_path / "budget.json"))
    for name in ("gradio", "uvicorn", "app"):
        monkeypatch.setitem(sys.modules, name, Mock())
    sys.modules["gradio"].mount_gradio_app.side_effect = lambda app, *a, **kw: app
    spec = importlib.util.spec_from_file_location("audit_server", root / "server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    live = module.verse_live
    monkeypatch.setattr(live, "BUDGET", type(live.BUDGET)(tmp_path / "state.json"))
    return live, TestClient(module.server)


def test_an_outage_answers_503_and_a_malformed_reply_answers_502(monkeypatch, tmp_path):
    live, client = load_server(monkeypatch, tmp_path)
    body = {"prompt": "You are ASCI, one of two"}

    def timeout(payload, token):
        raise TimeoutError("timed out")
    monkeypatch.setattr(live, "_post", timeout)
    down = client.post("/api/verse/turn", json=body)
    assert (down.status_code, down.json()["code"]) == (503, "provider_down")

    monkeypatch.setattr(live, "_post", lambda payload, token: {"choices": [{"message": {"content": "no json"}}]})
    bad = client.post("/api/verse/turn", json=body)
    assert (bad.status_code, bad.json()["code"]) == (502, "bad_reply")


def test_the_visitor_limit_cannot_be_dodged_with_a_forged_forwarded_header(monkeypatch, tmp_path):
    live, client = load_server(monkeypatch, tmp_path)
    monkeypatch.setattr(live, "IP_CALLS", 2)
    monkeypatch.setattr(live, "_post", lambda payload, token: {"choices": [{"message": {"content": "{}"}}]})
    codes = [client.post("/api/verse/turn", json={"prompt": "You are ASCI, one of two"},
                         headers={"X-Forwarded-For": f"5.5.5.{n}, 1.2.3.4"}).status_code for n in range(3)]
    assert codes == [200, 200, 429]
