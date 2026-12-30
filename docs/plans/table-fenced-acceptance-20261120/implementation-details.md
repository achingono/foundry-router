# Trusted Table maintenance capsule: implementation plan

**Status: Concrete proposal for independent pre-implementation review.** The [scope decision](scope-decision.md) records the user's selection: finish the production router and defer the experimental watchdog. This file supersedes the proposal's unresolved scope question; it does not approve code or live execution. The operator is trusted and authorized for ARM/exec; hostile-operator, hostile-co-tenant, protected WORM and unprivileged-gateway guarantees remain deferred.

## Owning files and reuse

Environment-specific operational details were redacted; original records remain in ignored operator-local files.

## Packet and durable stage state

Environment-specific operational details were redacted; original records remain in ignored operator-local files.

## Stage interface (coordinator invokes sequentially)

Environment-specific operational details were redacted; original records remain in ignored operator-local files.

## Fixed remote program and evidence channel

Invoke one reviewed compressed `python -c` program through `az containerapp exec` with exact revision, replica and container. Its command contains only fixed code and public run/slot nonce, mode, model/stream flag and expiry; no credential or dynamic shell expression. Bound compressed command bytes (8KiB); reject rather than silently split or change code. The program checks packet expiry, installs a45second `SIGALRM` handler that uses `os._exit(124)`, and records its own PID, `/proc/self/stat` start ticks, boot ID and bound nonce before any HTTP action. Parse stat after the closing `)` so process-name spaces do not shift the start field. In calibration also report current UTC for a coordinator bracketing check; trusted clock/host behavior is explicit and no universal suspension termination guarantee is claimed.

Emit newline-delimited, uniquely prefixed JSON records: `START` identity; `READY` calibration status; `HTTP` status; `TERMINAL` numeric usage; `DONE` clean EOF/completion; or a fixed redacted error code. Every record includes exact run/slot nonce; accept only expected phase order, unique records and bounded schemas. The local PTY collector persists the whitelisted records immediately with exclusive/fsynced files; it does not persist raw CLI console, headers, keys, prompt, response text or arbitrary exception strings. Cap collector bytes4MiB, individual record64KiB and total local exec wait60seconds; terminate/reap only the owned local CLI process group on timeout. **That is not remote-child termination evidence.**

The remote program spawns no descendants and creates no listener or credential file. It reads app client/admin keys from environment only into memory. Calibration performs unauthenticated loopback `/health/ready` and validates HTTP200/ready=true. A paid mode makes exactly one POST to `http://127.0.0.1:8000/openai/v1/responses`, using the fixed case body and app client credential. Use `httpx` with `trust_env=False`, redirects disabled, transport retries0, bounded connect/read/write/pool timeouts and an overall asynchronous40second deadline inside the45second signal bound. It never calls provider endpoints directly.

Require HTTP200; cap total response bytes4MiB and each SSE frame64KiB; handle CRLF and frame delimiters across chunks. Reject malformed/nonobject events, error/response.failed/response.incomplete, duplicate completion, invalid usage, over-bound usage, an unfinished trailing SSE frame or absent terminal event. Nonstream requires a completed JSON response. Stream records numeric terminal usage as soon as response.completed arrives, then requires clean HTTP iterator EOF and client context closure before emitting DONE. `[DONE]` alone is not completion; terminal receipt without DONE is uncertain. Extract only validated input/output/total/cached numeric fields using `h.response_usage` semantics; compute the debit with the existing configured-price estimator including cached-input price. No response text is persisted. Any HTTP/protocol/deadline error ends this case and all subsequent operations, retaining full reserved liability.

## Independent application and test-child observations

Environment-specific operational details were redacted; original records remain in ignored operator-local files.

## DENY evidence for this trusted maintenance scope

Fresh platform discovery may expose only AllMetrics for the app; inspect environment diagnostic categories/settings before choosing the exact packet's evidence level. If calibrated queryable ACA HTTP logs are configured, correlate each public probe through its observed platform request/trace identifier and require the calibrated policy-denial record with zero upstream attempts. Preserve only redacted correlation/diagnostic hashes; do not guess `ResponseCodeDetails` or fabricate a category/field/request identifier. Existing HTTP diagnostics add stronger attribution but are not invented when unavailable.

**Proposed equivalent maintenance gate when HTTP logs are unavailable:** bind and reread the exact raw ARM ingress projection showing `0.0.0.0/0` DENY and no Allow; discover the app FQDN from ARM, use normal TLS hostname/certificate validation, send a fresh no-auth public `/health/ready` GET and observe403 before/after the fixed same-replica unauthenticated loopback readiness200/ready=true; repeat the ARM projection and require unchanged sole instance/image/configuration and no unexpected activity. The verified current health handler returns200 or503, not403. A network/TLS error, timeout, gateway error, stale403 or mismatched instance fails this gate. Repeat before restart and after the verified replacement. This corroborates the static control-plane policy and two endpoint paths; it does **not** claim calibrated ACA-native attribution, shared-environment isolation or a universal forwarding barrier. Independent review must explicitly accept this narrower gate for the user-selected trusted core scope, superseding the deferred watchdog's stronger attribution prerequisite. If configured logs exist but contradict the policy, stop; do not downgrade evidence to hide a failure.

## Meaningful verification and review

Test durable consume-before-exec order, duplicate/old-slot refusal, failed fsync/no dispatch, nonce/schema/order errors, lost START and terminal-without-EOF, cross-chunk SSE/malformed/duplicate completion/usage limits, cached-price debit, live versus exited/reused-PID probes, namespace/identity change, local CLI timeout without presumed remote kill, drift/extra counters, stale/contradictory DENY observations, retry0/single-candidate enforcement, one-shot restart/PATCH uncertainty and allowed raw-template diffs. Verify the remote alarm/calibration/no-descendants behavior in disposable local Linux Docker tests; absence or a failed gate stays explicit. Newly implemented module coverage>=80%; focused/full `.venv` tests, Ruff/format, Mypy with operator path, applicable Docker/Azurite, conditional Sonar and independent contextual deep review follow project workflow. The deferred watchdog's existing coverage/host gaps are not this capsule's release claim.

After implementation review, the coordinator refreshes prepare, obtains the independent exact packet verdict and invokes stages sequentially. This plan author performs no code edit, test, Azure call, allocation, inference, restart or deployment.
