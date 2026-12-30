# Engineering contract for the first DEV change

## Starting point and owners

Use the [reviewed snapshot](https://github.com/kugguk2022/zyntalic-verse-daily/tree/82ec84a7e5286fe5c6ff8320cbed81b4b2ad207c) for comparison. At planning time, main was 82ec84a, dev was bfd9cda and no remote qa branch was listed. Reconcile branch differences before editing. The first PR is a local replay reader and validation suite on dev. Pass the tests below before adding any clock trigger. Existing public v1 records remain immutable.

One person may implement multiple areas. Keep the final evaluator separate from the generator. Assign the founder production release, spending and archive permissions. The engineering lead owns code and rollback. QA owns fixtures and signs the result for a pinned commit.

## State model and commit protocol

- One logical slot per environment and scheduled UTC date plus AM or PM. Within a slot, each track has its own chain of parent revisions. A retry or late arrival keeps the assigned key. A missed window becomes an explicit missing record. Never silently give a delayed AM job the PM identity.
- Log one immutable event per turn. Required fields include schema version, environment, slot, track, turn index, parent revision, logical event ID, code revision, policy bundle, RNG version and state, model and prompt versions, source, legal moves, selected action, probability, realized move, emitted lexical spans, world before and after, outcome, cost reservation and evaluation assignment. Each reward has its own ID tied to event, objective and scorer version. Never record visitor or credential data.
- Split durable records into attempts, accepted training checkpoints, release candidates and the active public bundle. Training can continue from validated state while public releases stay frozen. Evaluation forks cannot update training or active pointers. Rollback restores a complete compatible bundle by changing a pointer, with a record of the reason.
- Append reservations with a unique request ID before sending. Count HTTP attempts, including failed calls and retries. Unknown outcomes keep the reservation. Retry only after checking remote state. Use an atomic conditional update on the budget ledger or a single authoritative allocator. A runner restart cannot create a fresh allowance.
- Each worker saves staged events and its manifest to durable storage. One coordinator validates all four manifests, their parents, counts and integrity. If the parent changed, compare existing IDs and digests before retrying. An identical commit is already complete. Quarantine differing payloads for the same ID. Only advance a verified pointer. Keep failed attempts available to diagnose quality regressions. Document gaps separately from missing scheduled work.
- Preserve the existing topic controls. Compare day-level first-try adherence to the best of seven prior UTC dates per track. Aggregate using the actual first-try and attempted-line counts. A drop over 10 percentage points blocks checkpoint acceptance for review. The quarterly two-point guardrail is a distinct comparison against the matched control.

## Policy boundaries

1. **Agent.** A legal move must be chosen first. A frozen verifier maps the reply to its actual act. Failed alignment counts against task quality. Do not retry until it passes without recording failures. Use the same prompts, templates and provider class in both arms. Log separately any difference between the requested and actual engines.
2. **Language.** Train a shared dialect with separate sender and receiver memories. Set a test concept and four plausible meanings before emission. After a later slot and a new scene, show the receiver only the message. Randomize choices and balance each answer position. Hold out concept-context pairs. Record the exact character offsets of emitted forms. Compare correct choices against controls with identical opportunities. Also shuffle the mapping to detect hidden English leakage. A receiver shown a badge, raw gloss or private sender state invalidates that trial.
3. **World.** The policy decides legal interventions under stationary transition rules. It cannot change the measured goal. For the crossing task, define success as three consecutive turns with damage at most 0.46 and water at most 0.63 by turn 12 after a held-out shock. Start with an impassable crossing. Record total interventions, collateral damage and the cost of each action. Simulate an unchanged no-action control to catch passive recovery. Preserve the same shock sequence in each paired test. Later increase training difficulty only within a reviewed range.
4. **Combined.** Require the correct word to be present, a blind receiver to recover the right meaning, a matching action to occur, and the crossing to stay passable. All conditions must hold for one success. A changed label, palette, count or English hint earns no credit. Test failure and recovery with a process restart after the utterance.

## First acceptance suite

| Test | Required observation |
|---|---|
| v1 golden replay | Reproduce the sample summary. Report the partial Free checkpoint on 26 December with 91 saved turns. |
| Two slots, one UTC date | Write two distinct identities for each track. Preserve totals, memory, world and turn counters. No premature word expiry. |
| Retry after commit timeout | Re-read the canonical record. Exactly one commit and reward. Already spent calls remain charged. |
| Race between workers | No track replaces another. A conflicting duplicate is quarantined. No public pointer advances. |
| Crash after judgement | Resume deterministically from the last durable event. Recover or explicitly flag any uncertain provider request. Never silently award credit twice. |
| Bad or absent judge | Source is marked unscored. No synthetic positive update. Keep the failure in the denominator of operational metrics. |
| Quality guard failure | Candidate retained for diagnosis. Accepted pointer unchanged. Regression cannot become the next training baseline by accident. |
| Cost or credential block | Stop provider calls. Label fallback. Keep controls and history accessible. Prohibit QA and browser writes into production. |
| Rollback | Replay the last known good bundle on runner and browser. Compare the event outputs, balances and model versions. |

## Resource allocation

Use a shared UTC-day ceiling across scheduled training, evaluation and any approved QA replacement. Per model track and slot, at most 70 generator attempts plus 6 judge attempts. Initial training-only examples follow. Evaluation slots must replace training work within this envelope.

| Track | Primary turns | Director | Councils | Word proposals and votes | Memory | Reserve for retries or evaluation |
|---|---:|---:|---:|---:|---:|---:|
| Free or Random | 40 | 0 | 5 | 6 | 1 | 18 |
| Director | 32 | 8 | 4 | 4 | 1 | 21 |

During a confirmation window, allocate one slot to frozen paired episodes on matching starting state and the other to training a separate future candidate. Shorten both arms equally if the provider budget cannot support the planned pair. Do not substitute cheaper models for one arm. The control must have identical resources. Room for six judge calls is a ceiling, not a requirement. Use fixed preselected samples. Keep public visitor traffic on a different explicit budget. If production already consumes the daily allowance, QA stays offline until a replacement budget is approved.
