#!/usr/bin/env python3
"""Measure a pinned local Zyntalic Verse v1 archive without loading code or using a network."""
import argparse
import collections
import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path

TRACKS = ("free", "director", "random", "rules")
DAY_FILE = re.compile(r"days/(\d{4}-\d{2}-\d{2})-run(\d{4,})\.jsonl")

def require(test, error):
    if not test:
        raise ValueError(error)

def norm(s):
    return unicodedata.normalize("NFC", s).casefold()

def linked(row, field):
    text = norm(row[field])
    return any(bool(w["word"].strip()) and re.search(r"(?<!\w)" + re.escape(norm(w["word"])) + r"(?!\w)", text) for w in row["lex"])

def audit(root, start, end, revision):
    require(start <= end, "invalid date window")
    require(re.fullmatch(r"[a-f0-9]{40}", revision), "supply the full dataset revision")
    report = {"revision_supplied_by_operator": revision, "start": str(start), "end_inclusive": str(end),
              "archive_format": "v1", "tracks": {}, "incomplete": [], "status": "DESCRIPTIVE ONLY",
              "outside_scope": ["provider bills", "live Space credentials", "policy causality", "model quality", "missing attempts outside the archive"],
              "limits": "Model and judge calls cover finalized runs only. A text match cannot prove comprehension. A second run on a date cannot prove separate scheduled slots."}
    totals = collections.Counter()
    for tr in TRACKS:
        folder = root / "tracks" / tr
        def read(name):
            path = (folder / name).resolve()
            require(path.is_relative_to(root.resolve()), "unexpected path")
            return path.read_text(encoding="utf-8")
        state = json.loads(read("state.json"))
        index = json.loads(read("index.json"))
        require(state.get("version") == 1, f"{tr}: review schema before using this reader")
        require(index["runs"] == state["runs"] and state["total_turns"] == index["total_turns"], f"{tr}: index differs from state")
        counts = collections.Counter({k:0 for k in ("runs","finalized","turns","model_turns","local_turns","judged","judged_local","tagged_turns","linked_in_raw","linked_in_display","finalized_generator_calls","finalized_judge_calls","finalized_model_runs","model_runs_at_140")})
        dates = collections.Counter()
        prior = 0
        for n,r in enumerate(index["runs"],1):
            d = dt.date.fromisoformat(r["date"])
            m = DAY_FILE.fullmatch(r["file"])
            require(r["track"]==tr and r["run"]==n and m and m[1]==r["date"] and int(m[2])==n, f"{tr} run {n}: invalid identifier")
            require(r["model_turns"]+r["local_turns"]==r["turns"],f"{tr} run {n}: turn totals")
            prior += r["turns"]
            if not start<=d<=end:
                continue
            key=f"{tr} run {n}"
            rows=[json.loads(line) for line in read(r["file"]).splitlines() if line.strip()]
            require(len(rows)==r["turns"],f"{key}: line count")
            dates[str(d)] += 1
            counts["runs"] += 1
            counts["turns"] += len(rows)
            models = judges = 0
            for i,t in enumerate(rows,prior-len(rows)+1):
                require(t["i"]==i and t["day"]==str(d) and t["run"]==n and t["track"]==tr, f"{key}: event continuity")
                src=t["source"]
                require(src.startswith(("local","model:")),f"{key}: unrecognized source")
                models+=int(src.startswith("model:"))
                if t.get("judge"):
                    judges+=1
                    counts["judged_local"]+=int(src.startswith("local"))
                if t.get("lex"):
                    counts["tagged_turns"]+=1
                    counts["linked_in_raw"]+=int(linked(t,"raw"))
                    counts["linked_in_display"]+=int(linked(t,"display"))
            require(models==r["model_turns"],f"{key}: source count")
            counts["model_turns"]+=models
            counts["local_turns"]+=len(rows)-models
            counts["judged"]+=judges
            if r.get("ended") and r.get("metrics"):
                require(r["metrics"]["judged"]==judges,f"{key}: judgement mismatch")
                counts["finalized"]+=1
                counts["finalized_generator_calls"]+=r["model_calls"]
                counts["finalized_judge_calls"]+=r["judge_calls"]
                if tr!="rules":
                    counts["finalized_model_runs"]+=1
                    counts["model_runs_at_140"]+=int(r["model_calls"]==140)
            else:
                report["incomplete"].append({"track":tr,"date":str(d),"run":n,"saved":len(rows)})
        require(prior==state["total_turns"], f"{tr}: state total")
        totals.update(counts)
        report["tracks"][tr]={"measures":dict(counts),"dates":dict(sorted(dates.items())),"days_without_records":(end-start).days+1-len(dates)}
    report["total"]=dict(totals)
    if not totals["runs"]:
        report["status"]="NO RECORDS"
    return report

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive",type=Path)
    ap.add_argument("--start",type=dt.date.fromisoformat,required=True)
    ap.add_argument("--end",type=dt.date.fromisoformat,required=True)
    ap.add_argument("--revision",required=True)
    args=ap.parse_args()
    try:
        summary=audit(args.archive,args.start,args.end,args.revision)
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as err:
        sys.exit(f"Evidence unavailable or inconsistent: {err}")
    print(json.dumps(summary,indent=2,ensure_ascii=False))
