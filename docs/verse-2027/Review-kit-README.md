# Zyntalic Verse review kit

Use Implementation-plan.md for the editable delivery plan, Engineering-contract.md for the first implementation and Quarterly-review.md for a repeatable, read-only decision record. Copy the review form for each quarter. The calendar reminder is separate. This kit has no scheduler, credentials, inference, training or publishing code.

## Check the archive

quarter_audit.py reads a local copy of the current v1 archive with Python 3.10+ and the standard library. Run from this directory. The supplied December summary contains aggregate measures only. It is a nine-day baseline.

1. Choose a pinned revision of [the dataset](https://huggingface.co/datasets/kugguk/zyntalic-verse-archive). Its root must contain tracks/{free,director,random,rules}/state.json, index.json and the days/ files in the window. Keep all files at one revision. Verify the source independently. The operator supplies the SHA and the script records it without authenticating the download.
2. Run the tests and select an inclusive UTC date range. Paths under /path/to/ below stand for your downloaded dataset. The second command reproduces the December baseline with the exact archived revision.

```sh
python3 -m unittest -v test_quarter_audit
python3 quarter_audit.py /path/to/archive --start 2026-12-21 --end 2026-12-29 --revision 583852311aefd6e02ad21d4fe1d7c32d7eb83ca8 > reproduced.json
python3 -c "import json; assert json.load(open('reproduced.json')) == json.load(open('december-baseline.json'))"
```

3. For a quarterly run, replace both dates and the revision. For Q1 2027 the inclusive range is 2027-01-01 through 2027-03-31. Inspect incomplete runs and dates without records. A successful process exit means that the reader completed, never that a promotion passed.
4. If the schema changes, version the reader and run it against both old and new fixtures. Empty history, missing evidence, unsupported source types or a mismatched revision cannot establish a learning claim.

## What the reader measures

It checks track state against index, selected JSONL file IDs, turn continuity, source totals and judged counts. It reports exact Unicode NFC, case-insensitive, standalone word matches for linked entries. A compound or inflection can be missed. Repeated text or copied metadata can cause false positives. Evaluate genuine emission using renderer-recorded spans and delayed meaning tests once implemented.

Calls for unfinalized records remain unknown. Reconcile workflow dispatches and bills separately. Counts by date cannot identify distinct morning and evening slots. The v1 archive lacks immutable candidate lineage, accepted pointers and explicit session IDs. Never infer them from cumulative run numbers. This reader cannot measure causal treatment effects or authorize a release.
