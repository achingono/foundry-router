# Azure intake integration amendment

Status: **Proposed; frozen for independent review before source changes.**
Author: Sol fallback after the pinned Muse route returned HTTP 402. This amendment
refines [runtime-amendment.md](runtime-amendment.md); where they differ, this
document proposes the smaller implementation. It changes only this plan file.
The [original source clarification](scope-source-clarification.md) remains the
scope authority: remediate production 413 and select measured vertical resources.
The 1 GiB wire allowance is proposed router headroom, not an Azure maximum or a
requirement to accept arbitrary 1 GiB JSON. Experimental watchdog work is deferred.

## Inputs and architecture decision

Native x86_64 Walnut helper measurements used the pinned current image digest
`sha256:36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4`
and frozen benchmark script digest
`dd3e4a6334e554709a4fb2b7353891c3dd5d1b5fffdadf96be3c8f11f4079bc4`.
The worker had an actual 6 GiB cgroup; the capacity criterion was 70% of a target
8 GiB worker. Driver, observer and consuming mock were outside that cgroup; all
bodies were synthetic with provider egress blocked.

| Native helper case | Input wire bytes | Whole-worker peak bytes | Maximum readiness seconds |
| --- | ---: | ---: | ---: |
| 536,870,911-byte inline-image content | 715,828,046 | 2,951,958,528 | 0.118 |
| Same image, ordinary literal Unicode instructions/metadata | 715,836,326 | 5,820,612,608 | 0.141 |
| Equivalent escaped Unicode | 715,836,362 | 2,952,183,808 | 0.145 |
| 8 MiB text with late emoji | 8,388,683 | 176,484,352 | 0.040 |

All four passed readiness with zero failures and proven child/spool cleanup;
1 MiB image/literal/escaped smoke cases also passed. Image/literal/escaped figures
were inspected in the exact native receipts; text/smoke completion was reported
by the execution owner and is awaiting independent receipt reconciliation.
These receipts establish helper feasibility, not production routing, credit
admission, translated providers, mixed traffic or ACA ingress acceptance.

**Select the existing strict parser and mature serializer in a sequential child
process first.** Keep `load_bounded_json` duplicate-key, UTF-8, nonfinite,
depth and work semantics. Keep the pinned HTTPX JSON byte dialect and the existing
estimator's normalized JSON dialect. Do not introduce an AST, parser dependency,
custom JSON writer, tokenizer or media decoder in the first increment. The giant
ASCII fixture preflight is benchmark machinery, never runtime eligibility.

Literal Unicode widens the full source string and leaves approximately 192 MB
below the target 70% gate. Therefore neither a 4 GiB `RLIMIT_AS` nor the proposed
resource envelope is approved by these measurements. Calibrate address-space
and aggregate memory with the real preparation/estimation/adapter path before
enablement. `RLIMIT_AS` bounds virtual address space, not RSS. Add a small bounded
serialization/count helper only if full-path measurements demonstrate an actual
copy/normalized-estimation problem; review that concrete change separately.
Every supported required idle representation must pass; resource refusal cannot
reclassify a failed required format as overload.

## Step-by-step activities and concrete contracts

1. **Handoff and first increment.** Wait for the current Table acceptance writer
   to release source/test ownership. Recheck the available isolated runtime
   worktree at `003f6ff` and apply the released prerequisite changes deliberately.
   One writer owns the runtime change. After independent approval of this plan,
   implement the disabled ownership/preparation foundation using small fixtures;
   the remaining final giant matrix does not block this increment.
2. **Request-owned preparation.** Add `api/azure_intake.py` containing the resource
   lease, private spool lifecycle and frozen typed preparation records, plus
   `api/azure_intake_worker.py` as the child entrypoint. Keep these feature-local
   rather than introducing a general execution framework. Contracts are:
   - `AzureIntakeLease`: owns small/large admission, input/output files, one active
     child, the single outstanding I/O task and final delivery cleanup.
   - `AzureIntakePolicy`: parent-created secret-free projection of the frozen
     request settings: aliases, pool/candidate identities, provider/operation
     capabilities, deployments, pricing/media profiles and explicit byte/work
     limits. No endpoint, credential or caller-selected policy is sent to a child.
   - `PreparedAzureIntake`: canonical/requested model, operation, stream mode,
     existing `RequestEstimate`, per-candidate feature results, bounded response
     translation context, input size/digest and policy binding. Parent accepts
     only validated bounded JSON metadata, never pickle or the parsed large body.
   - `PreparedAzureAttempt`: selected backend/provider/deployment binding,
     output size/digest and an owned spool reopened from offset zero per retry.
