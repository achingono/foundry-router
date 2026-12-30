# Two-model OpenRouter production deployment

Status: **Implemented and deployed; both non-streaming production acceptance checks passed**.
Final verification: October 13, 2026 (America/Toronto). The operator authorized production deployment and confirmed closed intake, account allocations, provider terms and monitoring ownership.

## Release and topology

Environment-specific historical details were redacted. Original operator records are retained privately.

## Credit and handoff

Environment-specific historical details were redacted. Original operator records are retained privately.

## Acceptance

| Environment/case | HTTP | Input/output tokens | Local debit USD | Settlement/cleanup |
| --- | --- | --- | --- | --- |
| Staging Luna | 200 | 12/5 | 0.0000037 | Passed |
| Staging Haiku | 200 | 17/5 | 0.0000042 | Passed |
| Production Luna | 200 | 12/5 | 0.0000037 | Passed |
| Production Haiku | 200 | 17/5 | 0.0000042 | Passed |

All four immutable ledger slots were consumed and cannot replay. Their local debit subtotal is USD 0.0000158, not a provider bill. Fresh production readback verified readiness, preservation of all six existing pools and aliases, fourteen backends, disabled streaming for both OpenRouter pools, and zero active/inflight reservations in every group. Independent review accepted staging and final production records, with no outstanding Critical or Major findings. The operator controls production intake reopening; the agent did not change external caller controls.

## Verification

The full suite passed with 2,531 tests, three skipped and nineteen deselected; runtime coverage was 90.08%. The four-slot harness passed five tests with 88.42% coverage, and 54 focused configuration/integration tests passed. Lint, formatting, type checks, Docker build and the Linux amd64 ACR build passed. The conditional Sonar script is absent. Independent reviews covered the plan, runtime changes, deployment packet, secret consistency correction, grant cleanup, staging evidence and final production acceptance.

The private deployment packet and execution records remain under `/private/tmp/production-two-release`; the bounded validation harness is included in the uncommitted changes at `scripts/quality/production_two_validation.py`.

Acceptance covers public responses and admin settlement observations. Independent provider observation, billing reconciliation, provider failover, OpenRouter streaming qualification, Table cutover and multiple-replica load remain unverified. Restarting staging with its stale OpenRouter seed would duplicate credit allocation and requires a fresh allocation review.
