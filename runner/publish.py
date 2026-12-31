"""Write once, validate, then publish: the commit protocol for Verse slots (plan section 3).

Workers stage immutable events for one slot and track. One coordinator validates all four tracks
against the accepted parent and only then advances the pointer. A repeated commit of the same
content is already complete; different content for a committed slot is quarantined; a failed
quality guard keeps the candidate for diagnosis and leaves the pointer alone. Rollback moves the
pointer and records why. Nothing is ever deleted.

The store is a local folder, one subtree per environment, and a writer may only write into its own
environment. The production runner and the public archive are not wired to this module yet.

    <root>/<env>/attempts/<date>/<half>/<track>/<digest>.jsonl   staged events, named by content
    <root>/<env>/journals/<date>/<half>/<track>.jsonl            per-turn durable journal
    <root>/<env>/accepted/<date>-<half>.json                     one commit record per slot
    <root>/<env>/held/, quarantine/                              kept for diagnosis
    <root>/<env>/pointer.json                                    accepted head and its history
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path

import slots

SCHEMA = 2
TRACKS = ("free", "director", "random", "rules")


class Invalid(Exception):
    """The staged evidence does not hold together; nothing was published."""


class Conflict(Exception):
    """Different content already exists for this identity; the newcomer was quarantined or refused."""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def event_id(slot: str, track: str, turn: int) -> str:
    return _sha(f"{slot}/{track}/{turn}")[:24]


def make_event(*, slot: str, track: str, turn: int, source: str, payload: dict) -> dict:
    """One immutable turn record. `source` is model:<name>, local, replay or unscored."""
    return {"schema": SCHEMA, "env": slots.parse(slot).env, "slot": slot, "track": track, "turn": turn,
            "event_id": event_id(slot, track, turn), "source": source, "payload": payload, "reward": None}


def reward_id(event_id_: str, objective: str, scorer: str) -> str:
    return _sha(f"{event_id_}/{objective}/{scorer}")[:24]


def with_reward(event: dict, *, objective: str, scorer: str, value: float) -> dict:
    """Attach the single reward an event may carry for one objective and scorer version."""
    if event["source"] == "unscored":
        raise ValueError("an unscored event cannot carry a reward")
    if not event["source"].startswith("model:"):
        raise ValueError("fallback, local or replayed text earns no reward")
    reward = {"id": reward_id(event["event_id"], objective, scorer),
              "objective": objective, "scorer": scorer, "value": value}
    return {**event, "reward": reward}


def _digest(events: list[dict]) -> str:
    return _sha("\n".join(_canonical(e) for e in events))


class Journal:
    """Durable per-turn log for one slot and track, so a crashed worker resumes without re-scoring."""

    def __init__(self, store: "Store", slot: str, track: str):
        self.store, self.slot, self.track = store, slot, track
        s = slots.parse(slot)
        self.path = store.base / "journals" / s.date / s.half / f"{track}.jsonl"

    def events(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def next_turn(self) -> int:
        done = self.events()
        return done[-1]["turn"] + 1 if done else self.store.last_turn(self.track) + 1

    def append(self, event: dict) -> str:
        self.store._may_write()
        self.store._check_event(event, self.slot, self.track)
        with self.store._lock():
            for old in self.events():
                if old["event_id"] == event["event_id"]:
                    if _canonical(old) == _canonical(event):
                        return "exists"
                    raise Conflict(f"{self.slot}/{self.track} turn {event['turn']} is already recorded differently")
            if event["turn"] != self.next_turn():
                raise Invalid(f"{self.slot}/{self.track}: expected turn {self.next_turn()}, got {event['turn']}")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(_canonical(event) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        return "appended"


class Store:
    def __init__(self, root: Path, env: str, *, writer: str):
        self.env, self.writer, self.base = env, writer, Path(root) / env

    # ------------------------------------------------------------ guards and small helpers

    def _may_write(self):
        if self.writer != self.env:
            raise PermissionError(f"a {self.writer} writer may not write into {self.env}")
        self.base.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _lock(self):
        self.base.mkdir(parents=True, exist_ok=True)
        with open(self.base / ".lock", "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def _check_event(self, event: dict, slot: str, track: str):
        if slots.parse(slot).env != self.env:
            raise Invalid(f"{slot} belongs to another environment than {self.env}")
        if (event.get("slot"), event.get("track"), event.get("env")) != (slot, track, self.env):
            raise Invalid(f"event for {event.get('slot')}/{event.get('track')} offered as {slot}/{track}")

    @staticmethod
    def _write_new(path: Path, data: dict):
        """Create a file that must not exist yet; an existing one is never replaced."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _records(self, folder: str) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((self.base / folder).glob("*.json"))]

    # ------------------------------------------------------------ reading

    def pointer(self) -> dict:
        path = self.base / "pointer.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"head": None, "history": []}

    def head(self) -> str | None:
        return self.pointer()["head"]

    def pointer_history(self) -> list[dict]:
        return self.pointer()["history"]

    def accepted(self) -> dict[str, dict]:
        return {r["slot"]: r for r in self._records("accepted")}

    def held(self) -> list[dict]:
        return self._records("held")

    def quarantined(self) -> list[dict]:
        return self._records("quarantine")

    def _commit(self, commit_id: str | None) -> dict | None:
        return next((r for r in self.accepted().values() if r["id"] == commit_id), None)

    def last_turn(self, track: str) -> int:
        head = self._commit(self.head())
        return head["tracks"][track]["last_turn"] if head else 0

    def reward_count(self) -> int:
        return sum(len(t["rewards"]) for r in self.accepted().values() for t in r["tracks"].values())

    def events_path(self, slot: str, track: str, digest: str) -> Path:
        s = slots.parse(slot)
        return self.base / "attempts" / s.date / s.half / track / f"{digest}.jsonl"

    def read_events(self, slot: str, track: str, digest: str) -> list[dict]:
        text = self.events_path(slot, track, digest).read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def journal(self, slot: str, track: str) -> Journal:
        return Journal(self, slot, track)

    # ------------------------------------------------------------ worker side

    def stage(self, slot: str, track: str, events: list[dict], *, parent: str | None = ...) -> dict:
        """Save one track's events for a slot and return its manifest. Same events, same manifest.

        `parent` is the accepted commit the worker built on (default: the head right now). The
        coordinator refuses a manifest whose parent is no longer the head.
        """
        self._may_write()
        if slots.parse(slot).env != self.env:
            raise Invalid(f"{slot} belongs to another environment than {self.env}")
        for event in events:
            self._check_event(event, slot, track)
        digest = _digest(events)
        path = self.events_path(slot, track, digest)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text("".join(_canonical(e) + "\n" for e in events), encoding="utf-8")
            os.replace(tmp, path)              # content-addressed: an identical file may already be there
        turns = [e["turn"] for e in events]
        return {"slot": slot, "track": track, "digest": digest, "count": len(events),
                "parent": self.head() if parent is ... else parent,
                "first_turn": turns[0] if turns else None, "last_turn": turns[-1] if turns else None}

    # ------------------------------------------------------------ coordinator side

    def _validate(self, slot: str, manifests: dict, parent: dict | None) -> dict:
        absent = [t for t in TRACKS if t not in manifests]
        if absent:
            raise Invalid(f"{slot}: no manifest for {', '.join(absent)}")
        spent = {rid for r in self.accepted().values() for t in r["tracks"].values() for rid in t["rewards"]}
        offered: set[str] = set()       # reward ids across every track of this candidate
        tracks = {}
        for track in TRACKS:
            m = manifests[track]
            if (m["slot"], m["track"]) != (slot, track):
                raise Invalid(f"manifest for {m['slot']}/{m['track']} offered as {slot}/{track}")
            try:
                events = self.read_events(slot, track, m["digest"])
            except OSError as err:
                raise Invalid(f"{slot}/{track}: staged events are missing") from err
            if _digest(events) != m["digest"] or len(events) != m["count"]:
                raise Invalid(f"{slot}/{track}: staged events do not match the manifest digest")
            rewards = [e["reward"]["id"] for e in events if e.get("reward")]
            if len(set(rewards)) != len(rewards) or (spent | offered) & set(rewards):
                raise Invalid(f"{slot}/{track}: a reward would be credited twice")
            offered.update(rewards)
            for e in events:
                r = e.get("reward")
                if r and r.get("id") != reward_id(e["event_id"], r.get("objective"), r.get("scorer")):
                    raise Invalid(f"{slot}/{track}: turn {e['turn']} carries a reward that is not its own")
            before = parent["tracks"][track] if parent else {"last_turn": 0, "total_turns": 0}
            turn = before["last_turn"]
            for event in events:
                self._check_event(event, slot, track)
                turn += 1
                if event["turn"] != turn:
                    raise Invalid(f"{slot}/{track}: expected turn {turn}, found {event['turn']}")
                if event["event_id"] != event_id(slot, track, event["turn"]):
                    raise Invalid(f"{slot}/{track}: turn {event['turn']} carries a foreign event id")
                if event.get("reward") and not event["source"].startswith("model:"):
                    raise Invalid(f"{slot}/{track}: turn {event['turn']} rewards non-model text")
            tracks[track] = {"digest": m["digest"], "count": len(events), "last_turn": turn,
                             "total_turns": before["total_turns"] + len(events), "rewards": rewards}
        return tracks

    def commit(self, slot: str, manifests: dict, *, guard=None) -> dict:
        """Publish one slot. Returns the commit record with status committed, already-complete or held."""
        self._may_write()
        s = slots.parse(slot)
        if s.env != self.env:
            raise Invalid(f"{slot} belongs to another environment than {self.env}")
        with self._lock():
            existing = self.accepted().get(slot)
            if existing:
                offered = {t: manifests[t]["digest"] for t in TRACKS if t in manifests}
                if offered == {t: existing["tracks"][t]["digest"] for t in TRACKS}:
                    pointer = self.pointer()
                    if any(h["to"] == existing["id"] for h in pointer["history"]):
                        return {**existing, "status": "already-complete"}      # published; a later rollback stands
                    # The record was written but the pointer never moved: an interrupted publication.
                    if pointer["head"] != existing["parent"]:
                        raise Conflict(f"{slot} was recorded but never published, and the head has moved since")
                    self._move_pointer(pointer, existing["id"], f"commit {slot} (recovered)")
                    return {**existing, "status": "recovered"}
                tag = _sha(_canonical(offered))[:16]
                path = self.base / "quarantine" / f"{s.date}-{s.half}-{tag}.json"
                if not path.exists():
                    self._write_new(path, {"slot": slot, "manifests": manifests, "accepted": existing["id"],
                                           "reason": "different content for a committed slot", "at": _now()})
                raise Conflict(f"{slot} is already committed with different content; the newcomer is quarantined")

            pointer = self.pointer()
            for m in manifests.values():
                if m.get("parent", pointer["head"]) != pointer["head"]:
                    raise Conflict(f"{slot}/{m['track']} was staged on parent {m.get('parent')}, "
                                   f"but the accepted head is {pointer['head']}")
            parent = self._commit(pointer["head"])
            tracks = self._validate(slot, manifests, parent)
            commit_id = _sha(_canonical({"slot": slot, "parent": pointer["head"],
                                         "tracks": {t: tracks[t]["digest"] for t in TRACKS}}))
            record = {"id": commit_id, "slot": slot, "parent": pointer["head"], "tracks": tracks, "at": _now()}

            reasons = list(guard(manifests) or []) if guard else []
            if reasons:
                path = self.base / "held" / f"{s.date}-{s.half}-{commit_id[:16]}.json"
                if not path.exists():
                    self._write_new(path, {**record, "reasons": reasons})
                return {**record, "status": "held", "reasons": reasons}

            self._write_new(self.base / "accepted" / f"{s.date}-{s.half}.json", record)
            self._move_pointer(pointer, commit_id, f"commit {slot}")
            return {**record, "status": "committed"}

    def _move_pointer(self, pointer: dict, to: str, reason: str):
        new = {"head": to, "history": pointer["history"] + [{"from": pointer["head"], "to": to,
                                                             "reason": reason, "at": _now()}]}
        tmp = self.base / f"pointer.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(new, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.base / "pointer.json")

    def rollback(self, to: str, *, reason: str):
        """Point the accepted head at an earlier commit. Records stay; the history says why."""
        self._may_write()
        if not reason or not reason.strip():
            raise ValueError("a rollback needs a reason")
        with self._lock():
            if self._commit(to) is None:
                raise Invalid(f"unknown commit {to}")
            self._move_pointer(self.pointer(), to, reason)
