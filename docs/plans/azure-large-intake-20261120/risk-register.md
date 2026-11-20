# Azure large intake risk register

| ID | Risk | Control | State |
| --- | --- | --- | --- |
| R1 | 512 MB content confused with JSON wire limit | Record raw/Base64/UTF-8 sizes; provisional 1 GiB is a measured resource envelope, never an upstream maximum | Open |
| R2 | GIL/copies block health or exceed memory | Stage-level Linux measurement, <=70% memory and <=2 second readiness; fallback needs concrete reviewed amendment | Unmeasured |
| R3 | Late model or mixed pool widens other provider limits | Acquire resource lane before buffering; strict final server eligibility and original noneligible size/deadline precedence | Requires tests |
| R4 | Cancellation releases large lane while worker/stream still owns bytes | Separate intake lease with actual worker/delivery finalization, no queue and once-only release | Requires implementation/fault tests |
| R5 | Global provider-state/output slots become large-intake bottleneck | Independent intake lane; preserve existing signed/output ownership protocols | Design requirement |
| R6 | Raised estimator scratch bound changes financial safety | Final effective bound only for eligible requests, baseline estimate parity, media bounds and fail-closed prices; no semantic token validation | Requires tests |
| R7 | Shared adapter cap is relaxed for unrelated providers or internal recheck disagrees | Provider-local per-request limit throughout check/build; no shared singleton mutation; separate Azure family cases | Requires review |
| R8 | No-provider benchmark is described as live Azure acceptance | Block provider egress, numeric-only records, distinguish capacity/mocked semantics from provider inference | Explicit limit |
| R9 | Production resource restart reloads stale balances | Deploy only after Table/one gate, preserve exact table/seed/config identity and rows; current-state checks | Sequential gate |
| R10 | Small lane/default concurrency is unsuitable for actual load | Candidate 32 intakes is measured/configured, health outside lane; overload metrics and scale gates follow | Unmeasured |

## Open decisions resolved by measurements

- Does minimal-copy full-object parsing/forwarding fit and keep readiness responsive on 4 CPU / 8 GiB? Thread scheduling is not proof.
- What validated intake timeout and effective Azure text-family limits cover ordinary supported fixtures while preserving non-Azure deadlines?
- If the full-object candidate fails, which exact bounded spool/incremental or process design meets the same idle and lifecycle gates? This plan does not approve that design in advance.

The user already authorized completing the production router and deferred the watchdog. These engineering decisions should be resolved within that scope using evidence and independent technical review; do not add a new human confirmation merely for an ordinary configuration choice.
