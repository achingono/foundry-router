# Roster staging execution evidence

Date: 2026-10-12. Run: `staging-or-roster-2026-10-12`.
Status: **Halted on case 3 of 5 by design; no replay, no successor dispatch.**

## Deployment (pre-dispatch, verified)

Environment-specific historical details were redacted. Original operator records are retained privately.

## Results (ledger/results in stage dir, git-ignored)

| Case | Result | Debit |
|---|---|---|
| `roster-luna-nonstream` | passed, HTTP 200, policy (0.05, 5.0, override), settled, cleared | $0.0000037 |
| `roster-haiku-nonstream` | passed, HTTP 200, policy (0.05, 5.0, override), settled, cleared | $0.0000042 |
| `roster-deepseek-nonstream` | **failed**, HTTP 502 in 0.73s, `acceptance_mismatch`, dispatched | Unmeasured |
| `roster-mimo-nonstream` | not attempted (halted ledger) | — |
| `roster-spark-nonstream` | not attempted (halted ledger) | — |

The local estimated debit subtotal for the two passing cases is USD 0.0000079;
this is not a provider billing total. The failed case returns before closing
admin observation, so its persisted zero debit is an initialization default
and its debit and cleanup are unverified by the case record. The HTTP 502 and
0.73-second duration do not establish whether the cause was provider rejection,
transport, router preparation or protocol validation. Diagnosis remains open.
The halted ledger refuses resume; any rerun needs a new reviewed identity and
bounded execution amendment. No direct probes were sent; no credentials,
prompts, or outputs are recorded here.

## Completion verification follow-up

Environment-specific historical details were redacted. Original operator records are retained privately.
