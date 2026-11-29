"""Tests for topic adherence: inputs, scheduler, gate, and the gate inside a run."""
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))

import adherence as adh  # noqa: E402
from topics import NOUNS, TOPICS  # noqa: E402


def bank():
    return {k: dict(v) for k, v in TOPICS.items()}


def write_inputs(tmp_path, topics, min_turns=6):
    p = tmp_path / "topics.json"
    p.write_text(json.dumps({"min_turns": min_turns, "topics": topics}))
    return p


def test_inputs_merge_and_generic_bank(tmp_path):
    t = bank()
    inputs = adh.load_inputs(write_inputs(tmp_path, ["tides and harbours",
                             {"topic": "antagonists in games", "keywords": ["villain"], "min_turns": 10}]), t)
    assert list(inputs) == ["tides and harbours", "antagonists in games"]
    assert inputs["antagonists in games"]["min_turns"] == 10
    assert all(t["tides and harbours"][k] for k in ("ASCI", "ASCI2", "ask"))
    kw = adh.keyword_map(t, inputs, NOUNS)
    assert {"tide", "harbour"} <= kw["tides and harbours"]
    assert "villain" in kw["antagonists in games"]


def test_generic_template_words_are_not_subject_keywords(tmp_path):
    t = bank()
    inputs = adh.load_inputs(write_inputs(tmp_path, ["antagonists in games"]), t)
    kw = adh.keyword_map(t, inputs, NOUNS)["antagonists in games"]
    assert not adh.passes("Bring proof about quantum machines.", kw)
    assert not {"proof", "rule", "rumour", "story"} & kw
    assert all(adh.passes(line, kw) for side in ("ASCI", "ASCI2", "ask") for line in t["antagonists in games"][side])


def test_two_letter_explicit_keyword_matches(tmp_path):
    t = bank()
    inputs = adh.load_inputs(write_inputs(tmp_path, [{"topic": "artificial intelligence", "keywords": ["AI"]}]), t)
    kw = adh.keyword_map(t, inputs, NOUNS)["artificial intelligence"]
    assert adh.passes("AI can reason.", kw)
    assert not adh.passes("It is up to us.", kw)


def test_missing_inputs_file_is_fine(tmp_path):
    assert adh.load_inputs(tmp_path / "nope.json", bank()) == {}


def test_gate():
    kw = adh.keyword_map(bank(), {}, NOUNS)["prime numbers"]
    assert adh.passes("Primes cannot be split, that is their honesty.", kw)
    assert adh.score("Twin primes leave a gap between numbers.", kw) == 1.0
    assert not adh.passes("You always dodge when I press you.", kw)


def test_scheduler_serves_inputs_first_then_least_covered(tmp_path):
    t = bank()
    inputs = adh.load_inputs(write_inputs(tmp_path, ["tides and harbours", "antagonists in games"], 3), t)
    alltime = {name: 5 for name in t}
    alltime["the open sea"] = 0
    s = adh.Scheduler(t, inputs, alltime)
    first = s.next(None)
    assert first == "tides and harbours"
    for _ in range(3):
        s.count(first)
    second = s.next(first)
    assert second == "antagonists in games"
    for _ in range(3):
        s.count(second)
    assert s.pending() == []
    assert s.next(second) == "the open sea"          # least covered over all runs
    assert s.coverage()["covered"] == 2


def run_once(tmp_path, monkeypatch, fake, inputs_file, track="free", extra_env=None):
    env = {"DRY_RUN": "1", "TRACK": track, "TURN_SECONDS": "0", "RUN_MINUTES": "0.003",
           "OUT_DIR": str(tmp_path / "out"), "RUN_DATE": "2026-11-29", "INPUTS_FILE": str(inputs_file),
           "ENGINE_ZIP": str(ROOT / "space/site/verse/engine/zyntalic-zip.wasm"),
           "MODEL_URL": "http://stub.invalid/v1/chat/completions", "MODEL_TOKEN": "stub", "JUDGE_SAMPLES": "0", "HF_TOKEN": "", **(extra_env or {})}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for m in ("verse_daily", "topics"):
        sys.modules.pop(m, None)                      # fresh topic bank and env for every run
    vd = importlib.import_module("verse_daily")
    monkeypatch.setattr(vd, "ask_model", fake(vd))
    try:
        vd.main()
        code = 0
    except SystemExit as e:
        code = e.code
    out = tmp_path / "out" / "tracks" / track
    state = json.loads((out / "state.json").read_text())
    turns = [json.loads(l) for l in (out / state["runs"][-1]["file"]).read_text().splitlines()]
    return state, turns, code


