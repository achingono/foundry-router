# Translated Azure intake evidence

Status: **Initial frozen revision; verification passed; independent review requested changes.**
The two Major findings and revised verification are recorded in
[remediation evidence](translated-integration-remediation-evidence.md).
The approved [addendum](translated-integration-addendum.md) and
[independent plan review](translated-integration-review.md) govern this increment.

The independently approved native increment is committed locally as `47f7e59`. The prior
native source/test manifests remain preserved. This increment imports only the two approved
translated plan files from `e327ed5`; unrelated production operator files and frozen G2 helpers
remain untouched. No push, provider call, cloud change or production activation occurred.

Implemented: fresh immutable Anthropic/MAI request-budget adapters; matching Child A validation
and Child B rebuilds; all-candidate Azure eligibility with existing feature results; shared typed
metadata and response policy bound to input/policy/model/operation and selected backend/provider;
bounded translated response reads; Anthropic output/usage/refusal behavior; actual isolated MAI
PNG inspection and generated-output ASGI ownership; image fallback liability and per-upload
uncertainty/quota settlement. Complete child control/reply limit is 128 KiB, with the existing
32 KiB policy and 64 KiB compact UTF-8 response-context ceilings.

Verification against the frozen source:

- 4,087 full non-Docker/non-Azurite tests passed, 3 skipped and 20 deselected; 90.45% coverage (80% required).
- 165 focused prepared intake/runtime/stream tests passed, including 38 translated cases covering above-2-MiB ASCII/multibyte requests, model-last aliases, exact selected deployment bytes, immutable/small adapter budgets and inherited rechecks, Unicode metadata extremes through full envelopes, provider/input/policy/context tampering, unsupported features, Anthropic refusal/usage/errors, MAI inspected output/missing usage/invalid PNG liability, uncertain retry/failover and cancellation ownership.
- Whole-tree Ruff lint, source/test formatting, strict Mypy and diff whitespace passed. Edited-document relative links were validated. No `scripts/quality/sonarqube-scan.sh` exists in this worktree; the previously noted frozen G2 formatter artifact remains preserved.
- Final Docker build passed on Linux ARM64. The no-network, read-only Linux fixture passed with seven native and ten translated Azure workers exiting zero, real 8-MiB ASCII/literal-Unicode preparation for both translated providers, actual isolated MAI PNG inspection, exact output byte preservation, no inherited synthetic secret and cleanup of every private lifetime root/lease/credit reservation. The 1-GiB/2-CPU container is a semantics fixture, not capacity acceptance.
- 18 Azurite Table integration tests passed against an owned loopback-only disposable container, removed afterward.

Frozen source SHA256 `afabe7c2e49183043362243803fc2e7b7cd4021368f364c37c0255ec96bedcf2`;
tests SHA256 `676f666cb93a6d04e62043a2143d8fcc29fd67318af8b172e39469fe38d9c6f5`.
Aggregates hash the sorted compact JSON mapping of relative paths to file SHA256 values.
These source/tests identify the initial review snapshot; the authorized remediation has a
separate frozen manifest. The native reviewed source/test files
were verified byte-for-byte against commit `47f7e59`; previous manifests remain preserved.

Native/full Unicode representation and mixed-traffic runtime capacity, real ACA above-old-limit no-provider
acceptance, resource/cost selection, provider acceptance and exact deployment approval remain
separate gates. Small mock/no-network Linux checks establish semantics only.
