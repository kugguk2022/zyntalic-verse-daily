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


P = "You are ASCI, one of two rival AI beings"


def test_in_flight_calls_count_against_the_monthly_cap(live):
    # Nothing has been charged yet, but every admitted call holds a reservation until it settles.
    reserve = live.reserve_for(P)
    assert reserve > 0
    admitted = 0
    for n in range(400):
        try:
            live.BUDGET.take(f"ip{n}", reserve)      # a different visitor each time: only the cap can stop these
            admitted += 1
        except live.LimitReached as e:
            assert "monthly budget" in str(e) or "daily limit" in str(e)
            break
    assert admitted >= 1
    assert live.BUDGET.usd + live.BUDGET.pending <= live.MONTHLY_USD


def test_a_call_that_would_cross_the_cap_is_refused_before_it_is_sent(live, monkeypatch):
    monkeypatch.setattr(live, "DAILY_CALLS", 10_000)
    live.BUDGET.status()                                              # start this month's ledger
    live.BUDGET.usd = live.MONTHLY_USD - live.reserve_for(P) / 2      # less than one call left
    sent = []
    with pytest.raises(live.LimitReached, match="monthly budget"):
        live.turn(P, "a", post=lambda body, token: sent.append(body))
    assert sent == []
    assert live.BUDGET.status()["reason"] == "monthly budget"


def test_reservation_is_held_during_the_call_and_replaced_by_the_real_cost(live):
    seen = {}

    def post(body, token):
        seen["pending"] = live.BUDGET.pending
        return reply('{"line": "x"}', 1000, 100)(body, token)
    live.turn(P, "a", post=post)
    assert seen["pending"] == pytest.approx(live.reserve_for(P))
    assert live.BUDGET.pending == pytest.approx(0)
    assert live.BUDGET.usd == pytest.approx(1000 * live.PRICE_IN + 100 * live.PRICE_OUT)


def test_reservation_is_released_when_the_provider_fails(live):
    def down(body, token):
        raise urllib.error.HTTPError("u", 503, "down", {}, io.BytesIO(b""))
    with pytest.raises(live.Upstream):
        live.turn(P, "a", post=down)
    assert live.BUDGET.pending == pytest.approx(0) and live.BUDGET.usd == 0


def test_reserve_covers_one_token_per_character_and_the_full_reply(live):
    long = "You are ASCI" + "한" * 5000
    assert live.reserve_for(long) >= len(long) * live.PRICE_IN + 420 * live.PRICE_OUT


def test_outages_are_distinguished_from_malformed_replies(live, monkeypatch):
    monkeypatch.setattr(live, "DAILY_CALLS", 100)
    def http(code):
        def post(body, token):
            raise urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))
        return post

    def timeout(body, token):
        raise TimeoutError("timed out")
    for n, post in enumerate((http(401), http(503), timeout)):
        with pytest.raises(live.ProviderDown):
            live.turn(P, f"down{n}", post=post)
    monkey = reply("no json here")
    with pytest.raises(live.Upstream) as bad:
        live.turn(P, "bad", post=monkey)
    assert not isinstance(bad.value, live.ProviderDown)


@pytest.mark.parametrize("header,peer,expected", [
    ("1.2.3.4", "10.0.0.9", "1.2.3.4"),
    ("9.9.9.9, 1.2.3.4", "10.0.0.9", "1.2.3.4"),            # the left entry is whatever the caller typed
    ("7.7.7.7, 9.9.9.9, 1.2.3.4", "10.0.0.9", "1.2.3.4"),
    ("1.2.3.4, 10.16.0.5", "10.0.0.9", "1.2.3.4"),          # internal proxy hops are skipped
    ("1.2.3.4:51234", "10.0.0.9", "1.2.3.4"),
    ("2606:4700:4700::1111", "10.0.0.9", "2606:4700:4700::1111"),
    ("not-an-ip, 10.0.0.1", "8.8.4.4", "8.8.4.4"),          # nothing usable: fall back to the peer
    ("", "8.8.4.4", "8.8.4.4"),
    (None, None, "?"),
])
def test_client_ip_ignores_forwarded_entries_a_caller_can_forge(live, header, peer, expected):
    assert live.client_ip(header, peer) == expected


def test_varying_the_forged_part_of_the_header_does_not_dodge_the_visitor_limit(live):
    ok = reply('{"line": "x"}', 1, 1)
    for n in range(2):                                        # VERSE_IP_CALLS is 2 in this fixture
        live.turn(P, live.client_ip(f"5.5.5.{n}, 1.2.3.4", "10.0.0.9"), post=ok)
    with pytest.raises(live.LimitReached, match="too many requests"):
        live.turn(P, live.client_ip("6.6.6.6, 1.2.3.4", "10.0.0.9"), post=ok)


def test_a_reply_that_is_not_an_object_releases_its_reservation(live):
    with pytest.raises(live.Upstream):
        live.turn(P, "a", post=lambda body, token: ["not", "a", "chat", "completion"])
    assert live.BUDGET.pending == pytest.approx(0)


def test_reserve_is_bounded_by_utf8_bytes_not_characters(live):
    emoji = "You are ASCI" + "🧬" * 2000            # 4 bytes each, and several tokens each
    assert live.reserve_for(emoji) >= len(emoji.encode("utf-8")) * live.PRICE_IN + live.MAX_TOKENS * live.PRICE_OUT


@pytest.mark.parametrize("data", [{"choices": [None]}, {"choices": "nope"}, {"choices": [{"message": "text"}]},
                                  {"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": "many"}},
                                  {"choices": [{"message": {"content": "{}"}}], "usage": [1, 2]}])
def test_a_malformed_reply_never_leaks_its_reservation(live, monkeypatch, data):
    monkeypatch.setattr(live, "DAILY_CALLS", 100)
    try:
        live.turn(P, "a", post=lambda body, token: data)
    except live.Upstream as e:
        assert not isinstance(e, live.ProviderDown)
    assert live.BUDGET.pending == pytest.approx(0)


def test_a_body_that_is_not_json_is_a_bad_reply_not_an_outage(live):
    import json as _json

    def garbled(body, token):
        return _json.loads("{truncated")
    with pytest.raises(live.Upstream) as err:
        live.turn(P, "a", post=garbled)
    assert not isinstance(err.value, live.ProviderDown)
    assert live.BUDGET.pending == pytest.approx(0)
