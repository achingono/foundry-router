# Observability and Troubleshooting

## Status: Implemented (single-process Prometheus + live diagnostics; opt-in OTLP aggregation implemented locally; deployed collector unverified)

Use structured JSON logs with correlation IDs (`x-request-id`). Record request ID, model, backend, endpoint type, status, latency, tokens, estimated cost, retry count, streaming flag, routing state, and routing score. Never record authorization headers, API keys, prompts, or model outputs.

## Structured Decision Logging (Implemented)

The router emits structured `routing_decision` logs on every candidate selection containing:
- `request_id`: Tracing correlation ID
- `model`: Resolved canonical logical model
- `requested_model`: Client-supplied model identifier
- `resolved_model`: Canonical target
- `alias`: Whether a configured alias was used
- `operation`: `responses` or `embeddings`
- `selected_backend`: Chosen backend ID or `null`
- `reason`: Rationale (`selected`, `all_candidates_in_cooldown_or_disabled`, `insufficient_credit_capacity`, etc.)
- `estimated_request_cost_usd`: Conservative request reservation amount

Per-backend candidate detail (health, cooldown, credit, score, quota headroom) is emitted on a separate `routing_decision_detail` event at `DEBUG` on success and `WARNING` on failure, so production `INFO` carries the decision without the full candidate array (Phase 10 source-volume reduction).

For configured quota groups, candidate details also include the `quota_group`, normalized
`quota_headroom`, and remaining RPM, input TPM, and RPD. These fields identify project groups and
backend IDs only; credentials are not logged.

## Live Administrative Diagnostics (Implemented)

Authenticated administrators can query `GET /admin/status` (requires `x-admin-key`).
- **Configuration snapshot**: Returns configured backends, endpoints, providers, supported operations, regions, deployments, models, weights, cycle parameters, and the separate `model_aliases` map. Supported operations are configured capabilities, not probed provider availability.
- **Live diagnostics**: Exposes health state, cooldown remaining seconds, credit state, available credit, reserved in-flight amount, active reservation count, oldest active reservation age in seconds, and cycle boundary timestamps without disclosing secrets. Each credit group also reports its effective reserve policy and provenance (`inherited` from app-wide settings or group `override`). Table-backed diagnostics are verified in the [scoped af-opencode production recovery](../plans/af-opencode-production-recovery-20261120/evidence.md).
- **Quota diagnostics**: For configured quota groups, each backend includes its group ID, RPM/input-TPM/RPD usage and remaining budget, exhaustion state, and reset delay. Keys sharing a group show the same snapshot. These values are in-process estimates, not authoritative Google counters. Google logical model aliases (never provider model IDs substituted upstream) are used in public results and telemetry.
- **Multi-replica support**: Table credit/health, synthetic two-replica verification and scoped production Sol/Luna inference/restart persistence are verified. Production remains at one Table-backed replica; real multi-worker aggregation/admission and scale acceptance are pending.

## Reservation Lifecycle Safety (Implemented)

Each in-memory credit reservation tracks a monotonic creation timestamp. A bounded lock-protected sweep (from `assess` and `try_assign_reservation`) settles reservations older than `reservation_max_age_seconds` (`FOUNDRY_RESERVATION_MAX_AGE_SECONDS`, default 900 seconds) conservatively: valid retained settlement intent wins; otherwise the full reserved estimate is charged, including legacy/pre-egress rows. Confirmed explicit releases charge zero. The sweep is disabled for a non-finite age; production defaults enable it. Keep the age beyond legitimate stream duration; later authoritative reconciliation can correct overestimated recovery charges.

For `AzureTableCreditStore`, the explicit reaper scans group `req-*` rows and atomically debits retained intent or the full estimate while decrementing inflight reservations and deleting the row. Fresh balance and reservation ETags guard recovery against intent/finalization races. Reconciliation invokes it best-effort; diagnostic scans require `query_entities`. See [recovery and cleanup policy](shared-resource-credit.md) for ambiguous admission, bounded ownership and cancellation handling.

## Credit and Pricing Configuration Completeness (Implemented)

Incomplete Table sync fails explicitly at startup/request admission; retained recovery aliases do
not permit dispatch under new incomplete Settings. Periodic ownership maintenance independently
checks all known partitions, freeing only confirmed absent/finalized slots and preserving incomplete
or ambiguous owners. Post-output stream failures debit known usage or full reserve, including when
the telemetry status is 502. See [operations](shared-resource-credit.md).

`GET /health/ready` reports `backend_credit_config_complete` and `model_pricing_complete`, plus `state_store_reachable` in table mode. The storage check verifies each unique routable metered credit group has a balance row and checks health-table reachability; probes are cached for at most five seconds. `rate_limit_share_valid` and a `rate_limit_share_<group>_<dimension>_valid` check identify any per-replica RPM, input-TPM, or RPD share that floors to zero. Readiness returns `503` for any failed check; this is a readiness-level signal, not a configuration-load failure. Request-time credit and quota admission still fail closed independently of the cached readiness result.

A `pricing_unavailable` routing failure historically also covered request estimation bounds. The [estimation correction](../plans/pricing-estimation-503/evidence.md) is **Implemented and deployed**: Responses estimates honor the existing configured intake cap, and known unestimable request shapes log `request_estimation_unavailable` and return HTTP 422 before egress. Missing/invalid token or media pricing remains HTTP 503. Check `model_pricing_complete` and loaded pricing to separate configuration failures from request-specific failures. Never collect prompts, tool outputs, images or credentials to diagnose this distinction.

## Prometheus & OpenTelemetry Metrics (Implemented single-process; opt-in OTLP aggregation implemented locally; deployed collector unverified)

