# Translated intake review remediation evidence

Status: **Implemented, default off; verification passed; independent re-review approved.**
The approved [addendum](translated-integration-addendum.md) and
[plan review](translated-integration-review.md) continue to govern this increment.

The parent reports independent review of the [initial frozen revision](translated-integration-evidence.md)
passed 158 tests and requested changes for two Major findings: complete 5xx replies lost billable
upload liability, and context-close failures retried a completed response while overwriting its
unproved cleanup owner. No activation or deployment approval was granted.

Remediation retains a frozen estimate for every ambiguous 5xx upload across internal retry and
backend failover. Actual Anthropic usage and the MAI image ceiling remain owned through all
subsequent awaits. Upstream closure has its own terminal failure path, with redacted diagnostics
and one exact close task. Timed-out joins preserve the producer task, callback, scratch and
capacity; only proved stream and context closure permits release. A close failure triggers no
new upload. Caller cancellation is preserved even if cleanup reports a simultaneous timeout.

The native reviewed commit `47f7e59`, initial increment 3 manifests/patch and frozen G2/operator
files remain preserved. Changes are feature-local forwarding, regressions and documentation.
No main checkout, watchdog, push, live provider request, cloud resource or deployment was changed.

Verification against the remediated freeze:

- 184 focused prepared runtime/stream checks passed, including 19 new review regressions: Anthropic/MAI 5xx-to-success and four-upload exhaustion, success/400/500 context-close transport errors/timeouts, repeated unproved close attempts, one exact delayed producer task and repeated caller cancellation.
- 4,106 full non-Docker/non-Azurite tests passed, 3 skipped and 20 deselected; coverage 90.48% (80% required).
- Whole-tree Ruff lint, source/test formatting, strict Mypy and diff whitespace passed. Relative links in edited documentation passed. The Sonar scan script remains absent and frozen G2/operator artifacts are preserved.
- Final Docker build and the no-network Linux fixture passed with seven native plus ten translated workers exiting zero, actual MAI PNG inspection, exact output bytes and complete lease/credit/private-root cleanup. This 1-GiB/2-CPU fixture establishes behavior, not native capacity.
- 18 owned local Azurite Table tests passed; the disposable loopback-only container was removed afterward.

Frozen source SHA256 `cef9bb4246a92203a87ff5a6437f52f07765fffe84f47b8c0f7b2102ef20b931`;
tests SHA256 `6bda9eb4002548a60c26f4cf4ef7b7b855ed423b4e8e502fa9797aec80f4fb36`.
Aggregates hash the sorted compact JSON relative-path/file-hash map. Only forwarding and the
translated regression file changed from the initial source/test freeze. The new manifest and
patch are separate; the initial native and translated snapshots remain preserved. Source/tests
identify the independently approved revision. The parent reports Astra re-review approved the
default-off translated increment, confirmed both Major findings resolved and independently
passed 177 tests. This approves the local disabled increment; capacity and activation gates remain open.

Full Unicode/mixed-traffic runtime capacity, ACA above-old-limit no-provider acceptance, resource/cost/provider acceptance and exact
deployment approval remain separate gates; local fixtures establish behavior only.
