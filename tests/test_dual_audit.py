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
