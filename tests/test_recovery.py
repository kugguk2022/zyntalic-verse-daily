"""Reproduce the daily entry point without contacting the archive or an inference service."""
import importlib
import io
import json
import os
import subprocess
import sys
import urllib.error
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "runner"
ENGINE = ROOT / "space/site/verse/engine/zyntalic-zip.wasm"
sys.path.insert(0, str(RUNNER))


def read_run(out, track):
    folder = out / "tracks" / track
    state = json.loads((folder / "state.json").read_text())
    run = state["runs"][-1]
    assert json.loads((folder / "index.json").read_text())["runs"][-1] == run
    turns = [json.loads(line) for line in (folder / run["file"]).read_text().splitlines()]
    assert len(turns) == run["turns"] == state["total_turns"]
    return run, turns


@pytest.mark.parametrize("track", ["free", "director", "random", "rules"])
def test_offline_smoke(track, tmp_path):
    # Exercise the real CLI with the bundled translator and dummy credentials present.
    # A Python audit hook turns any accidental network attempt into a failed test.
    hook = tmp_path / "sitecustomize.py"
    hook.write_text("import sys, os\ndef check(event, args):\n"
                    "    if event in ('socket.connect', 'socket.getaddrinfo'):\n"
                    "        os._exit(91)\nsys.addaudithook(check)\n")
    env = {"PATH": os.defpath, "PYTHONPATH": str(tmp_path), "PYTHONHASHSEED": "0",
           "TRACK": track, "RUN_TURNS": "8", "TURN_SECONDS": "0", "RUN_DATE": "2026-12-04",
           "DRY_RUN": "1", "HF_TOKEN": "fixture", "MODEL_TOKEN": "fixture",
           "MODEL_URL": "https://provider.invalid/v1/chat/completions"}
    samples = []
    for attempt in ("first", "repeat"):
        out = tmp_path / attempt
        subprocess.run([sys.executable, str(RUNNER / "verse_daily.py")], env={**env, "OUT_DIR": str(out)},
                       cwd=tmp_path, check=True, capture_output=True, timeout=20)
        run, turns = read_run(out, track)
        assert run["turns"] == run["local_turns"] == 8
        assert run["model_calls"] == run["judge_calls"] == run["model_turns"] == 0
        assert run["generation"] == ("rules" if track == "rules" else "rules-fallback")
        assert run["seed"] == f"2026-12-04:1:{track}"
        assert all(t["source"] == "local" and t["display"] and t["raw"] for t in turns)
        samples.append([{k: v for k, v in turn.items() if k not in ("t", "ms")} for turn in turns])
    assert samples[0] == samples[1]


def configure(monkeypatch, tmp_path, track):
    for k, v in {"TRACK": track, "DRY_RUN": "0", "HF_TOKEN": "fixture", "MODEL_TOKEN": "fixture",
                 "MODEL_URL": "https://provider.invalid/v1/chat/completions", "OUT_DIR": str(tmp_path),
                 "TURN_SECONDS": "10", "RUN_MINUTES": "0.5", "ENGINE_ZIP": str(ENGINE),
                 "RUN_DATE": "2026-12-04", "JUDGE_SAMPLES": "1"}.items():
        monkeypatch.setenv(k, v)
    return importlib.reload(importlib.import_module("verse_daily"))


def use_three_turn_clock(verse, monkeypatch):
    clock = Mock()
    clock.time.return_value = 0.0
    def advance(seconds):
        clock.time.return_value += seconds
    clock.sleep.side_effect = advance
    clock.perf_counter.return_value = 0.0
    monkeypatch.setattr(verse, "time", clock)


@pytest.mark.parametrize("track,unavailable", [("free", False), ("director", False), ("random", False),
                                              ("free", True), ("rules", False)])
def test_generation_evidence(track, unavailable, tmp_path, monkeypatch):
    verse = configure(monkeypatch, tmp_path, track)
    archive = Mock(state=None)
    monkeypatch.setattr(verse, "open_archive", lambda *args: archive)
    use_three_turn_clock(verse, monkeypatch)

    requests = []
    def fixture(request, timeout):
        assert track != "rules", "rules called the provider"
        requests.append(request)
        if unavailable:
            raise urllib.error.HTTPError(request.full_url, 404, "private provider message", {}, None)
        body = json.loads(request.data)
        assert body["model"] in (verse.MODEL, verse.JUDGE_MODEL)
        prompt = body["messages"][-1]["content"]
        if "Current subject: " in prompt:
            subject = prompt.split("Current subject: ")[1].split(".")[0]
            answer = {"line": f"Tell me about {subject}."}
        else:
            answer = {"coherence": 4, "engagement": 4, "adherence": 4}
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(answer)}}]}).encode())
    monkeypatch.setattr(verse, "safe_open", fixture)
    verse.main()
    run, turns = read_run(tmp_path, track)
    archive.publish.assert_called_once()
    assert run["turns"] == 3
    if track == "rules":
        assert not requests and run["generation"] == "rules" and run["judge_calls"] == 0
    elif unavailable:
        assert run["generation"] == "rules-fallback" and "HTTP 404" in run["note"]
        assert all(t["source"] == "local" for t in turns)
        assert run["model_calls"] == 1 and run["metrics"]["judged"] == 0
    else:
        assert run["generation"] == "model" and run["model_turns"] == 3
        assert all(t["source"] == f"model:{verse.MODEL}" for t in turns)
        assert run["judge_calls"] == run["metrics"]["judged"] == 1