3. **Bound allocation before bytes.** With the feature enabled, authenticated
   Responses/embeddings requests acquire at most 32 small intake leases without
   a waiting queue; health/admin/models bypass them. Atomically acquire the one
   large lease and scratch reservation before copying/writing any chunk that
   crosses 2 MiB. Retain only bounded chunks/prefix in the parent. Reserve actual
   input/output maxima together, enforce byte counts before writes, allow one
   awaited I/O submission at a time, and use exact owner-only directories/files
   (`0700`/`0600`, no symlink following). No durable prompt storage is introduced.
4. **Prepare, then reserve.** Child A strictly parses the actual input spool,
   applies the existing API validation and alias resolution, checks all configured
   candidates and computes the full existing estimate using an explicit
   request-local envelope. It exits before the parent uses its bounded metadata.
   Above the ordinary bound, unknown/invalid/ineligible models, mixed non-Azure
   pools and malformed API shapes retain size-413 precedence. Within the ordinary
   bound existing errors remain. A late non-Azure model retains its original
   absolute intake deadline and byte bound. Caller hints never select Azure policy.
5. **Reuse routing and financial boundaries.** Add an optional prepared argument
   to `select_candidate_backend`/`execute_with_single_failover`, with centralized
   prepared feature/estimate accessors. Existing dict callers stay unchanged.
   Ranking, health, exclusions, canonical Table credit, separate provider quota
   and admission tickets remain in their current boundaries. Thread the bound
   estimate through initial admission, quota tokens, retries, failover,
   `_deadline_exceeded_result`, forwarding fallback and uncertain settlement.
   Validate model/operation/candidate/policy binding before any reservation; never
   substitute a tiny fabricated body or mutate shared Settings/adapters.
6. **Prepare each selected attempt, then dispatch.** After reservation, child B
   reparses the immutable digest-bound input, applies the actual selected adapter
   and physical deployment rewrite once, and writes one bounded encoded spool.
   It has an explicit clean environment, bounded stdout metadata, no credential
   or HTTP client, absolute deadline and calibrated Linux resource limits.
   Failed preparation is `confirmed_pre_dispatch=True`: release undispatched
   credit/quota and return a terminal controlled result. Track the transition to
   possible upstream dispatch explicitly so cancellation/timeout during child or
   spool work releases unused reservations; real or ambiguous dispatch retains
   conservative liability. The current generic attempt-timeout charge fallback
   must not misclassify preparation as possible dispatch.
7. **Transport and delivery stay owned.** Extend forwarding's existing retry
   loops to accept the prepared attempt. `AllowedBackendClient` keeps configured
   URL/auth/allow-list/proxy handling and sends an async bounded spool iterator
   with exact Content-Length instead of `json=`; this avoids a second parent
   serialization/model rewrite. Same-backend retries reopen identical bytes.
   Single failover first drains the old attempt and removes its output, then
   builds the next backend's output under existing fresh attempt quota/admission
   and reservation-deadline rules. Never prebuild arbitrary backend-count outputs
   or retry/fail over after meaningful streaming output. Add an outer ASGI
   delivery owner for this lease, following the existing generated-output
   middleware pattern. It owns both streaming and JSON response sends through
   actual downstream completion, while preserving existing credit/output
   inspector finalizers and deadlines.
8. **Cleanup is a proof, not a return value.** Cancellation, disconnect, timeout
   and shutdown await outstanding file I/O, terminate/kill/wait the exact child
   and close/delete exact owned files before releasing resources once. Failed
   reaping keeps the large lane unavailable and readiness unhealthy until exit
   is proven. Track one waiter; never submit a replacement while old work lives.
   Startup orphan cleanup requires proof that no child/I/O producer owns the
   exact task directory. Never log prompts, outputs, paths, credentials or raw
   child exception content.

## Subsequent increments and sizing

Increment 1 owns only the two new intake modules, opt-in configuration validation
and their focused tests/documentation. It is unreachable from production routes
until increment 2 integrates common/openai intake, routing, credit, forwarding,
backend spool transport and actual ASGI delivery. These increments can use small
and 8 MiB consuming mocks; final giant acceptance follows the running integration.

