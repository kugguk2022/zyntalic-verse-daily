"""Offline simulations for PR 2: slot identity, the shared spend ledger and transactional publish.

Each test is one row of the acceptance suite in docs/verse-2027/Engineering-contract.md. Nothing here
calls a model, touches the Hub or reads the production archive.
"""
import datetime as dt
import json
import multiprocessing as mp
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
import publish as pub  # noqa: E402
import slots  # noqa: E402
import spend_ledger as sl  # noqa: E402

UTC = dt.timezone.utc
TRACKS = ("free", "director", "random", "rules")


def at(text):
    return dt.datetime.fromisoformat(text).replace(tzinfo=UTC)


# ---------------------------------------------------------------- slot identity

def test_two_starts_on_one_utc_date_get_two_identities():
    am = slots.assign("qa", "17 6 * * *", at("2027-01-18T06:19:00"))
    pm = slots.assign("qa", "17 18 * * *", at("2027-01-18T18:21:00"))
    assert (am.key, pm.key) == ("qa/2027-01-18/AM", "qa/2027-01-18/PM")
    assert am.track_key("free") == "qa/2027-01-18/AM/free"


def test_a_delayed_am_job_never_takes_the_pm_identity():
    late = slots.assign("qa", "17 6 * * *", at("2027-01-18T18:40:00"))     # started after the PM slot opened
    assert late.key == "qa/2027-01-18/AM"


def test_a_pm_job_delayed_past_midnight_keeps_its_scheduled_date():
    late = slots.assign("qa", "17 18 * * *", at("2027-01-19T00:40:00"))
    assert late.key == "qa/2027-01-18/PM"


def test_a_retry_reuses_the_assigned_key():
    first = slots.assign("qa", "17 6 * * *", at("2027-01-18T06:19:00"))
    retry = slots.assign("qa", "17 6 * * *", at("2027-01-18T09:02:00"))
    assert first == retry


def test_unknown_schedules_and_naive_times_are_refused():
    with pytest.raises(ValueError, match="schedule"):
        slots.assign("qa", "0 12 * * *", at("2027-01-18T12:00:00"))
    with pytest.raises(ValueError, match="UTC"):
        slots.assign("qa", "17 6 * * *", dt.datetime(2027, 1, 18, 6, 19))


def test_a_missed_window_is_an_explicit_record():
    expected = slots.expected("qa", dt.date(2027, 1, 18), dt.date(2027, 1, 19))
    assert [s.key for s in expected] == ["qa/2027-01-18/AM", "qa/2027-01-18/PM", "qa/2027-01-19/AM", "qa/2027-01-19/PM"]
    done = {"qa/2027-01-18/AM", "qa/2027-01-19/AM", "qa/2027-01-19/PM"}
    assert slots.missing(expected, done) == [{"slot": "qa/2027-01-18/PM", "status": "missing"}]


# ---------------------------------------------------------------- spend ledger

def ledger(tmp_path, day="2027-01-18"):
    return sl.Ledger(tmp_path / "ledger", day)


def test_track_slot_ceilings_are_70_generator_and_6_judge(tmp_path):
    led = ledger(tmp_path)
    for n in range(70):
        led.reserve(f"g{n}", "qa/2027-01-18/AM", "free", "generator")
    with pytest.raises(sl.BudgetExceeded, match="free"):
        led.reserve("g70", "qa/2027-01-18/AM", "free", "generator")
    for n in range(6):
        led.reserve(f"j{n}", "qa/2027-01-18/AM", "free", "judge")
    with pytest.raises(sl.BudgetExceeded):
        led.reserve("j6", "qa/2027-01-18/AM", "free", "judge")
    led.reserve("other", "qa/2027-01-18/AM", "random", "generator")      # another track is unaffected


def test_the_rules_track_may_not_call_a_model(tmp_path):
    with pytest.raises(sl.BudgetExceeded, match="rules"):
        ledger(tmp_path).reserve("r1", "qa/2027-01-18/AM", "rules", "generator")


def test_failed_calls_and_retries_stay_charged(tmp_path):
    led = ledger(tmp_path)
    led.reserve("a", "qa/2027-01-18/AM", "free", "generator")
    led.settle("a", "failed")
    led.reserve("a-retry", "qa/2027-01-18/AM", "free", "generator")
    assert led.used("qa/2027-01-18/AM", "free", "generator") == 2


def test_the_same_request_id_is_never_charged_twice(tmp_path):
    led = ledger(tmp_path)
    assert led.reserve("a", "qa/2027-01-18/AM", "free", "generator") == "reserved"
    assert led.reserve("a", "qa/2027-01-18/AM", "free", "generator") == "exists"
    assert led.used("qa/2027-01-18/AM", "free", "generator") == 1
    with pytest.raises(ValueError, match="different call"):
        led.reserve("a", "qa/2027-01-18/AM", "random", "generator")


