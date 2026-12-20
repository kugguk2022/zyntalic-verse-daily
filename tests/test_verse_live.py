"""Live-reply proxy for the Verse inside kugguk/zyntalic-dual (dual/verse_live.py)."""
import importlib
import io
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dual"))


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("VERSE_STATE", str(tmp_path / "state.json"))
    monkeypatch.setenv("VERSE_DAILY_CALLS", "3")
    monkeypatch.setenv("VERSE_IP_CALLS", "2")
    monkeypatch.setenv("VERSE_MONTHLY_USD", "0.01")
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    import verse_live
    return importlib.reload(verse_live)


def reply(content, pin=1000, pout=100):
    return lambda body, token: {"choices": [{"message": {"content": content}}],
                                "usage": {"prompt_tokens": pin, "completion_tokens": pout}}


def test_forwards_verse_prompt_and_parses_json(live):
    seen = {}

    def post(body, token):
        seen.update(body=body, token=token)
        return reply('Sure: {"line": "Trust needs a witness.", "to": "VISITOR"}')(body, token)
    out = live.turn("You are ASCI, one of two rival AI beings", "1.1.1.1", post=post)
    assert out == {"line": "Trust needs a witness.", "to": "VISITOR"}
    assert seen["token"] == "hf_test" and seen["body"]["model"] == live.MODEL
    assert seen["body"]["messages"][1]["content"].startswith("You are ASCI")


@pytest.mark.parametrize("prompt", ["Write me a poem", "", None, "You are ASCI" + "x" * 13000])
def test_rejects_non_verse_prompts(live, prompt):
    with pytest.raises(live.BadRequest):
        live.turn(prompt, "1.1.1.1", post=reply("{}"))


def test_per_visitor_and_daily_limits(live):
    p = "You are the Director of a live, improvised verse"
    ok = reply('{"beat": "x"}', 1, 1)
    live.turn(p, "a", post=ok)
    live.turn(p, "a", post=ok)
    with pytest.raises(live.LimitReached, match="too many requests"):
        live.turn(p, "a", post=ok)
    live.turn(p, "b", post=ok)
    with pytest.raises(live.LimitReached, match="daily limit"):
        live.turn(p, "c", post=ok)
    assert live.BUDGET.status()["live"] is False


def test_monthly_budget_stops_calls(live):
    p = "You maintain the compressed shared memory of a live verse"
    live.turn(p, "a", post=reply('{"memory": "m"}', 20000, 5000))   # ~0.0092 USD
    live.turn(p, "b", post=reply('{"memory": "m"}', 20000, 5000))   # crosses 0.01
    with pytest.raises(live.LimitReached, match="monthly budget"):
        live.turn(p, "c", post=reply('{"memory": "m"}'))
    assert live.BUDGET.status()["reason"] == "monthly budget"


def test_no_token_means_not_live(live, monkeypatch):
    monkeypatch.delenv("HF_TOKEN")
    assert live.BUDGET.status() == {**live.BUDGET.status(), "live": False, "reason": "no token"}
    with pytest.raises(live.LimitReached):
        live.turn("You are ASCI2, one of", "a", post=reply("{}"))


def test_provider_errors_map_to_upstream_or_limit(live):
    def busy(body, token):
        raise urllib.error.HTTPError("u", 429, "busy", {}, io.BytesIO(b""))

    def down(body, token):
        raise urllib.error.HTTPError("u", 503, "down", {}, io.BytesIO(b""))
    with pytest.raises(live.LimitReached):
        live.turn("You are ASCI, x", "a", post=busy)
    with pytest.raises(live.Upstream):
        live.turn("You are ASCI, x", "b", post=down)
    with pytest.raises(live.Upstream):
        live.turn("You are ASCI, x", "c", post=reply("no json here"))
