# Zyntalic Verse | 2027 implementation and quarterly review plan

Prepared 30 December 2026. All future dates, caps and thresholds are proposals.

## 1. Zyntalic Verse in 2027

Build a world where ASCI and ASCI2 can learn new words, change their behaviour and recover from the consequences of their actions. Test each ability separately before combining them.

- **3,687** archived turns

- **35 / 36** finalized track runs

- **0 / 2,077** linked word in output

- **34 / 312** judged local replies

### Start with a test the current system cannot pass

ASCI invents a word for a damaged crossing. In a later session, ASCI2 must recognize it in a new sentence, choose a legal repair and reopen the crossing. Restart the runner halfway through. The same saved events must reproduce the result in the browser.

**Proposed first release**

Run an isolated, twice-daily experiment. Keep the public translator stable. A new policy earns a release only when it beats its frozen comparison on unseen tasks and survives a restart and rollback drill.

### What the December archive establishes

| Finding | Evidence from 21–29 December 2026 | Design response |
| --- | --- | --- |
| Language | 109 adopted entries across tracks. No tagged line contained its linked word as a standalone token in raw or displayed text. | Record emitted word spans and test whether the other agent understands them later. |
| Agents | In 1,000 paired local trials, using learned weights changed 716 move labels and zero spoken lines. | Select the action first. Check that the generated reply expresses it. Separate model and fallback results. |
| World | The browser simulates a floodgate. The scheduled job persists scene settings and agent memory. | Give the runner and browser one transition model and one versioned world state. |
| Reliability | The 26 December Free run lost its last 12 turns at a checkpoint conflict. The archive stops at turn 606 for that session. | Recover events before applying credit. Quarantine partial sessions and keep the last accepted state. |

### Scope and authority

The baseline is a nine-day snapshot, not a full quarter. The local trial compares neutral and archived ASCI weights using matched seeds. It establishes a fallback defect only. No causal improvement by the hosted models has been demonstrated.

The dates, resource limits and decision thresholds in this plan are proposals. The founder owns release and spending decisions. Engineering owns delivery. An independent reviewer owns the held-out evaluation.

## 2. What will actually learn

Keep the base Zyntalic translator reproducible. Add versioned decisions around it. Each decision needs an observable consequence, a reward and a way to turn learning off.

### Agent behaviour  /  select the move before the sentence

Give ASCI and ASCI2 separate contextual bandits. Inputs include the topic, preceding move, relationship state, world danger and valid actions. Start with regularized linear estimates, 10% exploration among legal moves and logged selection probabilities. Freeze exploration for evaluation.

Pass the chosen move to the generator or choose a matching local template. A separate check verifies that the reply expressed it. Use a normalized reward of 40% coherence, 30% engagement and 30% task progress, gated by topic adherence. Score failed attempts as failures in evaluation. Never give a model credit for a template or replay.

### Language  /  reward communication

Maintain a per-track lexicon with concept ID, form, origin, status, usage spans and receiver history. Keep candidate, active and dormant states. Reject collisions and preserve the original translation for replay. A deterministic renderer inserts the selected form at a verified semantic span. Abstain when alignment is uncertain.

Use a bandit to choose between the base expression and proposed forms. The receiver sees only the rendered message and its own learned memory. Reward correct interpretation and later reuse in a different context. Penalize ambiguity and repetition. Keep held-out probes out of updates.

### Environment  /  learn consequences over time

Share the transition rules in verse-world.js with the scheduled runner through a deterministic Node adapter. Persist gate, water, pressure, damage, support, signal, elapsed turns and random state. Keep physics fixed within each experiment. Verify identical transitions in Node and the browser.

Start with tabular Q-learning over discretized state and legal interventions. Reward recovery sustained for three turns, subtract damage and intervention cost, and penalize invalid choices. A bounded scenario selector can later adapt which stresses recur. Freeze the challenge distribution during evaluation to prevent easier worlds from inflating success.

### Connect training to the public experience

Training creates a candidate bundle. The Space loads only the released bundle and shows its version, word origins and replay status. Use synthetic agents for learning. Keep visitor conversations out of the training archive. A public interaction can demonstrate a policy without changing it.

**Causal test**

Repeat the crossing task with the coined form swapped, the agent policy frozen, then the world action disabled. If the measured outcome survives every intervention, the test has failed to isolate what caused it.

## 3. Two sessions, one budget

Proposed starts are 06:17 and 18:17 UTC. Each slot lasts at most 60 minutes. The four tracks run in parallel. The current workflow starts once at 18:17 UTC for about two hours.

| Track | Per slot | Initial turn target | Daily attempt ceiling |
| --- | --- | --- | --- |
| Free | 70 generator + 6 judge | Up to 40 | 152 |
| Director | 70 generator + 6 judge | Up to 32 | 152 |
| Random | 70 generator + 6 judge | Up to 40 | 152 |
| Rules | No model calls | Local control only | 0 |
| Total | 228 attempts | Two slots per day | 420 generator + 36 judge |

