# Independent MAI remediation implementation review

Historical review: pending execution statements below describe the state at review. The scoped rollout subsequently passed; see [final production evidence](production-evidence.md).

**Verdict: Approved for the scoped remediation implementation.** No Critical or Major findings. Exact replacement handoff remains separately gated.

Reviewer: independent `credit_plan_review` / `gpt-6-astra`; authored neither remediation plan nor implementation. Applied the contextual deep-review prompt to the actual adapter, inspector, worker, lease, MAI intake and tests/docs changes against [approved amendment](remediation-plan-review.md). No source edits or live provider calls performed.

## Contextual conclusions

MAI envelope metadata is ignored only within the already bounded JSON transport; exact one-image item shape, canonical base64, byte cap and digest checks remain. Unverified provider usage is not projected or used to zero the fixed local debit.

The new inspector keyword defaults to false and requires an exact boolean. In enabled mode the existing CRC/container traversal permits one nonempty caBX up to 65,536 bytes only after valid IHDR and before any IDAT bytes. All prior raster, decompression, file-size and chunk-count limits remain. Original bytes are never normalized or stripped, preserving the complete-file digest. Opaque provenance is neither parsed nor authenticated.

The lease validates the server-owned flag before acquiring capacity, then supplies the one recognized worker argument. Unknown or duplicated arguments are rejected by the worker. Existing subprocess isolation, resource limits, bounded stdout and request-owned cleanup remain intact. MAI alone requests the enabled profile; default Google callers and startup gates remain unchanged. No public request/environment switch can select it.

Fixed image accounting, cancellation/lease ownership and no-replay policy remain as previously reviewed. The source amendment does not modify text protocols, pricing, allowances or Table schema.

## Verification and suggestion

Environment-specific financial details were redacted. Original operator records are retained privately.

## Final independent gate review

Reviewed [remediation verification](remediation-verification.md): full 2,867 passed / 3 skipped / 19 deselected, 90.41% coverage; final focused/static checks passed. Final `foundry-router:mai-compat` image health and readiness were HTTP200, all checks true. Independent verifier ran Linux x86_64 worker probes proving complete-byte/digest preservation with the MAI profile, default-profile caBX rejection and unknown-flag exit2; Docker used architecture translation on the ARM64 host. Temporary container cleanup completed. Relative links and whitespace/credential scans passed. The stale plan checklist identified by verifier has been updated to distinguish completed local gates from pending replacement handoff/live acceptance.

No unresolved Critical or Major findings or local implementation gates remain. This approval does not itself approve the exact replacement driver, liability handoff, live image acceptance or public ingress restoration.
