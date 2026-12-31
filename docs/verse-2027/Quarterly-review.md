# Zyntalic Verse | Quarterly decision record

Copy this file once per quarter. State the UTC window, reviewer, independent scorer, founder decision owner and decision date. Use read-only evidence. Never publish visitor text or secrets. Do not trigger model calls, jobs or deployments to fill a missing result.

## Evidence register

| Evidence | Prior review | Current | Source URL, revision or reason missing |
|---|---|---|---|
| Runner, learning policies and workflow SHAs | | | |
| QA, deployed Space, production bundle and HF archive revisions | | | |
| Matched generator, judge, prompt and experiment versions | | | |
| Expected slots, unique completed slots, missing / late / partial | | | |
| Finalized track runs / expected (4 per slot) | | | |
| Duplicate events / rewards, lost turns and rollback drill | | | |
| Generator / judge attempts, token totals, runner minutes, actual charges | | | |
| Space live inference availability and separate cost | | | |
| Model, local, mixed, replay and unscored responses | | | |
| Linked forms emitted / eligible opportunities and delayed comprehension | | | |
| World state persistence and cross-runtime parity | | | |
| Topic adherence, diversity, fallback and holdout contamination | | | |

Distinguish development, QA, deployed and measured work. Explain discrepancies between Actions and the archive. A failed job may still have published an accepted result. A completed job can serve only rules. Every metric needs a denominator.

## Comparison protocol

Before seeing the outcomes, fix the candidate and baseline, metric definitions, seeds, difficulty strata, sample size, exclusions, tie rules, decision date and number of primary comparisons k. A new candidate or changed provider starts a new cohort. Use fresh evidence for each confirmatory review. Keep repeated monitoring descriptive. Preserve a blinded holdout unavailable to the training process.

For each eligible UTC day compute the paired difference by track. Balance track assignments over time. Do not count individual turns as independent. Resample contiguous seven-day blocks of the matched daily series with a recorded seed and at least 10,000 replicates. Report the one-sided 0.05/k lower quantile and sensitivity to longer blocks. For agent preference compare the score with 0.50. For gains compare with zero. Use a predeclared power calculation with pilot variance and dependence, in addition to the minimum 42 distinct days over at least eight weeks. Missing pairs or sparse time blocks that can change the decision require HOLD. Never extend the same test by repeatedly checking until it passes.

| Component | Practical bar | Candidate / control / effect / lower bound | Evidence and verdict |
|---|---|---|---|
| Agents | Blind preference at least 55%, ties worth half | | |
| Language | At least 80% correct, at least +10 percentage points | | |
| World | At least +10 points in recovery, no illegal transitions | | |
| Joint release | At least +10 points in successful end-to-end trials | | |

Record the guardrails from page 5 of the plan. Report performance including all assigned tasks, then show clean model-only results separately. An outage, dropped reply or missing required word cannot quietly leave the denominator. The 2026 sample is descriptive and cannot stand in for a matched control.

## Decision and follow-through

For each component and the joint release, choose PROMOTE, HOLD, REVISE or ROLL BACK. State whether the evidence is causal, descriptive or missing. Link one failing example, last known good bundle and the previous decision. Founder approval is required for promotion or spend.

| Priority | Change | Responsible role | Acceptance test | Retest by |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |

For Q1 2027 assess readiness. For Q2 review individual policies. For Q3 test integration and drift. For Q4 review retention after 30 and 90 days and compare actual cost per successful episode. If a capability was never shipped, say so and keep its performance unknown.