Increment 3 passes an explicit effective request text budget through Azure
Anthropic and MAI check/build/context rechecks, including inherited
`CompatibleTextAdapter.build_messages`. Preserve OpenCode/other compatible
request defaults, Anthropic response bounds, roles/items/parts/feature gates,
MAI one-PNG price liability, metadata validation and Linux output inspection.
Native Azure Responses retains resource-level v1 routing and raw SSE; embeddings
retains its deployment-scoped versioned route and current string/string-list
surface. No new provider capability is inferred from enlarged intake.

Configuration defaults remain ordinary 2 MiB/30 seconds with the ordinary
100,000,000-byte validation ceiling. New Azure wire/time settings inherit those
values when unset. Candidates are 1 GiB input/output maxima, 120 seconds intake,
32 small/one large lease and 2,304 MiB private worker-local scratch. Use the
measured scratch mode first; validate its actual mount/cgroup/readiness
prerequisites. The child address-space ceiling is an enablement calibration gate,
not a guessed constant. Freeze one configuration snapshot per request.
Readiness checks enabled child/scratch/resource prerequisites; admin reports
effective limits and active lanes without request content or filesystem paths.
Wire excess remains existing 413; exceptional resource-envelope excess is
413 `router_request_resource_exceeded`; genuine contention is
503 `router_intake_busy`; unavailable child/storage is controlled 503.

The final candidate remains 4 CPU/8 GiB, min/max replicas 1. Measure the complete
worker including Table/telemetry/inspection and bounded small traffic before
selecting it. If it fails required idle formats, compare a concrete bounded-copy
improvement or an actually available larger profile with refreshed regional
active/idle/profile minimum prices. Do not silently lower required capacity or
assert larger Consumption sizes exist. Costs are local infrastructure estimates,
separate from authoritative bills/provider allowance. Bounded autoscaling follows
its own quota/metrics/acceptance gates; no unconditional maxReplicas 3 is selected.

## Gate checklist and review focus

- [ ] Independent reviewer approves the disabled first increment and contracts.
- [ ] First-increment tests prove strict parser/serializer parity, bounded metadata,
      lease/scratch contention, actual-byte crossing, clean child environment,
      child/resource refusal, partial writes, cancellation and confirmed exit.
- [ ] Integration tests cover aliases/model-last/mixed pools, declared/actual size,
      UTF-8/duplicates/depth/work, ordinary error/deadline compatibility, exact
      estimator parity with text/tools/media profiles, missing pricing,
      backend/config/digest mismatch and safe failure before reservation.
- [ ] Dispatch tests distinguish child/encoding failures from partial upload/read
      uncertainty, credit/quota release/charge, retry byte replay, failover rebuild,
      original deadlines, no retry after output, and actual slow/disconnected
      streaming/nonstreaming downstream delivery including MAI inspection.
- [ ] Final native full-runtime matrix in [runtime-amendment.md](runtime-amendment.md)
      passes required ordinary idle formats and mixed small traffic at whole-worker
      peak at most 70% of the selected 8 GiB candidate, readiness at most 2 seconds,
      zero readiness failures/OOM, faithful bytes/semantics/estimate and no leaks.
      Giant fixtures stay generated, mocked and outside paid provider traffic.
- [ ] Focused/full tests, at least 80% new/full runtime coverage, Ruff/format/Mypy,
      Docker/Azurite, conditional Sonar and independent deep review pass. Resolve
      Blocker/Critical/Major findings; validate links, secrets and status claims.
- [ ] Update API/configuration/security/architecture/operations/traceability with
      the actual envelope, errors, resource ownership and measured limitations.
- [ ] Production Table/one migration and exact image/config/resource/cost release
      packet pass their independent gates before authorized payload deployment.
      Preserve providers, secrets, balances/reserves and existing Table rows.
      For the bounded live no-provider probe, use a configured Azure model with
      an above-2-MiB body and invalid stream type: retain size-413 precedence,
      and verify safe preparation-stage telemetry shows full parsing while
      credit/quota reservation and dispatch counters remain unchanged. HTTP 413
      alone does not prove relaxed intake. Also check actual ingress/readiness
      and declared-over-envelope rejection without giant upload.

Review the minimal serialization decision, literal-Unicode headroom, policy and
estimate binding, pre-dispatch timeout classification, arbitrary-backend failover,
and ownership through actual I/O and ASGI delivery. Approval enables bounded
implementation progress; final resource/provider/deployment claims require their
own observed evidence.

| Role | Status |
| --- | --- |
| Plan author | Sol; proposed amendment frozen |
| Independent reviewer | Pending |
| Runtime source/test writer | Awaiting current writer release and plan approval |
| Deployment executor | Authorized completion scope; technical release gates pending |