24 of 26 finalized model runs reached 140 generator calls. Count retries, memory, votes, councils, director beats and evaluation inside the limits. Reserve before dispatch in a durable daily ledger. A failed request or restart cannot replenish the allowance.

Two slots preserve 480 nominal runner-minutes a day before setup. Splitting runs adds setup overhead. Record input and output tokens, actual charges, runner minutes and live Space costs separately. If pricing, approved limits or usage data are missing, use offline simulations only.

### Write once, validate, then publish

| Step | Implementation and acceptance condition |
| --- | --- |
| 1  Claim a slot | Use environment, scheduled UTC date, AM or PM and track as the stable key. Retries reuse it. Resume from the last durable event and never score a turn twice. |
| 2  Save evidence | Write immutable events with parent revision, seed, action, typed source, model and policy versions, reward and cost references. A single coordinator commits the manifest after checking all four tracks. |
| 3  Validate state | Verify event continuity, totals, budgets and regression checks before advancing the accepted pointer. On conflict, re-read the parent and reconcile event IDs. Quarantine conflicting histories. |
| 4  Recover | Roll back agent, lexicon, memory and world versions together. Retain the audit trail and spend ledger. Prove an interrupted save and duplicate dispatch reproduce the same accepted state. |

**Preserve time semantics**

Count dormancy, streaks and regression windows by distinct UTC dates. Carry turn counters across slots for word proposals every 18 turns, councils every 8, memory every 40 and director beats every 4. A missed session stays visible.

## 4. From DEV to a release decision

Use small, reversible pull requests against dev. Dates are checkpoints. A missed gate holds the release, even when the next quarter has begun.

| Target / owner | Work and code boundary | Proof required before advancing |
| --- | --- | --- |
| 4–15 Jan / Platform | PR 1. Pin the baseline. Add archive inspection, source attribution and cost events in runner/archive_io.py and verse_daily.py. | Reproduce 3,687 turns, isolate the incomplete run and reject missing, repeated or altered events. Record the last good revision. |
| 18–29 Jan / Platform | PR 2. Add slot keys, transactional publish, shared spend ledger and an isolated QA workflow. Keep production cron unchanged. | Simulate two same-day starts, races, retries, delayed jobs and an ambiguous commit. Verify one reward per event and a safe rollback. |
| 1–12 Feb / Agent lead | PR 3. Introduce action selection in runner/evolution.py and enforce it when rendering dialogue. Retain the former policy as a control. | Repeat 1,000 paired cases. Show changes in relevant spoken behaviour and successful task actions, with no credit for fallback text. |
| 15–26 Feb / Language lead | PR 4. Add a Verse-only lexical renderer, receiver memory and delayed comprehension probes. Keep the PyPI default stable. | Prove exact spans in raw and rendered output. Shuffling the word mapping should reduce receiver accuracy to chance. |
| 1–12 Mar / Simulation | PR 5. Integrate the world adapter, legal actions and delayed recovery credit. Expose read-only policy and scene versions in the Space. | Replay 1,000 seeded transitions with matching state across runtimes. Reject illegal actions. Restore a damaged crossing after restart. |
| 15–31 Mar / QA lead | PR 6. Run a protected QA pilot and a rollback drill. Keep evaluation output separate from training and public state. | Require seven consecutive days with 14 slots and 56 finalized track records. If access or cost approval is missing, qualify offline only. |

### Keep the environments separate

Start DEV from a reviewed reconciliation of main and dev. The existing workflow forces non-main branches into dry mode. Configure QA with its own archive, scoped identity and explicit spend limits. Only an approved release may change main or the public Space. Keep the revoked OpenAI key disabled.

Use the published configuration as the control. Keep the candidate in shadow mode until review. Route one approved track through a canary release before expanding to others. Stop the canary on any integrity failure or breached cost limit.

### Parallel connector repairs

Test authenticated web requests through a server-side adapter. Fix or label the chiasmus fallback. Confirm the deployed logging revision and the Space’s isolated inference credential before claiming live replies. Repeat the wheel, CLI, MCP and live Lab checks at each promotion.

## 5. What earns a promotion

Use the first seven days to prove the system operates safely. Use fresh, matched evaluations to decide whether it learned something useful.

### Pair each candidate with a frozen control

For each test, clone the same starting state and hold the track, provider, model revision, seed, topic difficulty, budget and disturbance schedule fixed. Change one policy. Alternate presentation order, conceal the arm labels and use a separate evaluator. The Rules track remains a negative control.

