"""Slot identity for the twice-daily Verse sessions (plan section 3, contract "State model").

A slot is one environment, one scheduled UTC date and AM or PM. The identity comes from the
schedule that fired, never from the clock at start-up, so a delayed AM job stays AM, a retry
reuses its key and a missed window is an explicit record. Nothing here schedules anything.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

STARTS = {"AM": dt.time(6, 17), "PM": dt.time(18, 17)}          # proposed starts, UTC
CRONS = {"17 6 * * *": "AM", "17 18 * * *": "PM"}
KEY = re.compile(r"([a-z][a-z0-9-]*)/(\d{4}-\d{2}-\d{2})/(AM|PM)")


@dataclass(frozen=True)
class Slot:
    env: str
    date: str
    half: str

    @property
    def key(self) -> str:
        return f"{self.env}/{self.date}/{self.half}"

    def track_key(self, track: str) -> str:
        return f"{self.key}/{track}"


def parse(key: str) -> Slot:
    m = KEY.fullmatch(key or "")
    if not m:
        raise ValueError(f"not a slot key: {key!r}")
    dt.date.fromisoformat(m[2])
    return Slot(m[1], m[2], m[3])


def assign(env: str, schedule: str, started: dt.datetime, assigned: str | None = None) -> Slot:
    """Identity of the session that `schedule` (the cron expression that fired) started.

    The first attempt derives the key from its start time. Persist that key and pass it back as
    `assigned` on every retry: a retry that starts after the next day's window would otherwise be
    given a new identity.
    """
    half = CRONS.get(schedule)
    if half is None:
        raise ValueError(f"unknown schedule {schedule!r}: a slot needs one of {sorted(CRONS)}")
    if started.tzinfo is None or started.utcoffset() != dt.timedelta(0):
        raise ValueError("the start time must be timezone-aware UTC")
    if assigned is not None:
        slot = parse(assigned)
        if (slot.env, slot.half) != (env, half) or dt.date.fromisoformat(slot.date) > started.date():
            raise ValueError(f"assigned key {assigned} does not fit a {env} {half} attempt started {started.date()}")
        return slot
    # A job can start late, even after midnight. It still belongs to the window that scheduled it.
    day = started.date() if started.time() >= STARTS[half] else started.date() - dt.timedelta(days=1)
    return Slot(env, str(day), half)


def expected(env: str, start: dt.date, end: dt.date) -> list[Slot]:
    days = (end - start).days + 1
    return [Slot(env, str(start + dt.timedelta(days=n)), half) for n in range(days) for half in ("AM", "PM")]


def missing(expected_slots: list[Slot], recorded: set[str]) -> list[dict]:
    return [{"slot": s.key, "status": "missing"} for s in expected_slots if s.key not in recorded]
