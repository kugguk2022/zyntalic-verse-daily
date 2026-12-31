#!/usr/bin/env python3
"""Offline rehearsal of the QA pilot: slots, spend ledger and transactional publish with synthetic turns.

It makes no provider call, reads no credential and writes only into the folder it is given, under the
`qa` environment. It rehearses the mechanics of the PR 6 gate (seven consecutive days, 14 slots,
56 finalized track records). It says nothing about agent, language or world quality.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import publish as pub  # noqa: E402
import slots  # noqa: E402
import spend_ledger as sl  # noqa: E402

TURNS = {"free": 40, "director": 32, "random": 40, "rules": 40}     # initial turn targets per slot
JUDGED = 6                                                          # preselected judged turns per model track
CRON = {"AM": "17 6 * * *", "PM": "17 18 * * *"}


def _slot_events(slot: str, track: str, first: int, rng: random.Random, ledger: sl.Ledger) -> list[dict]:
    out = []
    judged = set(rng.sample(range(TURNS[track]), JUDGED)) if track in sl.MODEL_TRACKS else set()
    for n in range(TURNS[track]):
        turn = first + n
        if track in sl.MODEL_TRACKS:
            request = f"{slot}/{track}/{turn}/g"
            ledger.reserve(request, slot, track, "generator")
            ledger.settle(request, "ok", simulated=True)
            source = "model:simulated"
        else:
            source = "local"
        event = pub.make_event(slot=slot, track=track, turn=turn, source=source,
                               payload={"token": rng.getrandbits(48)})
        if n in judged:
            request = f"{slot}/{track}/{turn}/j"
            ledger.reserve(request, slot, track, "judge")
            ledger.settle(request, "ok", simulated=True)
            event = pub.with_reward(event, objective="adherence", scorer="simulated-v0", value=rng.random())
        out.append(event)
    return out


def rehearse(root: Path, *, start: str, days: int, seed: int, skip: set[str] = frozenset()) -> dict:
    root = Path(root)
    first_day = dt.date.fromisoformat(start)
    store = pub.Store(root / "store", "qa", writer="qa")
    expected = slots.expected("qa", first_day, first_day + dt.timedelta(days=days - 1))
    committed, last_manifests, rewarded = [], None, 0
    for wanted in expected:
        if wanted.key in skip:
            continue
        started = dt.datetime.combine(dt.date.fromisoformat(wanted.date), slots.STARTS[wanted.half],
                                      tzinfo=dt.timezone.utc) + dt.timedelta(minutes=3)
        slot = slots.assign("qa", CRON[wanted.half], started)
        ledger = sl.Ledger(root / "ledger", slot.date)
        manifests = {}
        for track in pub.TRACKS:
            rng = random.Random(f"{seed}/{slot.track_key(track)}")
            events = _slot_events(slot.key, track, store.last_turn(track) + 1, rng, ledger)
            rewarded += sum(1 for e in events if e["reward"])
            manifests[track] = store.stage(slot.key, track, events)
        result = store.commit(slot.key, manifests)
        if result["status"] == "committed":
            committed.append(slot.key)
            last_manifests = (slot.key, manifests)

    duplicate = store.commit(*last_manifests)["status"] if last_manifests else None
    drill = {"ok": False}
    head = store.head()
    parent = store.accepted()[committed[-1]]["parent"] if committed else None
    if head and parent:
        before = sorted(store.accepted())
        store.rollback(parent, reason="offline rollback drill")
        rolled = store.head() == parent
        store.rollback(head, reason="offline rollback drill: restore")
        drill = {"ok": rolled and store.head() == head and sorted(store.accepted()) == before,
                 "rolled_back_to": parent, "restored": head}

    ledgers = {}
    for path in sorted((root / "ledger").glob("*.jsonl")):
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        ledgers[path.stem] = {kind: sum(r["type"] == "reserve" and r["kind"] == kind for r in rows)
                              for kind in ("generator", "judge")}
        ledgers[path.stem]["unsettled"] = sl.Ledger(root / "ledger", path.stem).unsettled()
    missing = slots.missing(expected, set(committed))
    finalized = len(committed) * len(pub.TRACKS)
    return {"env": "qa", "mode": "offline", "provider_calls": 0, "seed": seed, "start": start, "days": days,
            "slots_expected": len(expected), "slots_committed": len(committed), "missing": missing,
            "finalized_track_records": finalized, "rewarded_events": rewarded, "rewards": store.reward_count(),
            "duplicate_dispatch": duplicate, "rollback_drill": drill, "ledger": ledgers, "head": head,
            "gate": "7 consecutive days, 14 slots, 56 finalized track records",
            "gate_met": days >= 7 and not missing and finalized >= 56 and drill["ok"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, required=True, help="empty folder for the rehearsal's qa store and ledger")
    ap.add_argument("--start", default="2027-03-15")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.store.exists() and any(args.store.iterdir()):
        print("the rehearsal needs an empty folder; nothing was written", file=sys.stderr)
        return 2
    report = rehearse(args.store, start=args.start, days=args.days, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"offline rehearsal: {report['slots_committed']}/{report['slots_expected']} slots, "
          f"{report['finalized_track_records']} finalized track records, gate met: {report['gate_met']}")
    return 0 if report["gate_met"] else 1


if __name__ == "__main__":
    sys.exit(main())
