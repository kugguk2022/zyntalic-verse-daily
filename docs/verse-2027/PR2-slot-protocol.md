# PR 2: slot keys, spend ledger and transactional publish

Three small modules and their offline simulations. The production cron, the daily runner, the public
archive and the Space are unchanged: nothing in `runner/verse_daily.py` imports these yet.

| Module | What it guarantees |
|---|---|
| `runner/slots.py` | A slot is environment + scheduled UTC date + AM or PM, taken from the schedule that fired. A delayed AM job stays AM, a retry reuses its key, a missed window is an explicit record. |
| `runner/spend_ledger.py` | One append-only ledger per UTC day, shared by all environments. Calls are reserved under a file lock before sending: 70 generator and 6 judge attempts per model track per slot, 420 and 36 per day. Failures, retries and restarts never return allowance. Unknown outcomes stay listed. |
| `runner/publish.py` | Workers stage immutable events by content digest. One coordinator validates all four tracks against the accepted parent, then advances the pointer. A repeated commit is already complete, different content for a committed slot is quarantined, a failed quality guard holds the candidate, rollback moves the pointer with a reason. Nothing is deleted. A writer may only write into its own environment. |
| `runner/qa_offline.py` | A seeded rehearsal of the QA gate (7 days, 14 slots, 56 finalized track records) with synthetic turns and no provider calls. |

## Rules a caller must follow

- Persist the slot key from the first attempt and pass it to `slots.assign(..., assigned=key)` on every retry.
- Open the ledger for the UTC day the call is made. A slot still running after midnight spends from the new day and keeps its own 70/6 ceiling.
- Stage against the accepted head. A manifest staged on another parent is refused, even when its turn numbers fit.
- A commit whose pointer move was interrupted is repaired by retrying the same manifests (`status: recovered`).

## Acceptance suite coverage

| Contract test | Where | State |
|---|---|---|
| v1 golden replay | CI `golden-replay` (PR 1) | passing |
| Two slots, one UTC date | `test_two_slots_on_one_date_chain_and_carry_turn_counters`, slot identity tests | simulated |
| Retry after commit timeout | `test_retry_after_a_commit_timeout_finds_the_commit_already_complete` | simulated |
| Race between workers | `test_racing_workers_cannot_replace_each_other_and_the_loser_is_quarantined`, ledger concurrency tests | simulated |
| Crash after judgement | `test_crash_after_judgement_resumes_from_the_last_durable_event`, `test_unknown_outcomes_keep_their_reservation_and_are_flagged` | simulated |
| Bad or absent judge | `test_an_unscored_event_cannot_carry_a_reward` | event rule only; the runner does not emit `unscored` yet |
| Quality guard failure | `test_a_failed_quality_guard_keeps_the_candidate_and_leaves_the_pointer` | simulated with a stand-in guard; the adherence guard is not ported |
| Cost or credential block | ledger ceiling tests, `test_qa_cannot_write_into_production` | simulated; browser writes are out of scope here |
| Rollback | `test_rollback_moves_the_pointer_and_keeps_the_audit_trail`, `test_training_resumes_from_the_rolled_back_state` | pointer and audit trail only; no runner or browser replay |

"Simulated" means the protocol is exercised with synthetic events on a local folder. None of it has
run against the Hub, a provider or the real runner.

## Not in this change

- Wiring the daily runner to slots, the ledger and the store, and the second daily start.
- A Hub-backed store and ledger. The local lock becomes a conditional commit against the parent revision.
- Memory, lexicon and world versions in the commit record (they arrive with PR 3 to PR 5).
- A live QA lane. It needs its own archive, a scoped identity and an approved spend limit.

## Run it

```sh
python -m pytest -q tests/test_slot_protocol.py tests/test_qa_offline.py
python runner/qa_offline.py --store /tmp/qa-store --out /tmp/qa-report.json
```

`Actions > QA Verse rehearsal (offline) > Run workflow` does the same once this is on `main`.