The router exposes a Prometheus-compatible `/metrics` endpoint for in-process metrics:
- `foundry_router_requests_total{model, backend, status}`: Request outcome counter.
- `foundry_router_latency_seconds{model, backend}`: Latency and time-to-first-token (TTFT) histogram.
- `foundry_router_estimated_cost_usd_total{model, backend}`: Cumulative estimated request-cost.
- `foundry_router_backend_health_state{backend}`: Current backend health state gauge.
- `foundry_router_credit_available_usd{backend}`: Nonadditive backend view of estimated account credit.
- `foundry_router_credit_group_available_usd{credit_group}`: Canonical unique account spendable estimate.
- `foundry_router_credit_group_debited_usd_total{credit_group}`: Cumulative actual settlement/recovery ledger reductions, including missing-usage full-reservation charges.
- `foundry_router_credit_group_recovered_debit_usd_total{credit_group}`: Expiry-recovery subset of the preceding counter.
- `foundry_router_rate_limit_remaining{backend, quota_group, limit}`: Remaining configured RPM, input TPM, or RPD budget.
- `foundry_router_rate_limit_exhausted{backend, quota_group}`: Whether the project quota group is exhausted.
- `foundry_router_rate_limit_cooldown{backend, quota_group}`: Whether the backend is currently in quota cooldown.
- `foundry_router_model_alias_info{alias, target}`: Bounded configured alias mapping gauge.
- Request, latency, and cost series count once under the canonical `model`; alias attribution comes from logs and the admin mapping.
- `/metrics` uses admin authentication (`x-admin-key` or Bearer admin token).
- Single-process in-memory collection via `InMemoryMetricsStore` (implemented in Phase 06).

Opt-in OpenTelemetry push is implemented and verified with two local subprocess workers
and a restarted worker. File-based Prometheus aggregation alone does not combine Container
App replicas. Deployed collection and acceptance remain unverified.

Canonical debit counters are **Implemented and verified in the scoped production Table recovery**
on admin/Prometheus; see [accounting correction evidence](../plans/credit-accounting-correction/evidence.md). They exclude initial
seed deductions and reconciliation/config adjustments, persist in Table balance transactions,
and reset on memory-process startup. Old Table rows start these counters at zero; they do not
reconstruct historical deductions. Shared account views across Table workers must not be summed.
They are not added to per-worker OTLP exports. Request-cost counters can omit conservative
charges when usage is unavailable; use canonical debit totals to inspect complete ledger
deductions. See [accounting operations](shared-resource-credit.md).

## Operator Checks

Shared credit account diagnostics and drained-state migration are described in
[shared-resource credit operations](shared-resource-credit.md). `/admin/status.credit_groups`
exposes each account once; backend entries identify `credit_group` and mirror its snapshot.

When a request fails, inspect model configuration, candidate availability, backend state, cooldown expiry, quota signals, credit estimate and reserve, and retry count. Distinguish upstream errors from router validation errors. Administrative status must never reveal credentials.

## Cost and Credit Warnings

Estimated spend is not authoritative Azure cost. Stale reconciliation state or negative estimates must be visible. If all candidates are protected or a conservative request reservation cannot fit, return an explicit safe-capacity error (`503 insufficient_credit_capacity`) rather than silently routing unsafely.

## Central OTLP aggregation

**Implemented** locally with pinned OTel SDK/encoder 1.45.1. Every process exports request,
latency, estimated-cost and exclusion instruments as cumulative streams with a unique
`service.instance.id`. Aggregate rates/increases per resource lifetime before summing across
workers/replicas. For cumulative collectors, the first sample contributes its full value;
later samples contribute positive differences, keyed by resource, instrument, attributes
and start/end timestamps. Ignore repeated/stale samples. Restart creates a new lifetime.
Do not sum repeated cumulative snapshots as fresh events.

Shared credit/quota gauges remain local authenticated snapshots and are nonadditive across
replicas. Use canonical account/group views and appropriate latest/min grouping; backend
health is instance-specific. The latency histogram measures existing completion/stream
duration, not an independent TTFT signal. Local reset clears Prometheus counters while OTel
instruments remain monotonic until the process lifetime ends.

Exporter dispatch is single-shot HTTPS with no redirects or ambient proxies/auth, a total
network deadline, 1 MiB protobuf request bound and 64 KiB acknowledgement bound. Complete
HTTP200 protobuf acceptance, partial rejection, malformed acknowledgement and transport
failure have separate safe health categories. `/admin/status.telemetry` exposes enablement,
state, rejection count, series count and dropped observations without endpoint/auth values.
Failures do not change inference outcomes or credit settlement. The next periodic cumulative
snapshot can recover earlier delivery; shutdown stops the reader with its serialized final
collection. Unsaved final exports remain lost/unknown, never claimed delivered.

Actual local two-worker periodic collection, repeated/out-of-order snapshots and restart
produced nine requests, $4.50 synthetic estimated cost and matching histogram/exclusion totals.
This verifies local central aggregation semantics. Production uses Table/one after scoped Sol/Luna inference acceptance; deployed aggregation/admission and scale-out gates remain pending.

## Existing console-log aggregation alternative

[Completion console observations](completion-logs.md) are implemented locally behind the default-off `FOUNDRY_COMPLETION_LOGS_ENABLED` setting. They add bounded process/event identities and redacted completion measurements at existing metrics sites. Existing Azure Monitor ingress/resource metrics and Log Analytics can support the reviewed production preservation approach; deployed ingestion/completeness, alerts and scale acceptance are still unverified.