def drifting_model(vd):
    """Off-subject on the first try, on-subject when the strict retry asks."""
    def ask(prompt):
        if "You direct" in prompt or "Summarise" in prompt or "agree how their shared space" in prompt or "Coin ONE" in prompt:
            return None
        if "MUST be plainly about" in prompt:
            subject = prompt.split('MUST be plainly about "')[1].split('"')[0]
            return {"line": f"Back to {subject}, then.", "move": "concede", "intensity": 0.5}
        return {"line": "You always dodge when I press you.", "move": "change topic", "intensity": 0.5}
    return ask


def stubborn_model(vd):
    def ask(prompt):
        if "Reply with ONLY JSON" in prompt:
            return {"line": "You always dodge when I press you.", "move": "mock", "intensity": 0.5}
        return None
    return ask


def test_gate_retries_and_keeps_every_turn_on_subject(tmp_path, monkeypatch):
    inp = write_inputs(tmp_path, ["tides and harbours"], 6)
    state, turns, code = run_once(tmp_path, monkeypatch, drifting_model, inp)
    m = state["runs"][-1]["metrics"]
    assert code == 0 and turns
    assert m["gate"]["retries"] == m["gate"]["model_lines"] > 0 and m["gate"]["rejected"] == 0
    assert m["adherence_first_try"] == 0.0
    assert all(t["adh"]["hits"] for t in turns)                       # nothing off-subject was saved
    assert all(t["adh"]["gate"] == "retry" for t in turns)
    assert m["coverage"]["covered"] == 1
    # "change topic" never survives unless the scheduler switched on that turn
    assert not any(t["move"] == "change topic" for t in turns)


def test_gate_replaces_stubborn_lines_with_rules_lines(tmp_path, monkeypatch):
    inp = write_inputs(tmp_path, [], 6)
    state, turns, code = run_once(tmp_path, monkeypatch, stubborn_model, inp)
    run = state["runs"][-1]
    assert run["metrics"]["gate"]["rejected"] == run["metrics"]["gate"]["model_lines"] > 0
    assert all(t["source"] == "local" and t["adh"]["gate"] == "rules" for t in turns)
    assert not any("dodge" in t["en"] for t in turns)
    assert run["rejects"] and run["rejects"][0]["line"].startswith("You always dodge")


def test_regression_fails_after_saving(tmp_path, monkeypatch):
    inp = write_inputs(tmp_path, [], 6)

    def good(vd):
        def ask(prompt):
            if "Reply with ONLY JSON" in prompt and "Current subject: " in prompt:
                subject = prompt.split("Current subject: ")[1].split(".\n")[0]
                return {"line": f"I say {subject} matters.", "move": "accuse", "intensity": 0.5}
            return None
        return ask
    s1, _, code1 = run_once(tmp_path, monkeypatch, good, inp)
    assert code1 == 0 and s1["runs"][-1]["metrics"]["adherence_first_try"] == 1.0
    s2, turns2, code2 = run_once(tmp_path, monkeypatch, stubborn_model, inp)
    assert code2 == 1                                   # job goes red
    assert len(s2["runs"]) == 2 and turns2              # but the day was saved first
    s3, _, code3 = run_once(tmp_path, monkeypatch, stubborn_model, inp, extra_env={"ADHERE_STRICT": "0"})
    assert code3 == 0 and len(s3["runs"]) == 3
