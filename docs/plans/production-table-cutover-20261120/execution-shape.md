# Production cutover execution shape

This is the concrete operator sequence for the [approved activities](activities.md), pending final helper/code and exact execution packet review. It introduces no new runtime feature or recovery framework. Production remains available while all fixed helpers, command generation and verification are finished. No fence is applied merely to develop or debug a runner.

Completed prerequisites have immutable private receipts: G1 retirement/reconciliation, two dedicated tables and exact scoped grants, whole-table emptiness via the runtime identity, and two unused model/price secret versions with verified content. Their identifiers/hashes are in [evidence](evidence.md). The prepared original configuration has22backends,14pools,twoaliases and fourcanonicalaccounts. All are preserved; the test configuration temporarily adds two pools and copied prices. Original retries are2; temporary retries are0.

## Frozen scope before public fencing

Environment-specific operational details were redacted; original records remain in ignored operator-local files.

## Fence, quiescence and conservative seed

1. Raw2025-01-01 ingress-only PATCH sets the exact reviewed all-address DENY. Preserve the rest of ingress/config/template/identity. Corroborate fresh public readiness403, same-instance loopback readiness and sole unchanged memory generation. No public Allow is introduced.
2. Wait at least300seconds from the confirmed fence, conservatively covering the current30second intake bound, three60second pre-output/HTTP attempts, two30second retry delays and30seconds margin. This elapsed bound is not proof that arbitrary ongoing streams have ended. Require zero active reservations and residual inflight<=1e-12, plus unchanged canonical finances, policies, cycles, environment and request counters across a subsequent100second same-process quiet interval. Any ongoing/unexplained activity prevents progress. Existing stream completion and writer absence remain required; no financial state is discarded by a timeout.
3. Calculate exactly four seeds using the reviewed `canonical_seeds`/`seed_json`: Decimal floor6 of remaining minus nonnegative bounded residue; each is finite/nonnegative and at most allowance. Preserve old debit/recovery counters as history, not new Table totals. Bind the observed cycle/reset window beyond the execution deadline plus existing margin. Independently check arithmetic.
4. Create the one uniquely named seed secret version from those exact bytes, with a create-only marker, returned version and read-back value-hash verification. No account value is logged. Recheck same-process canonical finances/policies/counters after this preparation and immediately before memory stop. Drift invalidates the proposal; do not reuse stale seeds.

## Stop old writers and initialize Table once

5. Create the reviewed initialization body by adding exactly three version-pinned secret definitions to the original reference-only set: seed and the already verified unused model/price versions, using the original runtime identity spelling. Call the existing pure `initialization_template` with those verified references. Only its nine allowed environment entries change; resources, command, aliases, provider credentials, original definitions and max1 remain. Omit revisionSuffix. Add the three secret definitions and new template in the same raw PATCH after absence, avoiding an intermediate active memory configuration change. For server readback, secret-definition order is nonsemantic: compare unique names and every exact definition field; no extra/missing/inline definition is allowed. Other fields retain the existing strict comparisons.
6. Consume and deactivate the exact current memory revision once. Enumerate all revisions, including inactive/draining replicas, until every memory worker is absent. A status string alone is insufficient. Do not issue Table initialization while any old worker exists.
7. Consume and issue the exact raw initialization PATCH once. Observe one healthy Table/max1 worker and no old workers. Verify loaded environment/configuration hashes, all four group policies/cycles, exact conservative seed values, zero reservation/inflight and zero new debit/recovery counters with `verify_initialized`. Existing rows are authoritative thereafter. Never delete/reseed rows, switch tables or reactivate old memory.

## Test, restore configuration, prove persistence and reopen

Environment-specific operational details were redacted; original records remain in ignored operator-local files.
