"""One append-only spend ledger per UTC day, shared by every environment (contract "Resource allocation").

The ledger day is the UTC day the call is made, which is not always the slot's scheduled date: a PM
slot that runs past midnight spends from the new day while keeping its own per-slot ceiling.

A call is reserved, under a file lock, before it is sent. Every reservation counts against the
ceilings whether the call later succeeds, fails or is never heard from, so a failed request, a retry
or a runner restart cannot create allowance. Calls whose outcome is unknown stay listed until settled.

This allocator is authoritative on one filesystem. A Hub-backed ledger needs the same check as a
conditional commit against the parent revision; that adapter is not in this change.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
from pathlib import Path

import slots

MODEL_TRACKS = ("free", "director", "random")
TRACK_SLOT = {"generator": 70, "judge": 6}       # per model track, per slot
DAY = {"generator": 420, "judge": 36}            # per UTC day, all environments together
OUTCOMES = ("ok", "failed", "unknown")


class BudgetExceeded(Exception):
    pass


class Ledger:
    def __init__(self, root: Path, day: str):
        dt.date.fromisoformat(day)
        self.day, self.root, self.path = day, Path(root), Path(root) / f"{day}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _rows(self, handle) -> list[dict]:
        handle.seek(0)
        return [json.loads(line) for line in handle.read().splitlines() if line.strip()]

    def _read(self) -> list[dict]:
        if not self.path.exists():
            return []
        with open(self.path, "r", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_SH)
            return self._rows(handle)

    @staticmethod
    def _append(handle, row: dict):
        handle.seek(0, os.SEEK_END)
        handle.write(json.dumps(row, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())

    def reserve(self, request_id: str, slot: str, track: str, kind: str) -> str:
        """Hold one attempt. Returns "reserved", or "exists" when this request id already holds it."""
        if kind not in TRACK_SLOT:
            raise ValueError(f"unknown call kind {kind!r}")
        age = (dt.date.fromisoformat(self.day) - dt.date.fromisoformat(slots.parse(slot).date)).days
        if age not in (0, 1):       # today's slots, or yesterday's slot still running past midnight
            raise ValueError(f"slot {slot} cannot spend from the {self.day} ledger")
        call = {"slot": slot, "track": track, "kind": kind}
        with open(self.path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            held = [r for r in self._rows(handle) if r["type"] == "reserve"]
            earlier = self._slot_rows_from_yesterday(slot) if age == 1 else []
            for row in held + earlier:
                if row["request_id"] == request_id:
                    if {k: row[k] for k in call} != call:
                        raise ValueError(f"request id {request_id} already belongs to a different call")
                    return "exists"
            if track not in MODEL_TRACKS:
                raise BudgetExceeded(f"{track}: this track may not call a model")
            same = sum(r["slot"] == slot and r["track"] == track and r["kind"] == kind for r in held + earlier)
            if same >= TRACK_SLOT[kind]:
                raise BudgetExceeded(f"{slot}/{track}: {kind} ceiling of {TRACK_SLOT[kind]} reached")
            if sum(r["kind"] == kind for r in held) >= DAY[kind]:
                raise BudgetExceeded(f"{self.day}: shared day ceiling of {DAY[kind]} {kind} attempts reached")
            self._append(handle, {"type": "reserve", "request_id": request_id, **call,
                                  "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
        return "reserved"

    def _slot_rows_from_yesterday(self, slot: str) -> list[dict]:
        """This slot's reservations made before midnight; they count toward its ceiling, not today's day total."""
        day = str(dt.date.fromisoformat(self.day) - dt.timedelta(days=1))
        return [r for r in Ledger(self.root, day)._read() if r["type"] == "reserve" and r["slot"] == slot]

    def settle(self, request_id: str, outcome: str, **usage):
        """Record what happened to a reserved call. It never returns allowance."""
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}")
        with open(self.path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            if not any(r["type"] == "reserve" and r["request_id"] == request_id for r in self._rows(handle)):
                raise ValueError(f"request id {request_id} was never reserved")
            self._append(handle, {"type": "settle", "request_id": request_id, "outcome": outcome, **usage})

    def used(self, slot: str, track: str, kind: str) -> int:
        return sum(r["type"] == "reserve" and r["slot"] == slot and r["track"] == track and r["kind"] == kind
                   for r in self._read())

    def unsettled(self) -> list[str]:
        """Reserved calls with no known outcome: check the provider before retrying any of them."""
        rows = self._read()
        known = {r["request_id"] for r in rows if r["type"] == "settle" and r["outcome"] != "unknown"}
        return [r["request_id"] for r in rows if r["type"] == "reserve" and r["request_id"] not in known]
