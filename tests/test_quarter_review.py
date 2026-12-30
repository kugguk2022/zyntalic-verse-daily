"""No-network tests for the read-only quarterly review pack."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runner"))
import archive_snapshot as snap  # noqa: E402
import quarter_review as qr  # noqa: E402

REV = "b" * 40
TRACKS = ("free", "director", "random", "rules")


def write_archive(root, days=("2027-01-01", "2027-01-02"), partial=("free", "2027-01-02"), skip=()):
    """A tiny v1 archive: one run per track per day, one model line and one local line each."""
    for tr in TRACKS:
        folder = root / "tracks" / tr
        (folder / "days").mkdir(parents=True)
        runs, i = [], 0
        for day in days:
            if (tr, day) in skip:
                continue
            n = len(runs) + 1
            file = f"days/{day}-run{n:04d}.jsonl"
            rows = []
            for src in (("local", "local") if tr == "rules" else ("model:test", "local")):
                i += 1
                rows.append(dict(i=i, track=tr, run=n, day=day, source=src, raw="x", display="nora here",
                                 lex=[dict(word="nora")] if src == "local" else [],
                                 judge=dict(coherence=4) if src != "local" else None))
            models = sum(r["source"].startswith("model:") for r in rows)
            run = dict(track=tr, date=day, run=n, file=file, turns=2, model_turns=models,
                       local_turns=2 - models, model_calls=140 if models else 0, judge_calls=models)
            if (tr, day) != partial:
                run.update(ended=f"{day}T20:00:00Z", metrics=dict(judged=models))
            (folder / file).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            runs.append(run)
        index = dict(runs=runs, total_turns=i)
        (folder / "index.json").write_text(json.dumps(index))
        (folder / "state.json").write_text(json.dumps(dict(version=1, **index)))
    return root


@pytest.mark.parametrize("today,label,start,end", [
    ("2027-04-01", "2027-Q1", "2027-01-01", "2027-03-31"),
    ("2027-07-01", "2027-Q2", "2027-04-01", "2027-06-30"),
    ("2027-10-01", "2027-Q3", "2027-07-01", "2027-09-30"),
    ("2028-01-01", "2027-Q4", "2027-10-01", "2027-12-31"),
    ("2027-05-20", "2027-Q1", "2027-01-01", "2027-03-31"),   # a late review still covers the finished quarter
    ("2028-04-01", "2028-Q1", "2028-01-01", "2028-03-31"),   # leap year
    ("2027-03-31", "2026-Q4", "2026-10-01", "2026-12-31"),   # the last day of a quarter is not yet reviewable
    ("2027-12-31", "2027-Q3", "2027-07-01", "2027-09-30"),
])
def test_preceding_quarter(today, label, start, end):
    assert qr.preceding_quarter(dt.date.fromisoformat(today)) == (
        label, dt.date.fromisoformat(start), dt.date.fromisoformat(end))


def test_parse_quarter_label():
    assert qr.quarter_window("2027-Q2") == (dt.date(2027, 4, 1), dt.date(2027, 6, 30))
    with pytest.raises(ValueError, match="quarter"):
        qr.quarter_window("2027-Q5")


def build(tmp_path, **kw):
    root = write_archive(tmp_path / "archive", **{k: kw.pop(k) for k in ("days", "partial", "skip") if k in kw})
    return qr.build(root, dt.date(2027, 1, 1), dt.date(2027, 1, 3), REV, label="test", **kw)


def test_record_counts_expected_slots_and_keeps_missed_days_visible(tmp_path):
    rec = build(tmp_path)
    ops = rec["evidence"]["operations"]
    assert ops["days_in_window"] == 3
    assert ops["expected_track_runs"] == {"value": 12, "basis": "one scheduled v1 slot per UTC day, 4 tracks"}
    assert ops["finalized_track_runs"] == 7          # 8 saved, one partial
    assert ops["track_days_without_records"] == 4    # 2027-01-03 on every track
    assert ops["missing_dates"]["free"] == ["2027-01-03"]
    assert ops["incomplete"] == [{"track": "free", "date": "2027-01-02", "run": 2, "saved": 2}]


def test_a_missed_track_day_is_named_not_averaged_away(tmp_path):
    rec = build(tmp_path, skip={("director", "2027-01-01")})
    assert rec["evidence"]["operations"]["missing_dates"]["director"] == ["2027-01-01", "2027-01-03"]


def test_every_measure_carries_its_denominator(tmp_path):
    ev = build(tmp_path)["evidence"]
    assert ev["sources"] == {"model_turns": 6, "local_turns": 10, "turns": 16,
                             "judged": 6, "judged_local": 0}
    assert ev["language"] == {"linked_in_display": 10, "linked_in_raw": 0, "tagged_turns": 10}
    assert ev["calls"]["finalized_generator_calls"] == 700     # the partial run's calls stay unknown
    assert ev["calls"]["finalized_model_runs"] == 5


def test_unmeasured_evidence_is_missing_with_a_reason_never_zero(tmp_path):
    missing = build(tmp_path)["evidence"]["missing"]
    for key in ("charges_and_tokens", "runner_minutes", "duplicate_rewards", "delayed_comprehension",
                "cross_runtime_parity", "holdout_contamination", "matched_control", "slot_identity"):
        assert missing[key] and isinstance(missing[key], str), key
    assert qr.find_zero_placeholders(missing) == []


def test_record_never_issues_a_decision(tmp_path):
    rec = build(tmp_path)
    assert rec["status"] == "DESCRIPTIVE ONLY"
    assert rec["decisions"] == {k: None for k in ("agents", "language", "world", "joint_release")}


def test_integrity_compares_against_the_prior_manifest(tmp_path):
    root = write_archive(tmp_path / "archive")
    prior = snap.local_manifest(root)
    prior["revision"] = "c" * 40
    day = root / "tracks/rules/days/2027-01-01-run0001.jsonl"
    rows = [json.loads(line) for line in day.read_text().splitlines()]
    rows[0]["display"] = "nora here, quietly edited"     # same counts, different content
    day.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    rec = qr.build(root, dt.date(2027, 1, 1), dt.date(2027, 1, 3), REV, label="test", prior_manifest=prior)
    assert rec["integrity"]["altered"] == ["tracks/rules/days/2027-01-01-run0001.jsonl"]
    assert rec["status"] == "INTEGRITY FAILURE"


def test_without_a_prior_manifest_integrity_is_unknown_not_clean(tmp_path):
    rec = build(tmp_path)
    assert rec["integrity"] == {"prior_revision": None,
                                "reason": "no prior manifest supplied; altered events cannot be ruled out"}


def test_inconsistent_archive_is_reported_as_unavailable_evidence(tmp_path):
    root = write_archive(tmp_path / "archive")
    (root / "tracks/free/index.json").write_text(json.dumps(dict(runs=[], total_turns=0)))
    with pytest.raises(ValueError, match="index differs"):
        qr.build(root, dt.date(2027, 1, 1), dt.date(2027, 1, 3), REV, label="test")


def test_markdown_pack_shows_denominators_and_the_blank_decision_form(tmp_path):
    rec = build(tmp_path, code_revision="d" * 40)
    template = (ROOT / "docs/verse-2027/Quarterly-review.md").read_text(encoding="utf-8")
    text = qr.render(rec, template)
    assert "7 / 12" in text                      # finalized / expected
    assert "10 / 10" in text                     # linked forms / tagged turns
    assert REV in text and "d" * 40 in text
    assert "MISSING" in text and "DESCRIPTIVE ONLY" in text
    assert "## Decision and follow-through" in text           # the human form follows, untouched
    assert template in text


def test_cli_writes_the_pack_and_matches_an_expected_summary(tmp_path, capsys):
    root = write_archive(tmp_path / "archive")
    out = tmp_path / "out"
    args = ["--archive", str(root), "--revision", REV, "--start", "2027-01-01", "--end", "2027-01-03",
            "--out", str(out)]
    assert qr.main(args) == 0
    audit = json.loads((out / "audit.json").read_text())
    assert audit["total"]["turns"] == 16
    assert json.loads((out / "manifest.json").read_text())["revision"] == REV
    assert (out / "decision-record.md").exists() and (out / "review.json").exists()

    expected = tmp_path / "expected.json"
    expected.write_text(json.dumps(audit))
    assert qr.main(args + ["--expect", str(expected)]) == 0
    audit["total"]["turns"] = 17
    expected.write_text(json.dumps(audit))
    assert qr.main(args + ["--expect", str(expected)]) == 1
    assert "does not reproduce" in capsys.readouterr().err


def test_cli_fails_on_altered_history_but_still_writes_the_pack(tmp_path):
    root = write_archive(tmp_path / "archive")
    prior = snap.local_manifest(root)
    prior["revision"] = "c" * 40
    (tmp_path / "prior.json").write_text(json.dumps(prior))
    day = root / "tracks/rules/days/2027-01-01-run0001.jsonl"
    day.write_text(day.read_text().replace("nora here", "nora  here"))
    out = tmp_path / "out"
    code = qr.main(["--archive", str(root), "--revision", REV, "--start", "2027-01-01", "--end", "2027-01-03",
                    "--out", str(out), "--prior-manifest", str(tmp_path / "prior.json")])
    assert code == 1
    assert json.loads((out / "review.json").read_text())["status"] == "INTEGRITY FAILURE"


def test_december_baseline_fixture_matches_the_plan_headline():
    base = json.loads((ROOT / "tests/fixtures/december-baseline.json").read_text())
    assert (base["total"]["turns"], base["total"]["finalized"], base["total"]["runs"]) == (3687, 35, 36)
    assert base["incomplete"] == [{"track": "free", "date": "2026-12-26", "run": 6, "saved": 91}]
    manifest = json.loads((ROOT / "docs/verse-2027/evidence/2026-12-manifest.json").read_text())
    assert manifest["revision"] == base["revision_supplied_by_operator"]
    assert len(manifest["files"]) == 36
    assert all(len(f["oid"]) == 40 and f["size"] > 0 for f in manifest["files"].values())


class HubOverFolder:
    """A stand-in for HfApi that serves a local folder as the dataset at one revision."""

    def __init__(self, source, head):
        self.source, self.head, self.requested = Path(source), head, set()

    def dataset_info(self, repo, expand=None):
        from types import SimpleNamespace
        return SimpleNamespace(sha=self.head)

    def list_repo_tree(self, repo, path_in_repo=None, recursive=False, revision=None, repo_type=None):
        from types import SimpleNamespace
        self.requested.add(revision)
        for path, meta in snap.local_manifest(self.source)["files"].items():
            yield SimpleNamespace(path=path, size=meta["size"], blob_id=meta["oid"], lfs=None)

    def hf_hub_download(self, repo, filename, repo_type=None, revision=None, local_dir=None):
        self.requested.add(revision)
        out = Path(local_dir) / filename
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((self.source / filename).read_bytes())
        return str(out)


def test_cli_fetch_pins_the_head_once_and_reads_only_that_revision(tmp_path, monkeypatch):
    import huggingface_hub
    hub = HubOverFolder(write_archive(tmp_path / "hub"), REV)
    monkeypatch.setattr(huggingface_hub, "HfApi", lambda: hub)
    out = tmp_path / "out"
    code = qr.main(["--archive", str(tmp_path / "download"), "--fetch", "example/archive", "--revision", "head",
                    "--quarter", "2027-Q1", "--out", str(out)])
    assert code == 0
    assert hub.requested == {REV}
    record = json.loads((out / "review.json").read_text())
    assert (record["archive_revision"], record["archive_repo"]) == (REV, "example/archive")
    assert record["evidence"]["operations"]["expected_track_runs"]["value"] == 90 * 4
    assert json.loads((out / "manifest.json").read_text())["revision"] == REV


def test_cli_without_dates_reviews_the_preceding_quarter(tmp_path):
    out = tmp_path / "out"
    code = qr.main(["--archive", str(write_archive(tmp_path / "archive")), "--revision", REV,
                    "--today", "2027-04-01", "--out", str(out)])
    assert code == 0
    record = json.loads((out / "review.json").read_text())
    assert (record["review"], record["start"], record["end_inclusive"]) == ("2027-Q1", "2027-01-01", "2027-03-31")


def test_long_gaps_are_shown_as_date_ranges():
    assert qr.date_ranges(["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-31", "2026-11-01", "2026-12-25"]) == \
        "2026-10-01 to 2026-10-03, 2026-10-31 to 2026-11-01, 2026-12-25"
    assert qr.date_ranges([]) == ""


def test_a_quarter_with_mostly_missing_days_stays_readable(tmp_path):
    root = write_archive(tmp_path / "archive", days=("2027-03-30", "2027-03-31"), partial=None)
    rec = qr.build(root, dt.date(2027, 1, 1), dt.date(2027, 3, 31), REV, label="2027-Q1")
    text = qr.render(rec, "FORM")
    assert "free: 2027-01-01 to 2027-03-29" in text
    assert "8 / 360" in text
    assert rec["evidence"]["operations"]["missing_dates"]["free"][0] == "2027-01-01"    # JSON keeps every date


def test_an_unindexed_day_file_makes_the_evidence_inconsistent(tmp_path):
    root = write_archive(tmp_path / "archive")
    days = root / "tracks/random/days"
    (days / "2027-01-02-run0009.jsonl").write_bytes((days / "2027-01-02-run0002.jsonl").read_bytes())
    with pytest.raises(ValueError, match="random: day files and run history disagree"):
        qr.build(root, dt.date(2027, 1, 1), dt.date(2027, 1, 3), REV, label="test")


def test_an_unindexed_day_file_outside_the_window_is_still_rejected(tmp_path):
    root = write_archive(tmp_path / "archive")
    (root / "tracks/rules/days/2026-06-01-run0007.jsonl").write_text("{}\n")
    with pytest.raises(ValueError, match="rules: day files and run history disagree"):
        qr.build(root, dt.date(2027, 1, 1), dt.date(2027, 1, 3), REV, label="test")