Rotate the three individual policy tests across Free, Director and Random by day. Reserve whole topics, concepts and world seeds before training. Run evaluation from read-only snapshots, with no learning or archive promotion. Track all assigned trials. Treat failed candidate outputs as losses and flag incompatible pairs separately.

| Policy | Primary outcome | Proposed minimum effect |
| --- | --- | --- |
| Agents | Blinded episode preference for useful, coherent responses. A win scores 1, a tie 0.5 and a loss 0. | At least 55% preference with the lower bound above 50%. |
| Language | Correct meaning recovered from a delayed, unseen utterance without English hints. Missing required words count as failure. | At least 80% correct and a gain of 10 percentage points or more over control. |
| World | Fraction of fixed challenges restored within 12 turns and stable for 3. Use identical shocks and legal-action constraints. | At least 10 percentage points more recoveries than control. Zero illegal transitions. |
| Combined | Repeat the full crossing task against a frozen system. Remove one policy at a time to attribute changes. | At least 10 points more end-to-end successes. No component may breach its guardrails. |

### Control uncertainty and prevent gaming

Freeze candidate and control for the confirmation window. Require at least 42 distinct evaluation days spanning eight weeks and balanced track coverage. Average paired differences by UTC day with equal track weights. Use a seven-day moving-block bootstrap and one-sided lower bounds at 1 − 0.05/k for k predeclared primary tests. For lift metrics the bound must exceed zero.

These are minimum evidence rules. Size the experiment using pilot variability and hold if precision is inadequate. If provider drift breaks matching, start a new cohort. Report missing pairs, ties, fallback, task difficulty, operating cost and uncertainty. Never pool unmatched tracks as an improvement.

**Proposed guardrails**

Hold if topic adherence or diversity drops more than 2 percentage points, or fallback rises more than 2 points versus control. Stop on lost accepted events, duplicate rewards, evaluation leakage, privacy breaches or spending beyond approval.

## 6. Four decisions, every year

Review the preceding UTC calendar quarter on the first day of April, July, October and January. Use the same evidence format each time. The dates below cover the first year.

| Review date | Decision focus | Required evidence |
| --- | --- | --- |
| 1 Apr 2027 | Q1  /  Reliability | Verify all 56 QA records, conflict recovery, budget accounting, source attribution and actual output changes. Decide whether controlled trials may proceed. |
| 1 Jul 2027 | Q2  /  Individual policies | Review blinded agent results, delayed comprehension and world recovery. Advance only supported components into the integration experiment. |
| 1 Oct 2027 | Q3  /  Combined behaviour | Test the combined system on fresh scenarios. Compare against frozen and single-policy versions. Check drift, restarts and the effect of removing each policy. |
| 1 Jan 2028 | Q4  /  Retention and cost | Re-test skills after 30 and 90 days. Compare cost per successful episode, lexical retention and stability. Renew, reduce or retire each policy. |

### Make the decision reproducible

The reviewer records the quarter, code and archive revisions, deployed Space revision, model identifiers, controls, exclusions, exposure, confidence bounds and cost per success. Compare with the last review and flag any metric definition change. Never treat missing data as a zero.

**Promote** only with an effect at or above the practical threshold, adequate uncertainty bounds and clean guardrails. **Hold** for thin or incompatible evidence. **Revise** a candidate that misses a target with adequate data. **Roll back** a deployed component that breaks a critical invariant. Record an owner, deadline and retest for every failed gate.

**Quarterly review output**

Issue one decision for each policy and one for the joint release. Attach the top three corrective actions, a reproducible failing case and the last known good bundle. An independent review recommends changes. The founder approves production and spending.

### Evidence for the first review

- [01    Pinned Hugging Face archive   /   5838523](https://huggingface.co/datasets/kugguk/zyntalic-verse-archive/tree/583852311aefd6e02ad21d4fe1d7c32d7eb83ca8/tracks)

- [02    Daily schedule and branch controls   /   82ec84a](https://github.com/kugguk2022/zyntalic-verse-daily/blob/82ec84a7e5286fe5c6ff8320cbed81b4b2ad207c/.github/workflows/daily-verse.yml#L3-L63)

- [03    Vocabulary handling and agent rewards](https://github.com/kugguk2022/zyntalic-verse-daily/blob/82ec84a7e5286fe5c6ff8320cbed81b4b2ad207c/runner/evolution.py#L84-L156)

- [04    December 26 checkpoint incident](https://github.com/kugguk2022/zyntalic-verse-daily/actions/runs/51988925933/job/160742387735)

- [05    Browser environment and world transitions](https://github.com/kugguk2022/zyntalic-verse-daily/blob/82ec84a7e5286fe5c6ff8320cbed81b4b2ad207c/space/site/verse/verse-world.js#L70-L100)

- [06    Live Space status   /   current reading](https://kugguk-zyntalic-dual.hf.space/api/verse/status)