def test_a_restart_cannot_create_a_fresh_allowance(tmp_path):
    led = ledger(tmp_path)
    for n in range(70):
        led.reserve(f"g{n}", "qa/2027-01-18/AM", "free", "generator")
    with pytest.raises(sl.BudgetExceeded):
        ledger(tmp_path).reserve("after-restart", "qa/2027-01-18/AM", "free", "generator")


def test_unknown_outcomes_keep_their_reservation_and_are_flagged(tmp_path):
    led = ledger(tmp_path)
    led.reserve("a", "qa/2027-01-18/AM", "free", "generator")
    led.reserve("b", "qa/2027-01-18/AM", "free", "generator")
    led.settle("a", "ok", tokens_in=900, tokens_out=80)
    assert ledger(tmp_path).unsettled() == ["b"]            # visible after a crash, never silently dropped
    assert led.used("qa/2027-01-18/AM", "free", "generator") == 2


def test_the_utc_day_ceiling_is_shared_across_environments(tmp_path):
    led = ledger(tmp_path)
    n = 0
    for env in ("prod", "qa"):
        for half in ("AM", "PM"):
            for track in ("free", "director", "random"):
                for _ in range(70):
                    n += 1
                    if n > 420:
                        with pytest.raises(sl.BudgetExceeded, match="day"):
                            led.reserve(f"g{n}", f"{env}/2027-01-18/{half}", track, "generator")
                        return
                    led.reserve(f"g{n}", f"{env}/2027-01-18/{half}", track, "generator")


def _hammer(args):
    root, worker = args
    led, won = sl.Ledger(Path(root), "2027-01-18"), 0
    for n in range(40):
        try:
            led.reserve(f"w{worker}-{n}", "qa/2027-01-18/AM", "free", "generator")
            won += 1
        except sl.BudgetExceeded:
            pass
    return won


def test_concurrent_processes_cannot_overdraw_the_ledger(tmp_path):
    with mp.get_context("spawn").Pool(4) as pool:
        won = pool.map(_hammer, [(str(tmp_path / "ledger"), w) for w in range(4)])
    assert sum(won) == 70
    assert ledger(tmp_path).used("qa/2027-01-18/AM", "free", "generator") == 70


# ---------------------------------------------------------------- transactional publish

def events(slot, track, first, n, *, text="x", rewarded=True):
    out = []
    for turn in range(first, first + n):
        ev = pub.make_event(slot=slot, track=track, turn=turn, source="local" if track == "rules" else "model:test",
                            payload={"display": f"{text} {turn}"})
        if rewarded and track != "rules":
            ev = pub.with_reward(ev, objective="adherence", scorer="judge-v1", value=1.0)
        out.append(ev)
    return out


def stage_all(store, slot, first=1, n=3, **kw):
    return {t: store.stage(slot, t, events(slot, t, first, n, **kw)) for t in TRACKS}


