# Gemini streaming Evidence

Status: Planned. No diagnostic dispatched; no code changed; no production mutation in this plan.

## Evidence Log

| Item | Reference | Notes |
|---|---|---|
| ca6 seven-case staging record | `docs/plans/opencode-zen-five-models/evidence.md:53` | Flash/Argon/Sonnet nonstream + Grok/Muse nonstream/stream passed; Gemini streaming disabled by policy; writer stopped |
| Vertex-time stream failure | `docs/plans/opencode-zen-five-models/evidence.md:41` | Flash nonstream passed; next stream 502 before output, full conservative reservation settled/cleared |
| Streaming decoder | `src/foundry_router/api/adapters/google_native.py:690-748` | Shared `_validate_envelope`, strict usage, single-candidate, clean-finish rules |
| Focused unit checks (this session) | 124 passed (`test_opencode_google`, `test_google_model_status`, `test_opencode_anthropic`) | No live inference; full suite/image/review still pending |
| Production status | **Planned**, blocked streaming-first | Operator drain/snapshot in progress; no barrier/promotion by this plan |

## Plan revision after independent review

The [independent review](independent-plan-review.md) recorded three Major findings and withheld approval. The plan now requires both exact Gemini streaming cases in nine-case staging and nine-case production; explicitly permits the new recognized harness identity and streaming-policy packets; and places offline diagnostic tests plus independent code/funding/artifact review before any dispatch. Complete historical bindings, permanent diagnostic debit and post-diagnostic seed arithmetic are specified in [activities](activities.md).

These are planned controls, not execution evidence. The prior eight-case proposal is superseded. Original review findings are preserved. The [independent re-review](plan-rereview.md) approves local implementation and resolves all three original Majors; paid execution remains gated. It identified a concrete aggregate-budget shortfall requiring a separately authorized allocation amendment before diagnostic dispatch. The [allocation amendment](allocation-amendment.md) authorizes fresh R=0.104 (D=0.004, S=0.10) with production unchanged and is independently [approved](allocation-review.md); the harness seed is implemented (`STREAMING_RUN` at 0.10) with a new both-streams regression test. Full repository suite 2719 passed / 3 skipped / 19 deselected, Ruff lint/format and strict mypy (73 files) pass; contextual deep review of the harness change is clear with two non-blocking suggestions (one folded into the test). No diagnostic implementation, paid execution or production deployment is established by this documentation update. The 124-test result above is historical evidence from the earlier session, not a rerun for this revision.

## Offline streaming diagnostic implementation and live dispatch

`scripts/quality/opencode_gemini_stream_diagnostic.py` implements fixed identity `opencode-gemini-flash-stream-diagnostic-v1` under the pre-dispatch contract: exclusive create-only consumption with fsync before egress, single POST with no retries/redirects and identity encoding, 120 s deadline, 256 KiB aggregate bound, pinned native body via the production adapter path, and the real production decoder driven event-by-event with exact original delimiters. Export is limited to allowlisted structure, bounded numeric usage and fixed reason enums. 45 tests at 100% statement coverage; Ruff lint/format clean; contextual deep review and delta re-review clear with all reason strings verified against real raise sites.

## Diagnostic outcome (cause established)

Prior packet-review history is preserved in [diagnostic packet review](diagnostic-packet-review.md) and [re-review](diagnostic-packet-rereview.md): five Majors remediated, pins independently matched, one fail-closed transcription typo corrected in the final [packet](diagnostic-packet.md).

Live dispatch `opencode-gemini-flash-stream-diagnostic-v1` completed with HTTP 200 and a single POST. The first SSE chunk (210 bytes) carried a valid envelope and text content parts but an **empty `usageMetadata: {}`** with zero token dimensions. Production `_handle_provider_event` runs strict usage validation per chunk, which raises `Invalid native usage dimensions` for present-but-dimensionless usage, so the request failed 502 before any public output with zero translated events and the full conservative debit settling — exactly the Vertex-time symptom. Nonstream responses carry populated usage, so nonstream passes. envelopes, candidate/content shapes and finish handling were not the cause; no unknown fields were present. The consumed identity records the irrevocable 0.004 debit (funds 0.104 → 0.10); staging seed S=0.10 holds. The funds-holder was stopped after capture; no staging writers remain running. Redacted result is durably stored; no prompts, outputs, credentials or container IDs were exported. Correction design (streaming-path only) is now unblocked; staging and production remain gated.

