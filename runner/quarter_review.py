#!/usr/bin/env python3
"""Build the read-only evidence pack for a Zyntalic Verse quarterly review.

Reads one pinned revision of the archive, measures it with quarter_audit, checks
that already-reviewed day files are unchanged, and writes:

  audit.json           the reader's summary for the window
  manifest.json        digests of every evidence file at the pinned revision
  review.json          the evidence register, each measure with its denominator
  decision-record.md   the measured evidence followed by the blank decision form

It never calls a model, starts a job, deploys or writes to the archive, and it
never issues PROMOTE, HOLD, REVISE or ROLL BACK: those belong to the reviewers.
Exit 0 means the pack was built from consistent evidence, never that a gate passed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import archive_snapshot as snap  # noqa: E402
from quarter_audit import TRACKS, audit  # noqa: E402

TEMPLATE = HERE.parent / "docs" / "verse-2027" / "Quarterly-review.md"
QUARTER = re.compile(r"(\d{4})-Q([1-4])")
COMPONENTS = ("agents", "language", "world", "joint_release")

# What the v1 archive cannot show. A reviewer must source these elsewhere or record them as missing.
MISSING = {
    "charges_and_tokens": "v1 records carry no token counts, cost reservations or charges; reconcile provider bills separately",
    "runner_minutes": "not in the archive; read from GitHub Actions usage for the window",
    "unfinalized_calls": "generator and judge calls are recorded for finalized runs only",
    "slot_identity": "v1 has no slot keys; a second record on one date cannot prove separate AM and PM slots",
    "late_or_retried_slots": "v1 has no session ids or scheduled-time field; compare with workflow run history",
    "duplicate_rewards": "v1 has no reward ids; duplicate credit cannot be detected from the archive",
    "lost_turns": "only turns that reached the archive are visible; see incomplete runs and the workflow logs",
    "rollback_drill": "no drill is recorded in the archive",
    "space_live_inference": "read https://kugguk-zyntalic-dual.hf.space/api/verse/status on the review day; cost is billed separately",
    "deployed_revisions": "Space, QA and production bundle revisions are not in the archive",
    "model_and_prompt_versions": "v1 records the source model name only, not model revision or prompt version",
    "unscored_and_replay_sources": "v1 sources are model or local only; mixed, replay and unscored are not typed",
    "delayed_comprehension": "no receiver probes exist in v1; a text match cannot prove comprehension",
    "cross_runtime_parity": "world state is not persisted in v1; runner and browser transitions are not comparable",
    "holdout_contamination": "no holdout assignment is recorded in v1",
    "topic_adherence_and_diversity": "per-run metrics exist in index.json but are not aggregated by this reader",
    "matched_control": "no frozen control ran; nothing in this pack is a causal comparison",
}


def quarter_window(label: str) -> tuple[dt.date, dt.date]:
    m = QUARTER.fullmatch(label or "")
    if not m:
        raise ValueError("quarter must look like 2027-Q1")
    year, q = int(m[1]), int(m[2])
    start = dt.date(year, 3 * q - 2, 1)
    nxt = dt.date(year + (q == 4), 1 if q == 4 else 3 * q + 1, 1)
    return start, nxt - dt.timedelta(days=1)


def preceding_quarter(today: dt.date) -> tuple[str, dt.date, dt.date]:
    """The last full UTC calendar quarter before today."""
    q = (today.month - 1) // 3          # 0-based current quarter
    year, prev = (today.year - 1, 4) if q == 0 else (today.year, q)
    label = f"{year}-Q{prev}"
    return (label, *quarter_window(label))


def build(root: Path, start: dt.date, end: dt.date, revision: str, *, label: str,
          prior_manifest: dict | None = None, code_revision: str | None = None,
          repo: str | None = None, manifest: dict | None = None) -> dict:
    """Measure one window. Raises ValueError (or OSError) when the evidence is inconsistent."""
    report = audit(Path(root), start, end, revision)
    current = manifest or {**snap.local_manifest(root), "repo": repo, "revision": revision}
    # The reader follows index.json, so a day file the index does not list would be left out of every
    # measure without a trace. The daily run's own preflight refuses that state; so does the review.
    for tr in TRACKS:
        indexed = {f"tracks/{tr}/{r['file']}" for r in json.loads(
            (Path(root) / "tracks" / tr / "index.json").read_text(encoding="utf-8"))["runs"]}
        on_hand = {p for p in current["files"] if p.startswith(f"tracks/{tr}/days/")}
        if indexed != on_hand:
            raise ValueError(f"{tr}: day files and run history disagree: "
                             + ", ".join(sorted(indexed ^ on_hand)[:5]))
    days = (end - start).days + 1
    all_days = [str(start + dt.timedelta(days=n)) for n in range(days)]
    total, tracks = report["total"], report["tracks"]
    missing_dates = {tr: [d for d in all_days if d not in tracks[tr]["dates"]] for tr in TRACKS}
    repeated = {tr: sorted(d for d, n in tracks[tr]["dates"].items() if n > 1) for tr in TRACKS}

    if prior_manifest:
        integrity = snap.compare(prior_manifest, current)
    else:
        integrity = {"prior_revision": None,
                     "reason": "no prior manifest supplied; altered events cannot be ruled out"}
    broken = bool(integrity.get("altered") or integrity.get("missing"))
    status = "INTEGRITY FAILURE" if broken else report["status"]

    return {
        "review": label, "start": str(start), "end_inclusive": str(end),
        "archive_repo": repo, "archive_revision": revision, "code_revision": code_revision,
        "status": status,
        "evidence": {
            "operations": {
                "days_in_window": days,
                "expected_track_runs": {"value": days * len(TRACKS),
                                        "basis": "one scheduled v1 slot per UTC day, 4 tracks"},
                "saved_track_runs": total.get("runs", 0),
                "finalized_track_runs": total.get("finalized", 0),
                "track_days_without_records": sum(len(v) for v in missing_dates.values()),
                "missing_dates": missing_dates,
                "dates_with_more_than_one_record": repeated,
                "incomplete": report["incomplete"],
            },
            "sources": {k: total.get(k, 0) for k in ("model_turns", "local_turns", "turns", "judged", "judged_local")},
            "language": {k: total.get(k, 0) for k in ("linked_in_display", "linked_in_raw", "tagged_turns")},
            "calls": {k: total.get(k, 0) for k in ("finalized_generator_calls", "finalized_judge_calls",
                                                   "finalized_model_runs", "model_runs_at_140")},
            "missing": dict(MISSING),
        },
        "integrity": integrity,
        "decisions": {c: None for c in COMPONENTS},
        "audit": report,
    }


def date_ranges(days: list[str]) -> str:
    """Collapse consecutive ISO dates: a missed month reads as one range, not thirty entries."""
    spans = []
    for d in sorted(dt.date.fromisoformat(x) for x in days):
        if spans and (d - spans[-1][1]).days == 1:
            spans[-1][1] = d
        else:
            spans.append([d, d])
    return ", ".join(str(a) if a == b else f"{a} to {b}" for a, b in spans)


def find_zero_placeholders(missing: dict) -> list[str]:
    """Guard for 'never treat missing data as a zero': every missing item needs a reason in words."""
    return [k for k, v in missing.items() if not isinstance(v, str) or not v.strip() or v.strip() in {"0", "0.0"}]


def render(record: dict, template: str) -> str:
    ev, ops = record["evidence"], record["evidence"]["operations"]
    src, lang, calls, integ = ev["sources"], ev["language"], ev["calls"], record["integrity"]
    expected = ops["expected_track_runs"]

    def dates(per_track):
        shown = [f"{tr}: {date_ranges(v)}" for tr, v in per_track.items() if v]
        return "; ".join(shown) or "none"

    if integ.get("prior_revision"):
        integrity = (f"{integ['unchanged']} / {integ['checked']} previously reviewed day files unchanged since "
                     f"`{integ['prior_revision']}`; altered: {', '.join(integ['altered']) or 'none'}; "
                     f"missing: {', '.join(integ['missing']) or 'none'}")
    else:
        integrity = f"MISSING: {integ['reason']}"
    incomplete = "; ".join(f"{i['track']} {i['date']} run {i['run']} ({i['saved']} turns saved)"
                           for i in ops["incomplete"]) or "none"
    rows = [
        ("Archive", f"`{record['archive_repo'] or 'local copy'}` at `{record['archive_revision']}`"),
        ("Runner code", f"`{record['code_revision']}`" if record["code_revision"] else "MISSING: not supplied"),
        ("Window (UTC, inclusive)", f"{record['start']} to {record['end_inclusive']}, {ops['days_in_window']} days"),
        ("Finalized track runs / expected", f"{ops['finalized_track_runs']} / {expected['value']} ({expected['basis']})"),
        ("Saved track runs / expected", f"{ops['saved_track_runs']} / {expected['value']}"),
        ("Incomplete runs", incomplete),
        ("Track-days without a record", f"{ops['track_days_without_records']} / {expected['value']}: {dates(ops['missing_dates'])}"),
        ("Dates with more than one record", dates(ops["dates_with_more_than_one_record"])),
        ("Model turns / all turns", f"{src['model_turns']} / {src['turns']}"),
        ("Local turns / all turns", f"{src['local_turns']} / {src['turns']}"),
        ("Judged local replies / judged", f"{src['judged_local']} / {src['judged']}"),
        ("Linked form in displayed text / tagged turns", f"{lang['linked_in_display']} / {lang['tagged_turns']}"),
        ("Linked form in raw text / tagged turns", f"{lang['linked_in_raw']} / {lang['tagged_turns']}"),
        ("Model runs at the 140-call ceiling / finalized model runs", f"{calls['model_runs_at_140']} / {calls['finalized_model_runs']}"),
        ("Generator / judge calls, finalized runs only", f"{calls['finalized_generator_calls']} / {calls['finalized_judge_calls']}"),
        ("Earlier day files unchanged", integrity),
    ]
    out = [f"# Zyntalic Verse | {record['review']} machine-read evidence", "",
           f"Status: **{record['status']}**. This section is measured from the archive only. It is not a decision, "
           "and nothing in it is a causal comparison. Copy what you rely on into the register below and record its source.",
           "", "| Measure | Value |", "|---|---|"]
    out += [f"| {name} | {value} |" for name, value in rows]
    out += ["", "## Not measurable from this archive", "",
            "Each item is MISSING, with the reason. None of them is a zero.", ""]
    out += [f"- **{key.replace('_', ' ')}**: MISSING. {why}" for key, why in ev["missing"].items()]
    out += ["", "---", "", template]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, required=True, help="local folder holding tracks/ (download target with --fetch)")
    ap.add_argument("--fetch", metavar="REPO", help="download this dataset at the pinned revision first (read-only)")
    ap.add_argument("--revision", required=True, help="full commit SHA, or 'head' with --fetch to pin the current head")
    ap.add_argument("--quarter", help="for example 2027-Q1; default is the last full quarter before --today")
    ap.add_argument("--today", type=dt.date.fromisoformat, help="UTC date used to pick the preceding quarter")
    ap.add_argument("--start", type=dt.date.fromisoformat)
    ap.add_argument("--end", type=dt.date.fromisoformat)
    ap.add_argument("--prior-manifest", type=Path, help="manifest.json of the previous review")
    ap.add_argument("--expect", type=Path, help="audit summary this run must reproduce exactly")
    ap.add_argument("--code-revision")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    try:
        if bool(args.start) != bool(args.end):
            raise ValueError("give both --start and --end, or neither")
        if args.start:
            start, end, label = args.start, args.end, args.quarter or f"{args.start} to {args.end}"
        elif args.quarter:
            (start, end), label = quarter_window(args.quarter), args.quarter
        else:
            label, start, end = preceding_quarter(args.today or dt.datetime.now(dt.timezone.utc).date())
        revision, manifest = args.revision, None
        if args.fetch:
            from huggingface_hub import HfApi
            api = HfApi()
            if revision == "head":
                revision = snap.resolve_head(api, args.fetch)
            manifest = snap.fetch(api, args.fetch, revision, args.archive)
        prior = json.loads(args.prior_manifest.read_text(encoding="utf-8")) if args.prior_manifest else None
        record = build(args.archive, start, end, revision, label=label, prior_manifest=prior,
                       code_revision=args.code_revision, repo=args.fetch, manifest=manifest)
        if manifest is None:
            manifest = {**snap.local_manifest(args.archive), "repo": None, "revision": revision}
        template = TEMPLATE.read_text(encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as err:
        print(f"Evidence unavailable or inconsistent: {err}", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)

    def dump(name, data):
        (args.out / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    dump("audit.json", record["audit"])
    dump("manifest.json", manifest)
    dump("review.json", record)
    (args.out / "decision-record.md").write_text(render(record, template), encoding="utf-8")
    print(f"{label}: {record['status']}; pack written to {args.out}")

    failed = False
    if record["status"] == "INTEGRITY FAILURE":
        print("Previously reviewed day files changed or disappeared: " +
              ", ".join(record["integrity"]["altered"] + record["integrity"]["missing"]), file=sys.stderr)
        failed = True
    if args.expect and json.loads(args.expect.read_text(encoding="utf-8")) != record["audit"]:
        print(f"The audit does not reproduce {args.expect}", file=sys.stderr)
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
