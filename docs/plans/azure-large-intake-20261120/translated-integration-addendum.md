# Prepared Azure translated requests

Status: proposed for independent review. This is the third increment from the [integration amendment](runtime-integration-amendment.md), following the [native route increment](route-integration-addendum.md). It does not enable production intake or expand any provider's feature set. The current sole runtime writer retains ownership; implementation begins after this plan is approved and the native increment is verified and frozen.

## Request budgets without shared adapter mutation

The current Foundry Anthropic adapter inherits the compatible adapter's256KiB aggregate text bound. MAI additionally caps its prompt at64KiB and revalidates it before output translation. Those local input limits must be passed explicitly through the prepared path to support the approved larger Azure request envelope. The1GiB candidate remains router headroom, not an assertion of provider acceptance or context capacity.

Use a fresh, request-scoped Azure adapter instance carrying an immutable effective request text budget, derived from the frozen preparation policy and bounded by its configured wire allowance. Extend the adapter factory only for `azure_anthropic` and `azure_mai` when this explicit budget is present. Never mutate `_ADAPTERS`, class constants, shared Settings or ordinary provider defaults. The compatible message builder may consume this instance budget, but its ordinary256KiB default and existing roles/items/parts constraints stay intact. Ordinary MAI retains64KiB. Child A validation and Child B's actual adapter rebuild/rechecks must receive the same bound. Parent response processing must not accidentally revert an already validated prepared request to an ordinary input cap.

Expand prepared eligibility only to the three already supported Azure provider types and their existing supported operations. Check every configured candidate before admission; never remove a non-Azure candidate to enter the enlarged path. Preserve feature-based candidate results and existing pool/ranking behavior. Anthropic remains nonstreaming text Responses; MAI remains a nonstreaming single-PNG request with the existing tool/metadata restrictions and priced image ceiling. Other compatible/OpenCode providers retain ordinary limits. No media, tool, streaming or operation support is inferred from larger bytes.

## Bounded response context

The parent must never receive the parsed large input or reconstruct a fabricated body for estimation. Child A returns only typed response context needed after dispatch, bound to the prepared input digest, policy, logical model, operation and accepted candidate/provider. Child B must reproduce the same context before dispatch.

For Anthropic this consists of the already validated bounded metadata and its fixed text-only response policy. Its response adapter does not need input text to validate output. Preserve current output byte/block/usage limits and refusal handling.

For MAI carry the validated one-PNG request policy and bounded metadata in a dedicated typed prepared response context. Keep the current ordinary `request_body` validation path intact. The prepared output path consumes this bound context instead of calling request validation again with a missing or dummy prompt. Preserve isolated PNG inspection, digest/byte identity, dimensions, output limits, output-lifetime ownership and reserved image liability when usage is absent. A generic unbound `validated=True` flag is insufficient.

Keep the existing metadata shape limits:16entries,64-character keys and512-character values. Admit their valid UTF-8 extremes, including non-BMP characters. Bound context using the actual compact UTF-8 serialization, with a64KiB maximum; if the existing64KiB worker reply cannot also contain the bound policy/candidate fields, raise only the fixed reply ceiling to128KiB with worst-case tests. Do not truncate metadata, retain request text, allow arbitrary context keys or relax output validators. Include this small additional retained memory in final runtime capacity measurements.

## Forwarding and financial behavior

Prepared transport still supplies selected-adapter bytes and exact Content-Length through the existing backend URL/auth/allow-list boundary. Preserve per-attempt uncertainty, quota admission, retry/failover rules, reservation deadlines and final cleanup from the native increment. Do not recompute costs from response context. The original complete request estimate remains authoritative for reservation and conservative fallback; actual Anthropic usage settles normally, and MAI retains its existing priced one-image behavior. A later adapter failure cannot release liability from earlier possible dispatch.

## Verification and ownership

Add consuming-mock tests for above-2MiB supported Anthropic text and MAI prompt requests, with aliases, model-last input, multibyte text and exact selected deployment/adapter bytes. Test deliberate small-budget refusal separately. Verify inherited message-building and every recheck use the effective bound; ordinary Azure and all non-Azure adapter defaults remain unchanged. Exercise mixed-provider exclusion, metadata extremes/context tampering, incorrect provider/digest/policy binding, Anthropic output refusal/usage/errors and MAI inspected output plus missing-usage liability. Preserve all existing unsupported-feature cases.

The runtime writer owns the feature-local preparation/worker modules, adapter factory and Azure/compatible adapter boundaries, prepared forwarding/output context, associated tests and documentation. No infrastructure or live provider calls are part of implementation. Run focused tests, full suite/coverage, static checks and applicable Linux/Docker verification, followed by independent deep review. All new/runtime coverage must remain at least80%. Update configuration/API/security/operations/traceability to describe the actual envelope and unchanged feature restrictions. Native full-runtime/mixed-traffic capacity, ACA probes and exact deployment remain separate gates.
