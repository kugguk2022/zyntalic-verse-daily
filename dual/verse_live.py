"""Live replies for the Verse: one small proxy to Hugging Face Inference Providers.

The browser builds the agent prompts; this module only forwards the four Verse prompt
templates (agent, director, council, memory) to one open model with the Space's own
HF token, and keeps spending inside fixed limits:

  * per visitor (IP):   VERSE_IP_CALLS calls per 10 minutes        (default 40)
  * per day:            VERSE_DAILY_CALLS calls                     (default 1200, ~400 exchanges)
  * per month:          VERSE_MONTHLY_USD estimated from token use  (default 20)

Counters live in memory and in /tmp, so a restart keeps today's and this month's totals
while the container lives. When a limit is hit the page falls back to local evolution.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

ROUTER = "https://router.huggingface.co/v1/chat/completions"
MODEL = os.environ.get("VERSE_MODEL", "Qwen/Qwen2.5-72B-Instruct")
PRICE_IN = float(os.environ.get("VERSE_PRICE_IN", "0.36")) / 1e6     # USD per input token
PRICE_OUT = float(os.environ.get("VERSE_PRICE_OUT", "0.40")) / 1e6   # USD per output token
IP_CALLS = int(os.environ.get("VERSE_IP_CALLS", "40"))
DAILY_CALLS = int(os.environ.get("VERSE_DAILY_CALLS", "1200"))
MONTHLY_USD = float(os.environ.get("VERSE_MONTHLY_USD", "20"))
MAX_PROMPT = 12_000
MAX_TOKENS = 420
TEMPLATE_TOKENS = 64
PREFIXES = ("You are ASCI", "You are the Director", "You maintain the compressed shared memory")
SYSTEM = ("You voice characters in 'the Zyntalic verse', a public art piece. Stay inside the role "
          "the user message gives you, keep it safe for a general audience, and reply with one JSON "
          "object only, exactly in the format requested.")
STATE = Path(os.environ.get("VERSE_STATE", "/tmp/verse_live.json"))


class LimitReached(Exception):
    pass


class BadRequest(Exception):
    pass


class Upstream(Exception):
    """The provider answered, but not with a usable reply."""


class ProviderDown(Upstream):
    """The provider could not be reached or refused the call: an outage, not a bad line."""


def _token() -> str:
    return os.environ.get("HF_TOKEN") or os.environ.get("VERSE_HF_TOKEN") or ""


class Budget:
    def __init__(self, path: Path = STATE):
        self.path = path
        self.lock = threading.Lock()
        self.ips: dict[str, deque] = defaultdict(deque)
        self.day, self.month, self.calls, self.usd = "", "", 0, 0.0
        self.pending = 0.0      # reserved for calls that were admitted and have not settled yet
        try:
            s = json.loads(path.read_text())
            self.day, self.month, self.calls, self.usd = s["day"], s["month"], int(s["calls"]), float(s["usd"])
        except Exception:
            pass

    def _roll(self, now: datetime):
        d, m = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
        if m != self.month:
            self.month, self.usd = m, 0.0
        if d != self.day:
            self.day, self.calls = d, 0

    def _save(self):
        try:
            self.path.write_text(json.dumps({"day": self.day, "month": self.month, "calls": self.calls, "usd": self.usd}))
        except OSError:
            pass

    def status(self) -> dict:
        with self.lock:
            self._roll(datetime.now(timezone.utc))
            left = max(0, DAILY_CALLS - self.calls)
            live = bool(_token()) and left > 0 and self.usd + self.pending + reserve_for("") <= MONTHLY_USD
            return {"live": live, "model": MODEL.split("/")[-1], "calls_left_today": left,
                    "month_usd": round(self.usd, 2), "month_cap_usd": MONTHLY_USD,
                    "reason": None if live else ("no token" if not _token() else "daily limit" if left == 0 else "monthly budget")}

    def take(self, ip: str, reserve: float = 0.0):
        """Admit one call, holding `reserve` USD against the monthly cap until spend() or release()."""
        with self.lock:
            now = datetime.now(timezone.utc)
            self._roll(now)
            if self.usd >= MONTHLY_USD or self.usd + self.pending + reserve > MONTHLY_USD:
                raise LimitReached("monthly budget reached")
            if self.calls >= DAILY_CALLS:
                raise LimitReached("daily limit reached")
            q, t = self.ips[ip], time.monotonic()
            while q and t - q[0] > 600:
                q.popleft()
            if len(q) >= IP_CALLS:
                raise LimitReached("too many requests from you, try again in a few minutes")
            q.append(t)
            self.calls += 1
            self.pending += reserve
            self._save()

    def release(self, reserve: float):
        with self.lock:
            self.pending = max(0.0, self.pending - reserve)

    def spend(self, tokens_in: int, tokens_out: int, reserve: float = 0.0):
        with self.lock:
            self.pending = max(0.0, self.pending - reserve)
            self.usd += tokens_in * PRICE_IN + tokens_out * PRICE_OUT
            self._save()


BUDGET = Budget()


def reserve_for(prompt: str) -> float:
    """Upper bound on one call's cost: a token per UTF-8 byte in (a token is never less than a byte),
    an allowance for the chat template, and the whole reply allowance out."""
    return (len((SYSTEM + prompt).encode("utf-8")) + TEMPLATE_TOKENS) * PRICE_IN + MAX_TOKENS * PRICE_OUT


def client_ip(forwarded: str | None, peer: str | None) -> str:
    """The visitor's address for the per-visitor limit.

    A caller can put anything at the left of X-Forwarded-For; each proxy appends on the right. So take
    the rightmost public address (private ones are the platform's own hops) and never the leftmost.
    """
    for part in reversed((forwarded or "").split(",")):
        text = part.strip()
        if text.count(":") == 1:                      # IPv4 with a port
            text = text.split(":")[0]
        try:
            ip = ipaddress.ip_address(text.strip("[]"))
        except ValueError:
            continue
        if ip.is_global:
            return str(ip)
    return peer or "?"


def check_prompt(prompt) -> str:
    if not isinstance(prompt, str) or not prompt.strip():
        raise BadRequest("prompt missing")
    if len(prompt) > MAX_PROMPT:
        raise BadRequest("prompt too long")
    if not prompt.startswith(PREFIXES):
        raise BadRequest("not a Verse prompt")
    return prompt


def _post(body: dict, token: str) -> dict:
    req = urllib.request.Request(ROUTER, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read())


def _read_reply(data, prompt: str):
    """Pull the token counts and text out of a provider reply without trusting its shape."""
    usage = data.get("usage") if isinstance(data, dict) else None
    usage = usage if isinstance(usage, dict) else {}
    reported = {f: usage[f] for f in ("prompt_tokens", "completion_tokens")
                if type(usage.get(f)) is int and usage[f] >= 0}
    choices = data.get("choices") if isinstance(data, dict) else None
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    content = content if isinstance(content, str) else None
    return (reported.get("prompt_tokens") or len(prompt) // 4,
            reported.get("completion_tokens") or len(content or "") // 4, content, reported)


def turn(prompt, ip: str, post=None, *, audit=None) -> dict:
    prompt = check_prompt(prompt)
    token = _token()
    if not token:
        raise LimitReached("live replies are not configured")
    reserve = reserve_for(prompt)
    BUDGET.take(ip, reserve)
    if audit is not None:
        audit.update(provider="hf", model=MODEL, attempted=True)
    body = {"model": MODEL, "temperature": 0.8, "max_tokens": MAX_TOKENS,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}
    try:
        data = (post or _post)(body, token)
    except urllib.error.HTTPError as e:
        e.close()
        BUDGET.release(reserve)
        if e.code == 429:
            raise LimitReached("the model provider is busy, try again shortly")
        raise ProviderDown(f"provider HTTP {e.code}")
    except OSError as e:                      # timeouts, refused connections, DNS: nothing was answered
        BUDGET.release(reserve)
        raise ProviderDown("provider unreachable") from e
    except ValueError as e:                   # it answered, with a body that is not JSON: one bad reply,
        BUDGET.spend(len(prompt) // 4, MAX_TOKENS, reserve)     # and probably a billed one
        raise Upstream("provider sent a reply that is not JSON") from e
    tokens_in, tokens_out, content, reported = _read_reply(data, prompt)
    BUDGET.spend(tokens_in, tokens_out, reserve)          # every admitted call settles exactly once
    if audit is not None:
        audit.update(reported)
    if content is None:
        raise Upstream("reply is not a chat completion")
    m = re.search(r"\{[\s\S]*\}", content)
    if not m:
        raise Upstream("no JSON in reply")
    try:
        out = json.loads(m.group(0))
    except ValueError as e:
        raise Upstream("invalid JSON in reply") from e
    if not isinstance(out, dict):
        raise Upstream("reply is not an object")
    return out