def test_two_slots_on_one_date_chain_and_carry_turn_counters(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    am, pm = "qa/2027-01-18/AM", "qa/2027-01-18/PM"
    c1 = store.commit(am, stage_all(store, am, first=1, n=3))
    c2 = store.commit(pm, stage_all(store, pm, first=4, n=2))
    assert c1["status"] == c2["status"] == "committed"
    assert c2["parent"] == c1["id"] and store.head() == c2["id"]
    assert {t: c2["tracks"][t]["last_turn"] for t in TRACKS} == {t: 5 for t in TRACKS}
    assert {t: c2["tracks"][t]["total_turns"] for t in TRACKS} == {t: 5 for t in TRACKS}
    assert sorted(store.accepted()) == [am, pm]


def test_a_slot_whose_turns_do_not_continue_the_parent_is_refused(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    store.commit("qa/2027-01-18/AM", stage_all(store, "qa/2027-01-18/AM", first=1, n=3))
    head = store.head()
    with pytest.raises(pub.Invalid, match="turn"):
        store.commit("qa/2027-01-18/PM", stage_all(store, "qa/2027-01-18/PM", first=7, n=2))   # a gap
    assert store.head() == head


def test_all_four_tracks_are_required(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    manifests = stage_all(store, "qa/2027-01-18/AM")
    del manifests["rules"]
    with pytest.raises(pub.Invalid, match="rules"):
        store.commit("qa/2027-01-18/AM", manifests)
    assert store.head() is None


def test_retry_after_a_commit_timeout_finds_the_commit_already_complete(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    manifests = stage_all(store, slot)
    first = store.commit(slot, manifests)
    again = pub.Store(tmp_path / "s", "qa", writer="qa").commit(slot, manifests)    # the caller never saw the answer
    assert again["status"] == "already-complete" and again["id"] == first["id"]
    assert len(store.accepted()) == 1 and store.reward_count() == 9           # 3 model tracks x 3 turns, once


def test_staging_the_same_events_twice_is_one_attempt(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    a = store.stage("qa/2027-01-18/AM", "free", events("qa/2027-01-18/AM", "free", 1, 3))
    b = store.stage("qa/2027-01-18/AM", "free", events("qa/2027-01-18/AM", "free", 1, 3))
    assert a == b


def test_racing_workers_cannot_replace_each_other_and_the_loser_is_quarantined(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    one = stage_all(store, slot, text="worker-one")
    two = stage_all(store, slot, text="worker-two")          # same slot and turns, different content
    assert one["free"]["digest"] != two["free"]["digest"]
    won = store.commit(slot, one)
    with pytest.raises(pub.Conflict):
        store.commit(slot, two)
    assert store.head() == won["id"]
    assert store.read_events(slot, "free", one["free"]["digest"])[0]["payload"]["display"] == "worker-one 1"
    assert [q["slot"] for q in store.quarantined()] == [slot]
    assert store.reward_count() == 9


def test_one_reward_per_event_objective_and_scorer(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    evs = events(slot, "free", 1, 2)
    dup = dict(evs[1], event_id=evs[1]["event_id"], turn=3)       # a second turn re-using turn 2's reward
    manifests = stage_all(store, slot, n=2)
    manifests["free"] = store.stage(slot, "free", evs + [dup])
    with pytest.raises(pub.Invalid, match="reward"):
        store.commit(slot, manifests)
    assert store.head() is None


def test_an_unscored_event_cannot_carry_a_reward():
    ev = pub.make_event(slot="qa/2027-01-18/AM", track="free", turn=1, source="unscored", payload={})
    with pytest.raises(ValueError, match="unscored"):
        pub.with_reward(ev, objective="adherence", scorer="judge-v1", value=1.0)
    local = pub.make_event(slot="qa/2027-01-18/AM", track="free", turn=1, source="local", payload={})
    with pytest.raises(ValueError, match="fallback"):
        pub.with_reward(local, objective="adherence", scorer="judge-v1", value=1.0)


def test_crash_after_judgement_resumes_from_the_last_durable_event(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    evs = events(slot, "free", 1, 3)
    journal = store.journal(slot, "free")
    journal.append(evs[0])
    journal.append(evs[1])                                  # judged and saved, then the process dies
    resumed = pub.Store(tmp_path / "s", "qa", writer="qa").journal(slot, "free")
    assert resumed.next_turn() == 3
    assert resumed.append(evs[1]) == "exists"               # replaying the judged turn awards nothing new
    resumed.append(evs[2])
    assert [e["turn"] for e in resumed.events()] == [1, 2, 3]
    assert len({e["reward"]["id"] for e in resumed.events()}) == 3
    with pytest.raises(pub.Conflict):
        resumed.append(dict(evs[1], payload={"display": "a different line for turn 2"}))


def test_a_failed_quality_guard_keeps_the_candidate_and_leaves_the_pointer(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    good = store.commit("qa/2027-01-18/AM", stage_all(store, "qa/2027-01-18/AM", first=1, n=3))
    slot = "qa/2027-01-18/PM"
    manifests = stage_all(store, slot, first=4, n=2)
    held = store.commit(slot, manifests, guard=lambda m: ["free: first-try adherence fell 12 points"])
    assert held["status"] == "held" and held["reasons"] == ["free: first-try adherence fell 12 points"]
    assert store.head() == good["id"] and slot not in store.accepted()
    assert store.read_events(slot, "free", manifests["free"]["digest"])        # still there for diagnosis
    assert [h["slot"] for h in store.held()] == [slot]


def test_rollback_moves_the_pointer_and_keeps_the_audit_trail(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    c1 = store.commit("qa/2027-01-18/AM", stage_all(store, "qa/2027-01-18/AM", first=1, n=3))
    c2 = store.commit("qa/2027-01-18/PM", stage_all(store, "qa/2027-01-18/PM", first=4, n=2))
    store.rollback(c1["id"], reason="rollback drill")
    assert store.head() == c1["id"]
    assert sorted(store.accepted()) == ["qa/2027-01-18/AM", "qa/2027-01-18/PM"]     # nothing deleted
    last = store.pointer_history()[-1]
    assert (last["from"], last["to"], last["reason"]) == (c2["id"], c1["id"], "rollback drill")
    with pytest.raises(pub.Invalid, match="unknown"):
        store.rollback("f" * 64, reason="typo")
    with pytest.raises(ValueError, match="reason"):
        store.rollback(c1["id"], reason="")


def test_training_resumes_from_the_rolled_back_state(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    c1 = store.commit("qa/2027-01-18/AM", stage_all(store, "qa/2027-01-18/AM", first=1, n=3))
    store.commit("qa/2027-01-18/PM", stage_all(store, "qa/2027-01-18/PM", first=4, n=2))
    store.rollback(c1["id"], reason="bad PM slot")
    c3 = store.commit("qa/2027-01-19/AM", stage_all(store, "qa/2027-01-19/AM", first=4, n=2))
    assert c3["parent"] == c1["id"] and c3["tracks"]["free"]["last_turn"] == 5


def test_qa_cannot_write_into_production(tmp_path):
    with pytest.raises(PermissionError, match="prod"):
        pub.Store(tmp_path / "s", "prod", writer="qa").stage("prod/2027-01-18/AM", "free", [])
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    with pytest.raises(pub.Invalid, match="environment"):
        store.stage("prod/2027-01-18/AM", "free", events("prod/2027-01-18/AM", "free", 1, 1))


def test_a_tampered_staged_file_fails_validation(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    manifests = stage_all(store, slot)
    path = store.events_path(slot, "random", manifests["random"]["digest"])
    path.write_text(path.read_text().replace("x 2", "x two"))
    with pytest.raises(pub.Invalid, match="digest"):
        store.commit(slot, manifests)
    assert store.head() is None


def test_reserve_waits_for_the_ledger_lock(tmp_path):
    import fcntl
    import threading
    led = ledger(tmp_path)
    led.reserve("first", "qa/2027-01-18/AM", "free", "generator")
    done = threading.Event()
    with open(led.path, "a") as other:                       # another allocator is mid-update
        fcntl.flock(other, fcntl.LOCK_EX)
        worker = threading.Thread(target=lambda: (led.reserve("second", "qa/2027-01-18/AM", "free", "generator"), done.set()))
        worker.start()
        assert not done.wait(0.4)                            # it must not check or write around the lock
        fcntl.flock(other, fcntl.LOCK_UN)
    assert done.wait(5)
    worker.join()


def test_an_outcome_recorded_as_unknown_is_still_unsettled(tmp_path):
    led = ledger(tmp_path)
    led.reserve("a", "qa/2027-01-18/AM", "free", "generator")
    led.settle("a", "unknown")
    assert led.unsettled() == ["a"]
    led.settle("a", "failed")                                # checked with the provider later
    assert led.unsettled() == []


def test_a_reward_already_accepted_in_an_earlier_slot_cannot_be_credited_again(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    am, pm = "qa/2027-01-18/AM", "qa/2027-01-18/PM"
    first = stage_all(store, am, first=1, n=3)
    store.commit(am, first)
    old_reward = store.read_events(am, "free", first["free"]["digest"])[0]["reward"]
    manifests = stage_all(store, pm, first=4, n=2)
    replayed = events(pm, "free", 4, 2)
    replayed[0] = {**replayed[0], "reward": old_reward}
    manifests["free"] = store.stage(pm, "free", replayed)
    head = store.head()
    with pytest.raises(pub.Invalid, match="reward"):
        store.commit(pm, manifests)
    assert store.head() == head


# ---------------------------------------------------------------- review findings on PR 13

def test_a_slot_running_past_midnight_spends_from_the_real_day_and_keeps_its_own_ceiling(tmp_path):
    slot = "qa/2027-01-18/PM"
    before, after = ledger(tmp_path, "2027-01-18"), ledger(tmp_path, "2027-01-19")
    for n in range(50):
        before.reserve(f"g{n}", slot, "free", "generator")
    for n in range(50, 70):
        after.reserve(f"g{n}", slot, "free", "generator")        # after midnight: today's ledger, yesterday's slot
    with pytest.raises(sl.BudgetExceeded, match="free"):
        after.reserve("g70", slot, "free", "generator")           # the slot's 70 holds across the boundary
    assert after.used(slot, "free", "generator") == 20
    assert after.reserve("g10", slot, "free", "generator") == "exists"      # an id reserved yesterday is not charged again
    day_rows = [r for r in map(json.loads, after.path.read_text().splitlines()) if r["type"] == "reserve"]
    assert len(day_rows) == 20                                    # and those calls count against the 19th's day ceiling


def test_a_ledger_refuses_slots_from_other_days(tmp_path):
    led = ledger(tmp_path, "2027-01-18")
    with pytest.raises(ValueError, match="ledger"):
        led.reserve("a", "qa/2027-01-19/AM", "free", "generator")     # tomorrow's slot
    with pytest.raises(ValueError, match="ledger"):
        led.reserve("b", "qa/2027-01-16/PM", "free", "generator")     # two days old


def test_a_retry_after_the_next_days_start_keeps_the_persisted_key():
    first = slots.assign("qa", "17 6 * * *", at("2027-01-18T06:19:00"))
    retry = slots.assign("qa", "17 6 * * *", at("2027-01-19T09:00:00"), assigned=first.key)
    assert retry == first
    with pytest.raises(ValueError, match="assigned"):
        slots.assign("qa", "17 18 * * *", at("2027-01-19T18:20:00"), assigned=first.key)      # another half
    with pytest.raises(ValueError, match="assigned"):
        slots.assign("prod", "17 6 * * *", at("2027-01-19T09:00:00"), assigned=first.key)     # another environment
    with pytest.raises(ValueError, match="assigned"):
        slots.assign("qa", "17 6 * * *", at("2027-01-17T09:00:00"), assigned=first.key)       # before it was scheduled


def test_an_interrupted_publication_is_repaired_on_retry(tmp_path, monkeypatch):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    manifests = stage_all(store, slot)
    real, calls = pub.Store._move_pointer, []

    def dies_once(self, pointer, to, reason):
        calls.append(to)
        if len(calls) == 1:
            raise OSError("killed between the record and the pointer")
        return real(self, pointer, to, reason)
    monkeypatch.setattr(pub.Store, "_move_pointer", dies_once)
    with pytest.raises(OSError):
        store.commit(slot, manifests)
    assert store.head() is None
    again = store.commit(slot, manifests)
    assert again["status"] == "recovered" and store.head() == again["id"]
    nxt = "qa/2027-01-18/PM"
    assert store.commit(nxt, stage_all(store, nxt, first=4, n=2))["tracks"]["free"]["last_turn"] == 5


def test_a_rolled_back_commit_is_not_mistaken_for_an_interrupted_one(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    c1 = store.commit("qa/2027-01-18/AM", stage_all(store, "qa/2027-01-18/AM", first=1, n=3))
    pm = stage_all(store, "qa/2027-01-18/PM", first=4, n=2)
    store.commit("qa/2027-01-18/PM", pm)
    store.rollback(c1["id"], reason="bad PM slot")
    assert store.commit("qa/2027-01-18/PM", pm)["status"] == "already-complete"
    assert store.head() == c1["id"]                              # the rollback stands


def test_events_staged_against_one_parent_cannot_be_attached_to_another(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    a = store.commit("qa/2027-01-18/AM", stage_all(store, "qa/2027-01-18/AM", first=1, n=2))
    b = store.commit("qa/2027-01-18/PM", stage_all(store, "qa/2027-01-18/PM", first=3, n=2))
    stale = stage_all(store, "qa/2027-01-19/PM", first=5, n=2)           # a worker builds on B
    assert stale["free"]["parent"] == b["id"]
    store.rollback(a["id"], reason="B was bad")
    d = store.commit("qa/2027-01-19/AM", stage_all(store, "qa/2027-01-19/AM", first=3, n=2, text="other"))
    with pytest.raises(pub.Conflict, match="parent"):
        store.commit("qa/2027-01-19/PM", stale)                           # same turn numbers, different history
    assert store.head() == d["id"]


def test_one_reward_cannot_be_credited_in_several_tracks_of_one_candidate(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    manifests = stage_all(store, slot, n=1)
    shared = events(slot, "free", 1, 1)[0]["reward"]
    for track in ("director", "random"):
        copied = [{**events(slot, track, 1, 1)[0], "reward": shared}]
        manifests[track] = store.stage(slot, track, copied)
    with pytest.raises(pub.Invalid, match="reward"):
        store.commit(slot, manifests)
    assert store.head() is None


def test_a_reward_must_belong_to_its_event_objective_and_scorer(tmp_path):
    store = pub.Store(tmp_path / "s", "qa", writer="qa")
    slot = "qa/2027-01-18/AM"
    manifests = stage_all(store, slot, n=1)
    ev = events(slot, "free", 1, 1)[0]
    forged = [{**ev, "reward": {**ev["reward"], "objective": "something-else"}}]      # id no longer matches
    manifests["free"] = store.stage(slot, "free", forged)
    with pytest.raises(pub.Invalid, match="reward"):
        store.commit(slot, manifests)
