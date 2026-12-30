# Native route integration evidence

Status: **Implemented, default off; remediation verification passed; independent re-review approved.**
Production enablement remains **Planned**. The reviewed [route addendum](route-integration-addendum.md)
and [integration amendment](runtime-integration-amendment.md) govern this increment.

The isolated worktree foundation `768fce5` includes exact prerequisite cherry-picks
`6fbeb51 -> a84cb10`, `1e5af5c -> f4b1599`, and `d459474 -> dff5a31`. G2
implementation/operator files remain unchanged. This increment edits only feature-local
runtime source, tests and documentation; it authorizes no production activation/deployment.

Implemented behavior and remaining release limits are documented in
[native intake operations](../../operations/azure-intake.md). New mock transport tests use
the real parser/estimator/serializer while substituting child-process dispatch for deterministic
unit checks. They verify ordinary replay, native-only 413 precedence, estimate/input/policy
bindings, exact HTTP content length, byte-identical internal retry, quota denial, sticky upload
liability, selected-only failover, late encoding and actual ASGI send/cancellation ownership.
8 MiB ASCII and literal Unicode success use explicit fitting encoded-byte/scratch bounds;
a separate smaller Unicode encoding cap refuses before credit or dispatch.

The initial independent deep review requested changes for five Major findings: cancellation
could lose completed-response settlement facts; prefetched streams lacked cleanup ownership
before later awaits; failover could retain an earlier quota group; zero-priced dispatch timeout
could refund consumed quota; and recovery could reopen closed-runtime readiness. The review
also requested ordinary empty-body error parity. The approved remediation retains actual or
frozen financial facts through protected settlement, installs upstream cleanup ownership before
handoff, resets quota binding on every selection, separates dispatch from dollar price and
makes closing/closed admission terminal. Tests cover limited-to-unlimited,
unlimited-to-limited and shared-group failover, plus shutdown overlapping failed recovery.
Empty captured input now reaches the ordinary 400
parser path. Repeated cancellation waits for owned lease cleanup before the caller returns;
unproved delivery cleanup retains capacity until a later successful proof.

Verification against the revised frozen source:

- 4,049 full non-Docker/non-Azurite tests passed, 3 skipped, 20 deselected; coverage 90.39% (80% required).
- 127 focused intake/runtime/stream checks passed, including 27 added cancellation, quota, readiness and error-parity cases. The original 53 route/resource/deadline/provider/offload and readiness compatibility checks also passed in the initial full verification and remain in the full suite.
- Final Docker image build passed on local Linux ARM64. Its no-network Linux fixture passed with seven real distinct worker processes exiting zero: one startup self-test plus prepare/encode for 8 MiB ASCII, 8 MiB literal Unicode and 8 MiB streaming; ordinary replay required no child. All leases, credit reservations and private scratch were cleaned, including lifetime root removal. Container limits were 1 GiB/2 CPUs; this is small-fixture semantics, not full capacity acceptance.
- 18 local Azurite Table tests passed (242 deselected) against an owned loopback-only disposable container, removed after the run. An HTTP readiness response was required before starting these tests.
- Whole-tree Ruff lint, source/tests formatting, strict Mypy, diff whitespace and 160 relative links in edited docs passed.
- The broader whole-tree formatter flags unchanged, previously reviewed code blocks in `docs/plans/production-table-cutover-20261120/scan-amendment.md`; this frozen G2/operations artifact was preserved. No SonarQube scan script exists at `scripts/quality/sonarqube-scan.sh` in this worktree.

The revised source/test manifests are frozen for independent contextual re-review. Source
SHA256 `80d6d3bbc6569c304c7e796257043a9d8227b31d2ce41c2bfb8588581da2b204`;
tests SHA256 `32af080520ed731e15d8f1c4e94cfcd12f8aac8906217bc4fa4788ed322ec0a4`.
Each aggregate hashes the sorted, compact JSON mapping of relative file paths to their SHA256
hashes. These supersede the initial reviewed revision; source and tests are not edited during
re-review. The parent reports Astra approved the default-off native increment after independently
passing 120 tests and confirming all five Major findings plus empty-body parity were fixed.
This approval covers the local disabled increment; capacity and production enablement gates remain open.
The full native capacity Unicode/mixed-traffic matrix and real ACA/provider/production gates
remain required and are not inferred from these fixtures.
