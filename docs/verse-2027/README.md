# Zyntalic Verse 2027: plan, baseline and quarterly review

This folder holds the 2027 plan and the tooling for its first step (PR 1 of six).

| File | What it is |
|---|---|
| `Implementation-plan.md` | The delivery plan. Dates, caps and thresholds in it are proposals. |
| `Engineering-contract.md` | State model, policy boundaries and the acceptance suite for the DEV work. |
| `Quarterly-review.md` | Blank decision record. Copy it once per quarter. |
| `Review-kit-README.md` | The review kit's own notes on what the reader does and does not measure. |
| `Zyntalic-Quarterly-Review.ics` | Calendar reminder: 09:00 London on 1 Apr, Jul, Oct, Jan. |
| `evidence/2026-12-manifest.json` | Digests of the 36 December day files at archive revision `5838523`. |
| `reviews/` | Signed decision records, one folder per quarter. |

## What runs by itself

`.github/workflows/quarterly-review.yml` runs at 05:41 UTC on the first day of January, April, July
and October, and on demand. It pins the archive head, measures the quarter that just ended, checks that
previously reviewed day files are unchanged and uploads a pack: `audit.json`, `manifest.json`,
`review.json` and `decision-record.md`. It has read access only, uses no secrets and issues no decision.

GitHub only schedules workflows that exist on the default branch, so the timer starts once this
reaches `main`. Until then it does nothing.

CI replays the December baseline on every pull request (`golden-replay`): it downloads revision
`583852311aefd6e02ad21d4fe1d7c32d7eb83ca8`, verifies each file against the Hub's digest and the
committed manifest, and requires the audit to equal `tests/fixtures/december-baseline.json`
(3,687 turns, 35 of 36 finalized, the partial Free run of 26 December with 91 saved turns).

## Run it yourself

```sh
python runner/quarter_review.py --archive /tmp/verse-archive \
  --fetch kugguk/zyntalic-verse-archive --revision head \
  --quarter 2027-Q1 --prior-manifest docs/verse-2027/evidence/2026-12-manifest.json \
  --out review-pack
```

Use `--start` and `--end` for any other inclusive UTC window. Exit code 0 means the pack was built
from consistent evidence. It never means a gate passed.

## After each review

1. Copy `decision-record.md` to `reviews/<year>-Q<n>/` and complete the register and the decisions.
2. Copy that pack's `manifest.json` to `evidence/<year>-Q<n>-manifest.json`. The next run compares
   against the newest manifest in `evidence/`, so reviewed history stays pinned.
3. Open a pull request against `dev` with both files.

## What this does not do yet

The v1 archive has no slot keys, cost events, reward ids, world state or receiver probes, so the pack
lists those as MISSING with the reason. They arrive with PR 2 to PR 5 of the plan. Nothing here changes
the daily run, the archive, the Space or any spending.