def test_preflight_separates_missing_archive_and_provider(tmp_path):
    result = subprocess.run([sys.executable, str(RUNNER / "preflight.py")], cwd=tmp_path,
                            env={"PATH": os.defpath, "TRACK": "free"}, text=True, capture_output=True)
    assert result.returncode == 1
    assert "archive: HF_TOKEN is missing" in result.stdout
    # MODEL_URL defaults to Hugging Face Inference Providers, so only the token can be missing
    assert "missing MODEL_TOKEN" in result.stdout
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("track", ["free", "rules"])
def test_read_only_preflight(track, tmp_path, monkeypatch, capsys):
    verse = configure(monkeypatch, tmp_path, track)
    preflight = importlib.import_module("preflight")
    monkeypatch.setattr(preflight, "verse", verse)
    archive = Mock(state={"runs": [{}]})
    monkeypatch.setattr(verse, "open_archive", lambda *args: archive)
    catalogue = Mock(return_value=["provider: dialogue model ID listed. Inference untested."])
    monkeypatch.setattr(preflight, "check_provider", catalogue)
    assert preflight.main() == 0
    logs = capsys.readouterr().out
    assert "1 previous run" in logs
    assert catalogue.call_count == (0 if track == "rules" else 1)
    assert not archive.method_calls and not (tmp_path / "tracks").exists()


@pytest.mark.parametrize("track,score", [
    ("free", 5), ("free", 1), ("director", 5), ("director", 1),
    ("random", 5), ("random", 1), ("rules", None),
])
def test_reward_feedback_survives_restart(track, score, tmp_path, monkeypatch):
    state_file = None
    previous_weight = 1.0

    monkeypatch.setenv("MODEL", "fixture-dialogue")
    monkeypatch.setenv("JUDGE_MODEL", "fixture-judge")
    for day in (1, 2):
        folder = tmp_path / str(day)
        verse = configure(monkeypatch, folder, track)
        monkeypatch.setenv("RUN_DATE", f"2026-12-0{day}")
        monkeypatch.setattr(verse, "JUDGE_SAMPLES", 2)
        use_three_turn_clock(verse, monkeypatch)
        prior = json.loads(state_file.read_text()) if state_file else None
        history = list(prior["runs"]) if prior else []
        archive = Mock(state=prior)
        monkeypatch.setattr(verse, "open_archive", lambda *args: archive)
        prompts = []

        def respond(request, timeout):
            assert track != "rules", "control track called inference"
            body = json.loads(request.data)
            prompt = body["messages"][-1]["content"]
            if body["model"] == verse.JUDGE_MODEL:
                reply = {"coherence": score, "engagement": score, "adherence": score}
            elif "You direct a live debate" in prompt:
                reply = {"beat": "stay on subject", "ASCI": "respond", "ASCI2": "respond"}
            else:
                subject = prompt.split("Current subject: ")[1].split(".\n")[0]
                reply = {"line": f"Why does {subject} matter?", "move": "concede"}
                prompts.append(prompt)
            content = {"choices": [{"message": {"content": json.dumps(reply)}}]}
            return io.BytesIO(json.dumps(content).encode())

        monkeypatch.setattr(verse, "safe_open", respond)
        verse.main()
        archive.publish.assert_called_once()
        state_file = folder / "tracks" / track / "state.json"
        state = json.loads(state_file.read_text())
        run = state["runs"][-1]
        assert state["runs"][:-1] == history
        assert run["run"] == day and state["total_turns"] == 3 * day
        weights = [state["agents"][agent]["move_weights"]["concede"] for agent in ("ASCI", "ASCI2")]
        assert weights[0] == weights[1]
        if track == "rules":
            assert not prompts and weights == [1, 1]
            assert run["model_turns"] == run["judge_calls"] == run["metrics"]["judged"] == 0
        else:
            assert run["metrics"]["judged"] == 2 and run["model_turns"] == len(prompts) == 3
            if score == 5:
                assert weights[0] > previous_weight
            else:
                assert weights[0] < previous_weight
            assert all(("Learned from earlier days" in prompt) == (day == 2) for prompt in prompts)
            if day == 2:
                assert all(("strongest moves are concede" in prompt) == (score == 5) for prompt in prompts)
        previous_weight = weights[0]


def test_hf_inference_defaults_use_hf_token(tmp_path):
    code = ("import verse_daily as v; print(v.MODEL_URL); print(v.MODEL); print(v.JUDGE_MODEL); "
            "print(v.MODEL_TOKEN == 'hf_test'); print('zyntalic-dual/resolve/main/verse_site/' in v.SPACE_BUNDLE)")
    env = {"PATH": os.defpath, "TRACK": "free", "DRY_RUN": "0", "HF_TOKEN": "hf_test", "PYTHONPATH": str(RUNNER)}
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, text=True,
                         capture_output=True, check=True).stdout.split()
    assert out == ["https://router.huggingface.co/v1/chat/completions", "microsoft/phi-4",
                   "openai/gpt-oss-120b", "True", "True"]
    # another provider never receives the HF token
    env.update(MODEL_URL="https://provider.example/v1/chat/completions")
    out = subprocess.run([sys.executable, "-c", "import verse_daily as v; print(repr(v.MODEL_TOKEN))"],
                         cwd=tmp_path, env=env, text=True, capture_output=True, check=True).stdout.strip()
    assert out == "''"


def test_preflight_reports_invalid_url_not_missing_token(tmp_path):
    env = {"PATH": os.defpath, "TRACK": "free", "HF_TOKEN": "hf_test", "MODEL_TOKEN": "secret",
           "MODEL_URL": "http://provider.example/v1/chat/completions"}
    out = subprocess.run([sys.executable, str(RUNNER / "preflight.py")], cwd=tmp_path, env=env,
                         text=True, capture_output=True).stdout
    assert "invalid MODEL_URL" in out and "missing MODEL_TOKEN" not in out
