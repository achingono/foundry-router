# Completion recovery inputs

## Required inputs

- Current user direction (2026-11-20): read project OpenCode history, finish and deploy. This renews implementation/deployment intent; historic pauses are not a current pause. Independent technical review and credit-integrity gates still apply.
- [Project instructions](../../../AGENTS.md), [workflow](../../development/agents.md), [handoff](../table-production-autoscaling/handoff.md), [latest watchdog evidence](../table-watchdog-process-wiring-20261101/evidence.md), [G1 resume evidence](../table-production-autoscaling/g1-ready-finish-resume/evidence.md).
- Repository HEAD `d6a26d0`; dirty tracked pyproject/signing/state, untracked watchdog config/control/evidence/proxy/relay/supervisor and three tests, existing broker plan and unrelated `:`. Preserve all prior work. Coordinator is sole writer for the first increment.
- Latest matching OpenCode root session `ses_e4f706bc4ffedOtgIYdZGKVUSu`, November 6: research complete, broker host unknown, restart deferred, syntax error unresolved, no deployment. Log reader used read-only SQLite queries scoped to this project.
- Fresh ARM projection: production revision `foundry-router-production--pricing-20261029`, immutable image digest `36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4`, memory/min1/max1, 0.25 CPU/0.5GiB, public ingress unrestricted. This is resource configuration evidence, not inference acceptance.
- Repository virtualenv available. Local watchdog baseline fails collection at supervisor.py:275 because two statements lack a newline. Docker daemon reachable with tool approval. Original private G1 prepared file at the handoff path is missing; no ledger reconstruction is permitted.

## Model availability

Pinned `opencode/muse-spark-1.3` planner returned provider HTTP402 insufficient balance in session `ses_e06aa7a8effeAwHGg0FFtFXsEh`, before authoring files. User routing instructions permit a disclosed justified alternative. Sol authors this recovery increment; independent Astra review remains required. No provider retry or new billing authorization is inferred.