## Correction implemented (streaming handler only, offline verified)

`GoogleNativeStreamDecoder._handle_provider_event` now defers strict dimension checks when `usageMetadata` is present as an empty dict (early chunks with content but no dimensions yet); dimensions are enforced once present, accumulated across chunks, and streams that never report usage settle through the existing conservative path. `native_usage` itself and the nonstream strict path are unchanged; absent-usage behavior, malformed/partial rejection with `usage_invalid` poisoning, cumulative-decrease detection, envelope/unknown-field/finish rules and no-retry-after-output semantics are all preserved. Five regression tests added (empty-then-accumulate, partial/malformed/decrease rejection with poisoning pins, usage-less completion). Focused suites pass with Ruff/strict-mypy clean; independent contextual deep review is clear with no Blocker/Critical/Major (one non-blocking suggestion, folded in). Full-suite re-verification: 2769 passed, 3 skipped, 19 deselected.

## Candidate image (built from working tree)

Build ca7 succeeded after 57 s: `foundry-router:zen-five-20261014-1`, Linux/amd64, digest `sha256:b4b84283527eb19f86b19d53458621a0da9d653b64b36d74841efe580b423bbc` (record: `acr-streaming-result.json` in the release work area). It was built from this working tree and therefore includes all uncommitted working-tree content: the five-model runtime (opencode_google/opencode_anthropic providers, native metadata handling), the streaming usage-deferral correction, the new eighteen-slot harness identity, and the offline diagnostic scripts/tests. No live inference or production mutation is involved in the build itself. The staging packet bound this digest before live staging.

## Subset staging outcome (5/5 passed, production-gated)

Subset identity `opencode-zen-five-subset-20261014` staging completed 5/5 on ca7 with exact debits and zero residual reservations: Flash nonstream (7in/76out, 0.0005805), Flash stream (7in/72out, 0.0005505), Argon nonstream (38in/5out, 0.000252), Argon stream (38in/5out, 0.000252), Sonnet nonstream (18in/4out, 0.000112). Ledger canonical fingerprint `7aece566…` binds manifest `148ae26b…` (recomputed exact); spent 0.001747, writer stopped with 0.088253 remaining and zero reservations. Staging packet canonical fingerprint `18df856d…`; mirror-measured production fingerprint `c12d9288…` recorded in `mirror-fingerprint.txt` (superseded for production binding by the live-measured `4dd3f58f…`; see next section). Six production vault secrets created 23:30:05–09 UTC.

Release bundle with full recomputable artifacts (no secrets): [release-subset/](release-subset/) — full manifest, ledger, identity, staging packet, mirror fingerprint, both admin projections, vault metadata (names/versions/timestamps), and a tree-state pin (status + diff hashes) binding the uncommitted tree ca7 was built from. The subset writer was briefly restarted only to capture its admin projection (fingerprint re-verified exact, no inference, no spend); memory reset returned its display to the 0.09 seed, so the authoritative spent/remaining record remains the ledger plus the pre-restart final read — the writer is retired and must not be reused.

## Production acceptance (5/5 passed, ingress restored)

Environment-specific historical details were redacted. Original operator records are retained privately.

## Full-run outcome (halted at Grok, 5/9 passed; superseded by subset)

Live nine-case staging on ca7 halted at `staging-3-nonstream` (Grok) per protocol; the slot is consumed with no replay. Passed: Flash nonstream (7in/76out), Flash **stream** (7in/89out), Argon nonstream (38in/5out), Argon **stream** (38in/5out), Sonnet nonstream (18in/4out) — all with exact debits and zero residual reservations. **Both Gemini streams pass live with the correction.** Grok returned HTTP 200 with exact-debit usage (1249in/532out) but 532 output tokens exceed the 512 request bound, so the bounded acceptance failed the slot (fail-closed, as designed after the earlier over-bound Major). Input scale matches ca6 Grok observations; the Zen/Grok path is untouched by the streaming correction. Final writer state captured (remaining 0.0867455, zero reservations; spent 0.0132545 reconciles exactly with the ledger sum) and the writer stopped. Production gate stays open. Next requires a reviewed amendment: funded full re-run under a new identity (remaining 0.0867 is below the 0.096335 worst-case-plus-reserve requirement), an explicitly reviewed subset scope, or deeper Grok investigation first.
