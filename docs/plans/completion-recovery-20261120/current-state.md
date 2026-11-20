# Initial inspection — November 20, 2026

This is the preserved initial inspection. Later deployments and acceptance results are recorded in [current deployment progress](deployment-progress.md).

## State observed at initial inspection

| Boundary | Current observation |
| --- | --- |
| Production | `foundry-router-production--pricing-20261029`; image digest `36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4`; memory/min1/max1; 0.25CPU/0.5GiB; HTTP200/ready=true |
| Production revision inventory | `revision list --all`: one active Healthy revision/one replica; nine old revisions report zero replicas |
| Production runtime snapshot | Exact current replica: 14 model pools, four canonical credit groups, zero active reservations. One group has approximately2.7e-15 USD residual floating-point reserved value, so a strict `reserved==0` assertion is not met even with zero reservation records |
| Isolated Table app | `foundry-router-table-real-261008--0000003`; same image; Table/min1/max1/retry0; one active Healthy revision/one replica; three old revisions report zero replicas |
| Isolated ingress | Historical Allow restriction still configured; current executor public readiness GET returns403. This does not prove an all-address DENY policy. Exact replica's loopback readiness is true |
| Isolated finance | Two canonical accounts, zero active/inflight reservations, cycle start2026-11-01. Both current-cycle estimates are100 USD. They are synthetic test accounting values, not Azure balances; historical October snapshot equality must not be forced |
| Request intake | Production env has no `FOUNDRY_MAX_REQUEST_BODY_BYTES` override. Current matching source/image default remains2,097,152 bytes; large-request incident remains unresolved |
| New deployment in this task | None. No inference, ingress mutation, restart, row seeding, role assignment or cutover performed |

Data collected through the Azure Diagnostics skill's read-only script, filtered ARM queries, public readiness GETs, and the existing compressed `local_snapshot` program using `AllRevisionsAzure` with its required bounded-call context. Credentials stay inside the replica; local private snapshots contain redacted configuration, hashes and accounting only. Replica-list counters are reported as observations, not proof that Azure can never have a transitional worker.

## OpenCode history

Local database: `~/.local/share/opencode/opencode.db`. Matching project ID `e695e5b6405b57bef5b9999b3e6c63fd99fa58f4`. The November history is in `session_v2`/`session_message`; the legacy `session`/`message`/`part` tables end earlier and are not the complete current history. The original scout rechecked the exact November 6 ID in `session_v2` after a later verifier mistakenly inferred absence from the legacy table. The newer November 20 entry `ses_e06aa7a8effeAwHGg0FFtFXsEh` is this task's already-recorded Muse planning attempt, not an independent subsequent completion.

- Latest matching root before this task: **Project state and next steps**, `ses_e4f706bc4ffedOtgIYdZGKVUSu`, November6. It ended with generic Linux broker research reviewed, no target host chosen, restart deferred, source syntax error unresolved, and no Azure changes.
- November1 session `ses_e6939574dffeLc6xthMnEo6EDl` requested completion of the partial watchdog and everything needed for production.
- Independent Astra review `ses_e4f56ba15ffeKkzHDYgoEPC34s` identified process/identity/permission and restart-initiation timing issues. The eventual approval covered read-only feasibility research, not implementation or deployment.
- Current user instruction renews finishing/deployment intent. The historical pause does not require repeated routine authorization, but unresolved technical gates still apply.

The scout queried session metadata and relevant messages read-only; no arbitrary history import or memory update occurred.

## Remaining outcomes

1. Establish a reviewed, executable current-state Table acceptance method and complete inference/settlement/restart evidence. The historical temporary preparation/ledger directories are missing; never reconstruct or replay them from prose.
2. Migrate production memory to Table with one replica, preserving all four canonical estimated accounts and provider configuration, after draining/stopping memory writers.
3. Implement measured, bounded large-request intake appropriate for upstream Azure payloads. Do not equate512MB image/prompt content with a512MB JSON wire cap.
4. Validate and enable bounded scaling only after distributed-state and aggregation gates.
5. Restore intended isolated ingress/scaling and record actual cleanup.

The separate experimental watchdog remains unfinished: host contract, independent process/identity isolation, restart timing, privilege/network evidence, complete wiring, coverage and Azure validation are open. A trusted permanently fenced maintenance procedure could yield narrower Table evidence but is not equivalent to that adversarial watchdog design. Any replacement needs explicit scope treatment and independent exact-plan review.
