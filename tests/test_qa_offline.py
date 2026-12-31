"""The offline QA rehearsal: seven days, fourteen slots, no model calls."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
import qa_offline  # noqa: E402


def test_seven_days_give_fourteen_slots_and_fifty_six_finalized_track_records(tmp_path):
    report = qa_offline.rehearse(tmp_path / "qa", start="2027-03-15", days=7, seed=7)
    assert (report["slots_expected"], report["slots_committed"]) == (14, 14)
    assert report["finalized_track_records"] == 56 and report["missing"] == []
    assert report["mode"] == "offline" and report["provider_calls"] == 0
    assert report["duplicate_dispatch"] == "already-complete"
    assert report["rollback_drill"]["ok"] is True
    assert all(day["generator"] <= 420 and day["judge"] <= 36 for day in report["ledger"].values())
    assert report["rewards"] == report["rewarded_events"]            # one reward per rewarded event


def test_a_skipped_slot_is_reported_missing_and_fails_the_gate(tmp_path):
    report = qa_offline.rehearse(tmp_path / "qa", start="2027-03-15", days=7, seed=7, skip={"qa/2027-03-17/PM"})
    assert report["missing"] == [{"slot": "qa/2027-03-17/PM", "status": "missing"}]
    assert report["finalized_track_records"] == 52 and report["gate_met"] is False


def test_the_same_seed_reproduces_the_same_accepted_state(tmp_path):
    a = qa_offline.rehearse(tmp_path / "a", start="2027-03-15", days=2, seed=3)
    b = qa_offline.rehearse(tmp_path / "b", start="2027-03-15", days=2, seed=3)
    c = qa_offline.rehearse(tmp_path / "c", start="2027-03-15", days=2, seed=4)
    assert a["head"] == b["head"] != c["head"]


def test_cli_writes_the_report(tmp_path):
    assert qa_offline.main(["--store", str(tmp_path / "qa"), "--start", "2027-03-15", "--days", "1",
                            "--out", str(tmp_path / "report.json")]) == 1          # one day cannot meet the 7-day gate
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["slots_committed"] == 2 and report["gate_met"] is False
