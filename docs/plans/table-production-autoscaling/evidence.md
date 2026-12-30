# Table production and autoscaling Evidence

## Status: Partially implemented (current-release Table test rollout); production migration Planned

Plan authored 2026-10-30. No implementation, Azure calls, deployment, paid dispatch, restart, benchmark or verification suite was run by this planner. All execution/approval gates in [exit criteria](exit-criteria.md) remain open.

## Evidence Log

Environment-specific financial details were redacted; original records remain in ignored operator-local files.

## Coordinator preflight, 2026-10-30

- Fresh `.venv/bin/python -m pytest --cov=src/foundry_router --cov-report=term-missing`: **2,887 passed, 21 skipped, 90.46% runtime coverage**, 57.97 seconds. Full output retained privately as `table-production-baseline-pytest.log`. This is baseline verification, not candidate or Azure acceptance.
- Ruff check: all checks passed. Ruff format check: 1,064 files already formatted. Mypy: no issues in 76 source files. Sonar script absent (N/A).
- All 78 runtime/dependency/build files in the deployed pricing release's source manifest still match their SHA-256 pins; no runtime rebuild is required solely for isolated Table validation.
- Live read-only discovery found the existing isolated Table real-inference app and hardened shared storage with its historical credit/health tables. Readiness returned HTTP200 with `ready=true` and `state_store_reachable=true`. No paid calls or rows were changed.
- Production remains the immutable pricing release, memory, one replica, 0.25 CPU/0.5 GiB. Its identity has registry/vault access but no Table data grants. Production environment has only the Consumption workload profile.
- [Independent phased plan review](plan-review.md) approves Phase0 and conditionally approves Phase1; exact packet must close isolated old/new writer overlap. Later payload/scale decisions do not block safe Table/one migration.
- Sole developer owns only the new isolated acceptance harness/tests and Phase1 packet. Coordinator owns this evidence file. Existing user changes and historical consumed ledgers are preserved.
- Exact deployed Linux/amd64 image pulled by immutable digest. With networking disabled, runtime imports for main, Table credit/health, quota, Azure SDK and aiohttp passed. Direct comparison of all **76 runtime Python file hashes inside the image** against the working tree found zero mismatches.
- Dedicated temporary Azurite Table service: **15 integration tests passed** in 1.52 seconds. The task-owned emulator was then stopped; unrelated containers were not touched.
- Read-only resolved isolated backend configuration uses one dedicated Foundry resource absent from production's configured host set. G1's fresh approved budget is separate from production's four canonical account allocations; exact packet must bind that disjointness before dispatch. Existing synthetic test balances are not provider wallet balances.
- Azure payload research independently reviewed and corrected: no unresolved Critical/Major. [Research](azure-payload-research.md) and [review](azure-payload-research-review.md) are committed as `6b8d5c2`; research approval is not implementation or deployment approval.

## Isolated execution and recovery gate

Environment-specific financial details were redacted; original records remain in ignored operator-local files.

## Recovery execution and validated API continuation

- The separate recovery runner was independently verified (**36 focused tests, 98% coverage; 3,018 full tests, 21 skipped, 90.46% runtime coverage**) and [exactly approved](g1-fence-recovery/exact-packet-review.md). It was committed as `199bf75` and invoked once.
- Recovery performed the approved controlled cold warming, verified the original financial state, fenced and drained the old worker, deactivated it, and recorded **zero old workers/active revisions**. It then stopped on the template PATCH. No inference slot was consumed; original and recovery records remain intact.
- Read-only Azure Activity Log inspection identified **HTTP400** validation failure: `Unknown properties cooldownPeriod, pollingInterval in ContainerAppScale are not supported`. The submitted PATCH used `2024-03-01`. Current app metadata retained the old template/image, deny-all ingress and no active old workers. This is a rejected API schema request, not inference or settlement failure.
- Provider discovery lists `2025-01-01` as supported. A full-resource ARM validation using that API and the unchanged proposed image/retry/minimum template **Succeeded** (private template SHA-256 `ffc9c3e051b9b0c8fe407773899c06ad3d3fdd719defa2d7f1c8f09a7c58948a`). Finite read-only what-if **Succeeded**: exactly one Container App `Modify`, all other listed resources `Ignore`. Validation/what-if performed no deployment.
- [New API continuation plan](g1-api-continuation/activities.md) and [independent plan review](g1-api-continuation/plan-review.md) approve implementation only: one new versioned promotion action from the verified stopped-writer state, then the original four unstarted slots and restart check. No old apply/recovery replay, new allocation, refund, old writer reactivation or production mutation is authorized by these planning artifacts.
- Unfinished production source/test/packet drafts were paused and moved byte-for-byte to approved private storage; all three hashes still match their author's handoff. This preserves that work while allowing isolated continuation verification. Existing user work is untouched.

## Current-release Table test rollout and ready-only acceptance gate

- The API continuation capsule was verified (**68 focused tests, 99.64% coverage; 3,086 full tests, 21 skipped, 90.46% runtime coverage**) and exactly approved against the complete revision inventory. Its inactive-revision enumeration fix was committed as `daab4b3`; one approved apply was invoked.
- **API2025 promotion succeeded:** the isolated app now uses the exact current production digest at Table/min1/max1. The capsule stopped during activation because its strict worker check observed the **new candidate** temporarily inactive with a worker. It did not reach a paid slot. This failure is retained, not reclassified as completed acceptance.
- Subsequent read-only settled-state inspection proved **one active revision, one ready current worker, four total revisions, zero old-image workers, retry0, live HTTP403**, and both current canonical account maps exactly matching the bound pre-promotion drained state. Current debit/recovery fields are present. The ready-evidence capture SHA-256 is `aa820b62968cc4c44ba8c28589e697c4cd7320faecf882de9aba0ade435e5fbc`. No inference slot has started.
- The [ready-only finish plan](g1-ready-finish/activities.md) and [independent review](g1-ready-finish/plan-review.md) authorize implementation only. It contains **no deployment replay**: validate the settled current image, advance the original four unstarted slots, then prove restart persistence. Exact executable approval remains mandatory.
- Read-only production storage preflight confirmed shared-key access disabled, HTTPS-only and TLS1.2. The operator's scoped management permissions include Table-resource creation and role-assignment write; no production table or grant was created by that check.
- Production remains unchanged, memory/one. Real current-release inference and the post-inference restart gate remain open; the observed test-image rollout/readiness does not close them.

## Execution evidence to append later

Record each phase separately with actual UTC dates, current source/image/helper hashes, reviewed packet verdict, exact redacted scope, private artifact hashes, attempt count/reserved/known/uncertain estimates, configuration/ingress preservation and real versus synthetic coverage. Keep IDs, secret values, prompts, images and model outputs out of committed evidence. A missing/failed transport/result is an open gate. Close production restoration and observed worker transitions explicitly; never relabel planned actions as deployed.
