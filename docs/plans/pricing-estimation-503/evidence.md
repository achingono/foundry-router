# Pricing-estimation 503 evidence

Status: Implemented and deployed; guarded handoff, no-egress acceptance and ingress restoration passed.

- Live read-only diagnosis: loaded Terra pricing USD/M 2.5 input / 0.1 cached / 7.5 output and ready=true. Healthy Terra candidates had both successful and rejected requests in the same process. The exact supplied ID was outside the retained log sample; exact-body cause remains inference.
- Local reproduction: a 2,010,078-byte synthetic request passes the 2,097,152-byte intake limit but previously failed the separate 2,000,000 bound with None, producing pricing_unavailable/503.
- [Plan review](plan-review.md) approved before implementation. [Independent contextual review](implementation-review.md) found no Critical/Major defects. Sonar script is absent; no scan pass claimed.
- Focused original run:130 passed. Added exact-intake-cap API forwarding and checked missing-media-price regressions address both review suggestions; expanded focused result:132 passed (including exact-cap actual intake/forwarding and missing media price with valid token prices).
- Full suite:2,884 passed,3 skipped,19 deselected;90.45% coverage. Sandbox run was interrupted because local loopback tests were blocked; unrestricted complete run passed. Logs remain private temporary files.
- Ruff lint/format pass across repository; Mypy passes76 source files.15 real Azurite tests pass against a temporary emulator.
- Docker native build passes. Synthetic Docker health/live and ready both return200; just-over-2M input with invalid max_output_tokens returns422 request_estimation_unavailable with zero debit/reservations. No provider inference.
- Default/configured intake, pools, prices, auth, media profiles and streaming behavior are unchanged by the code fix. Known request failures are distinct from missing token/media prices; old estimator wrapper preserves None semantics for settlement callers.

Production handoff and acceptance completed as recorded below. No user prompts, model outputs, image data or credentials are recorded in repository evidence.

## Production outcome

Environment-specific historical details were redacted. Original operator records are retained privately.
