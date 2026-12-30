# Requirements Traceability

The original monolithic requirements document was split into the following destinations. This table is the audit map for sections 1–49.

| Source sections | Destination |
| --- | --- |
| 1–3, 49 | [index](../index.md), [decisions](index.md) |
| 4–5, 27, 40 | [architecture](../architecture/index.md), [operations](../operations/index.md) |
| 6–9, 24 | [API](../api/index.md), [configuration](../configuration/index.md) |
| 10–16, 18–20, 32, 33–36, 43–45 | [routing](../features/routing.md), [configuration](../configuration/index.md) |
| 17, 22–23 | [observability](../operations/observability.md) |
| 21 | [operations](../operations/index.md) |
| 25, 38 | [security](../configuration/security.md) |
| 26, 28 | [operations](../operations/index.md), [development](../development/index.md) |
| 29 | [solution structure](../architecture/solution-structure.md) |
| 30 | [configuration](../configuration/index.md) |
| 31 | [operations](../operations/index.md), [API](../api/index.md) |
| 37 | [testing](../development/testing.md) |
| 39 | [testing](../development/testing.md) |
| 41–42 | [decisions](index.md), [routing](../features/routing.md) |
| 46 | [README](../../README.md), [getting started](../getting-started/index.md), and all topic guides |
| 47–48 | [AGENTS.md](../../AGENTS.md), [development](../development/index.md), [testing](../development/testing.md) |

The rewritten documents preserve the safety-critical requirements: credit versus quota separation, per-backend cycles, reserves, concurrency reservations, bounded failover, no retry after streaming begins, configured-backend-only egress, stale-cost handling, and explicit implementation-status labeling.

## Shared Resource Credit Traceability (Implemented runtime)

### Isolated acceptance watchdog

| Requirement | Implementation status | Evidence |
| --- | --- | --- |
| Budget fencing, bounded request/response validation and one-use diagnostic/restart primitives | Partially implemented locally; process wiring and Azure validation remain open | [Remediation evidence](../plans/table-watchdog-review-remediation-20261101/evidence.md) |

### Configurable compatible upstreams

**Implemented with mocked verification**; live upstream support remains **Planned**.

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Arbitrary model pools with exact HTTPS roots and server Bearer credentials | `config/`, `backends/` | `tests/unit/test_compatible_provider.py`: raw unsafe-path rejection, namespace body IDs, origin/port/path confinement and auth stripping |
| Independent bounded text capability and Responses/embedding translation | `api/adapters/compatible_text.py`, shared translator | Unit and real ASGI mocked integration suites; unsupported features rejected before dispatch |
| Usage/cancellation settlement, 429-only failover, no retry after downstream output | `forwarding/`, existing routing/accounting stores | `tests/integration/test_compatible_provider_integration.py`: known/missing/malformed usage, 5xx, cancellation, mixed Google pool, failed terminal and zero retained reservations |
| Translated-stream partial counts preserve reservation cost until verified completion; input quota remains independent | `forwarding/` attempt ownership and stream finalization | `tests/unit/test_google_stream_settlement_integrity.py`: cancellation, unstarted response, protocol/transport failure, clean completion, zero price and signed complete-prefetch; live correction acceptance unverified |
| Preserved Google behavior and exact local/live scope | Existing Google adapters and oracle | Immutable characterization fixtures; [provider evidence](../plans/openai-compatible-provider/evidence.md) |

### OpenCode Zen and OpenRouter backends

The staging roster harness is **Implemented** and the staging router deployed, with partial live
acceptance: two passes, failed third case, two unattempted successors. Immutable
release/policy binding, mixed reserve diagnostics and halt/no-replay behavior
are covered by 69 offline checks. See
[completion evidence](../plans/production-zen-openrouter/completion-2026-10-12.md)
for exact scope and remaining gates.

**Implemented with mocked verification and partial live public/admin acceptance**.
The later two-model OpenRouter release below is deployed and accepted for non-streaming
Responses; production qualification of the other roster models remains **Planned**.

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Explicit Zen/OpenRouter providers with exact HTTPS roots and server Bearer credentials | `config/`, `backends/` | `tests/unit/test_zen_openrouter_config.py`, `tests/unit/test_zen_openrouter_transport.py`: operation-path/raw-path rejection, bounded deployment IDs, URL/auth confinement |
| Zen bounded stateless-text validation with Responses wire pass-through | `api/adapters/zen.py` | `tests/unit/test_zen_adapter.py`: allow-list, foreign-field, bounds, model-only substitution, usage/error mapping |
| OpenRouter fixed-dialect translation via shared text hooks | Adapter registry, `compatible_text.py` | `tests/integration/test_zen_openrouter_integration.py`: translated Responses/streaming/embeddings, routing-extra rejection |
| Single-shot dispatch, 429-only failover, conservative ambiguous-failure/cancellation settlement | `forwarding/` Zen paths, existing routing/accounting stores | `tests/unit/test_zen_forwarding.py`, integration 5xx/429/cancellation cases; [plan evidence](../plans/opencode-zen-openrouter/evidence.md) |
| Null-tolerant `reasoning` on translated messages with redacted rejection trace | `api/adapters/openai_compatible.py`, `compatible_text.py`, `forwarding/` debug hook | `tests/unit/test_reasoning_tolerance.py`, OpenRouter null/content integration cases; [amendment](../plans/zen-openrouter-live-verification/amendment-reasoning-tolerance.md) |

### Process-local combination exclusion

Repeated-failure routing exclusion is **Implemented with synthetic verification** in
`routing/exclusion.py`, selection/failover hooks, admin diagnostics and metrics. Tests
in `tests/unit/test_routing_exclusion.py` establish stream/nonstream independence,
generation-fenced probe ownership, credit-admissible fallback and recovery. The
[design and scope](../plans/google-ai-studio-tools-multimodal/live-runner/quota-exclusion-design.md)
and [operations](../operations/google-features.md) retain memory-only, single-replica
limitations; no production rollout or cross-restart persistence is claimed.

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Safe canonical credit namespace; optional backend-default groups and canonical Settings keys | `src/foundry_router/credit_groups.py`, `config/` | `tests/unit/test_shared_resource_credit.py` |
| Per-group reserve overrides with app-wide inheritance; fail-closed unknown/non-metered keys | `config/group_reserves.py`, `config/`, `routing/`, `api/routes/admin.py`, `api/google_sealing.py` | `tests/unit/test_group_reserves.py` (38 checks; 100% new-module coverage); implementation review and live validation pending per [amendment](../plans/production-zen-openrouter/amendment-per-backend-reserves.md) |
| Combined cross-model capacity, group cycles/reservations, immutable ownership and legacy defaults | `credit.py`, `state/table.py` | Shared-credit unit tests; Azurite cross-model contention/settlement/restart test |
| Typed finalization failure; no second egress after failed release; independent quota/telemetry cleanup | `routing/`, `forwarding/`, `api/common.py` | Failover, cancellation, streaming and settlement-failure regressions |
| Unique routable-group readiness, canonical admin/metric views and reconciliation counts | `api/routes/`, `metrics/`, `reconciliation/`, `main.py` | Shared-credit diagnostics/readiness/reconciliation tests |
| Complete canonical actual debit/recovery visibility, idempotent same-transaction counters and legacy Table compatibility | Implemented; production memory counters deployed, Table locally verified | `tests/unit/test_credit_accounting_correction.py`; [correction gates/rollout evidence](../plans/credit-accounting-correction/evidence.md) |
| Explicit cached-input price and validated provider subset; full-price admission and safe malformed-cache fallback | Implemented and deployed in production; nonzero-cache inference unverified | `tests/unit/test_credit_accounting_correction.py`; [correction gates/rollout evidence](../plans/credit-accounting-correction/evidence.md) |
| Drained writers and explicit starting estimates; no implicit partition sum/migration | [operations](../operations/shared-resource-credit.md) | [verification evidence](../plans/shared-resource-credit/evidence.md) |
| Twelve deployments/six pools/two production credits without placeholder deployment | Implemented (production configuration and fs-swarm pool inference) | [Production inference](../plans/production-inference/evidence.md); single-pool admission/settlement with fs-openclaw-served dispatches in [failure/admission evidence](../plans/production-failure-admission/evidence.md); remaining-pool coverage, live failover and Table cut-over pending |
| Independent-review financial recovery: conservative legacy expiry, durable intent and dual ETag settlement | `credit.py`, `state/table.py`, `state/azure.py` | `tests/unit/test_credit_recovery.py`; real Azurite intent/recovery race |
| Ambiguous admission hard-stop, metering-aware serialized publication and bounded same-ID ownership | `credit.py`, `state/table.py` | Commit-then-timeout/no-egress, metering-flip, interleaving, incomplete discovery and ownership-limit fault tests |
| Context close cannot suppress financial cleanup; repeated cancellation and bounded timeout join | `cleanup.py`, `forwarding/` | Close-error, repeated-cancel, timeout and non-cooperative bounded-tracking fault tests |
| Failed membership sync blocks new-settings egress; same-object retry | `state/table.py`, routing typed-error boundary | `tests/unit/test_credit_follow_up.py`; real Azurite failed-sync/retry regression |
| Periodic complete ownership discovery retires absent/finalized slots independently of provider availability | `state/table.py`, `reconciliation/` | No-commit timeout, external reaper, lost acknowledgement and incomplete/ambiguous cap regressions; real Azurite |
| Post-output failed streams charge known usage or full reserve, never status-based zero intent | `forwarding/` | Memory/Table known/no-usage/zero-usage regressions; real Azurite full-reserve debit; corrected existing main test |

## Logical Model Alias Traceability (Implemented)

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Explicit one-hop alias-to-canonical-pool configuration with bounded validation | `src/foundry_router/config/model_aliases.py`, `src/foundry_router/config/` | `tests/unit/test_model_aliases.py`, `tests/unit/test_config.py` |
| Responses/embeddings alias resolution before admission with canonical accounting | `src/foundry_router/api/routes/openai.py`, `src/foundry_router/routing/` | `tests/unit/test_model_aliases.py`, `tests/unit/test_main.py` |
| Alias catalog, admin mapping, canonical metrics/readiness, and redacted diagnostics | `src/foundry_router/api/routes/`, `src/foundry_router/metrics/` | `tests/unit/test_model_aliases.py`, `tests/unit/test_metrics.py` |
| Optional nonsecret Bicep/env wiring with empty default and no new resources | `infra/main.bicep`, `infra/typed.bicep`, `infra/modules/containers/router.bicep` | Bicep build with only pre-existing warning; rendered env propagation verified |

Production deployment, six live Responses cases and actual Codex reviewer allow/deny/injected-error validation passed; see [production alias evidence](../plans/model-aliases-production/evidence.md). Exact credit continuity in the operator-directed unfenced memory rollout is unverified. An alias does not imply specialized-model equivalence.

## Implemented Hardening Traceability

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Strict configuration shape and secret validation | `src/foundry_router/config/` | `tests/unit/test_config.py` |
| Configured per-backend HTTPS origin/base-path egress only | `src/foundry_router/backends/` | `tests/unit/test_backends.py` |
| Redacted failure logging and request context cleanup | `src/foundry_router/logging/`, `src/foundry_router/main.py` | `tests/unit/test_logging.py`, `tests/unit/test_main.py` |
| Reproducible package and image smoke path | `README.md`, `pyproject.toml`, `Dockerfile`, CI workflow | Phase 01 Hardening evidence |
| Combined test coverage gate | `.github/workflows/ci.yml` | CI coverage command |

## Phase 02 Forwarding Traceability

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Authenticated Responses and embeddings forwarding | `src/foundry_router/main.py`, `src/foundry_router/backends/` | `tests/unit/test_main.py` |
| Unknown-model and malformed-request rejection before egress | `src/foundry_router/main.py` | `tests/unit/test_main.py`, `tests/integration/test_full_flow.py` |
| Deployment URL/API-version construction and backend credential isolation | `src/foundry_router/config/`, `src/foundry_router/backends/` | `tests/unit/test_main.py`, `tests/unit/test_backends.py` |
| Streaming pass-through without retry/failover, including pre-output failure handling | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Required deployments, deterministic tie-breaking, strict embeddings input, and correlation propagation | `src/foundry_router/config/`, `src/foundry_router/main.py` | `tests/unit/test_config.py`, `tests/unit/test_main.py` |

## Phase 03 Routing Traceability

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Retryable failure classification (429/5xx/transport), bounded retries, and exponential backoff with `Retry-After` parsing | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Backend health state tracking (`ACTIVE`, `QUOTA_COOLDOWN`, `ERROR_COOLDOWN`, `DISABLED`) with `asyncio.Lock` protection | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Cooldown-aware backend filtering and single failover to next candidate | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Exhausted-cooldown response (`429`/`503`) with minimum remaining `Retry-After` | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Streaming contract preservation: retry/failover only before first chunk; post-start failures emitted as SSE error events | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Safe upstream response-header propagation and stream context cleanup | `src/foundry_router/main.py` | `tests/unit/test_main.py` |

## Phase 04 Credit Scheduling Traceability

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Local per-request cost estimation for Responses and embeddings with pricing fail-closed behavior | `src/foundry_router/credit.py`, `src/foundry_router/main.py` | `tests/unit/test_main.py`, `tests/unit/test_credit.py` |
| UTC cycle-window handling and local backend estimate initialization | `src/foundry_router/credit.py`, `src/foundry_router/config/__init__.py` | `tests/unit/test_config.py`, `tests/unit/test_main.py`, `tests/unit/test_credit.py` |
| In-memory request reservation lifecycle with guaranteed release via `try...finally` | `src/foundry_router/credit.py`, `src/foundry_router/main.py` | `tests/unit/test_main.py`, `tests/unit/test_credit.py` |
| Non-2xx response zero-charge release (releasing reservation without debiting backend) | `src/foundry_router/main.py` | `tests/unit/test_main.py` (`test_non_2xx_response_releases_reservation_without_charge`) |
| Streaming terminal SSE `usage` parsing for exact cost finalization | `src/foundry_router/main.py` | `tests/unit/test_main.py` (`test_stream_response_uses_terminal_usage_to_finalize_charge`) |
| Safe-capacity rejection without backend egress (`insufficient_credit_capacity`) | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Credit-aware candidate scoring layered after health/cooldown filtering | `src/foundry_router/credit.py`, `src/foundry_router/main.py` | `tests/unit/test_main.py`, `tests/unit/test_credit.py` |
| Explainable routing structured decision logging (`routing_decision` event) | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Dedicated unit test suite with >= 90% coverage for `credit.py` | `tests/unit/test_credit.py` | `tests/unit/test_credit.py` (91.07% module coverage) |

## Phase 05 Modular Routing & Cost Reconciliation Traceability (Implemented)

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- |
| Modular decomposition of `main.py` into decoupled domain packages | Implemented | `src/foundry_router/{health,routing,forwarding,api}/`, `src/foundry_router/main.py` | `tests/unit/test_main.py`, `docs/plans/phase-05-routing-reconciliation/` |
| Background periodic billing reconciliation loop applying externally supplied remaining-credit snapshots (`reconciliation_interval_minutes`) | Implemented locally — static replacement overrides and opt-in bounded Azure Cost Management downward-only cycle-bound ceilings; subscription USD/CAD configuration and dated public daily CAD conversion; live Azure acceptance remains unverified | `src/foundry_router/reconciliation/`, `src/foundry_router/main.py`, `src/foundry_router/credit.py` | `tests/unit/test_reconciliation.py`, `tests/unit/test_azure_cost_reconciliation.py`, `tests/unit/test_cost_currency.py`, `tests/integration/test_azurite_cost_ceilings.py` |
| Graceful stale-cost fallback and non-blocking background adjustments | Implemented | `src/foundry_router/reconciliation/`, `src/foundry_router/main.py` | `tests/unit/test_reconciliation.py` |

## Phase 06 Distributed State & Observability Traceability (Implemented)

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- | --- |
| `CreditStore` protocol interface with swappable implementation boundary | Implemented | `src/foundry_router/credit.py` | `tests/unit/test_credit.py`, `tests/unit/test_state.py` (protocol conformance tests) |
| `HealthStore` protocol with in-memory implementation and Azure Table adapter | Implemented | `src/foundry_router/health/`, `src/foundry_router/state/table.py` | `tests/unit/test_state.py` (19 health store tests, 96.25% coverage) |
| Azure Table Storage authoritative credit and reservation adapter using same-partition ETag transactional batch | Implemented (adapter, identity-only client, conditional provisioning/wiring and tests); deployed multi-replica shared state Partially implemented pending Azure validation and two-replica deployment | `src/foundry_router/state/table.py`, `src/foundry_router/state/azure.py`, `infra/main.bicep` | `tests/unit/test_state.py`, `tests/unit/test_table_concurrency.py`, `tests/integration/test_azurite_distributed_state.py` |
| Optional Redis hot-state cache after a concrete latency requirement and separate approval | Planned | Future scope | `docs/decisions/adr/005-state-management.md` |
| Enriched `/admin/status` live diagnostics (health cooldowns, spendable credit, reset dates) | Implemented | `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Prometheus `/metrics` exporter (single-process in-process collection) | Implemented | `src/foundry_router/metrics/`, `src/foundry_router/main.py` | `tests/unit/test_main.py` |
| Multi-process metric aggregation (`prometheus_client` multiprocess or OpenTelemetry) | Planned for Phase 07 | `src/foundry_router/metrics/` | `docs/plans/phase-06-metrics-diagnostics/`, `docs/operations/observability.md` |

## Phase 07 Infrastructure, Connection Tuning & Operations Traceability (Implemented)

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- | --- |
| Bicep Infrastructure as Code for Azure Container Apps & Key Vault | Implemented | `infra/main.bicep`, `infra/parameters.*.json` | `infra/README.md` (deployment guide, 200+ LOC Bicep with Log Analytics, Key Vault, container app config) |
| Outbound HTTP connection pool limits (`httpx.Limits`) and HTTP/2 multiplexing | Implemented | `src/foundry_router/backends/__init__.py`, `src/foundry_router/config/__init__.py` | Settings fields (http_max_connections, http_max_keepalive_connections, http_keepalive_expiry_seconds, http2_enabled); AllowedBackendClient integration; all 227 tests passing |
| Lifespan graceful shutdown with request draining (`SIGTERM` timeout) | Implemented | `src/foundry_router/main.py` | `_active_requests` counter, `track_active_requests` middleware, `_drain_active_requests()` with timeout, integrated into lifespan context |
| Automated CI/CD deployment pipeline and operational smoke test suite | Implemented | `.github/workflows/deploy.yml`, `scripts/operations/smoke-test.sh` | GitHub Actions multi-stage workflow (build, validate, deploy staging, smoke tests); bash smoke test with retry logic and admin diagnostics validation |

## Phase 08 Credit-Integrity and Boundary Hardening Traceability (Implemented)

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- | --- |
| Server-owned reservation/finalization identity decoupled from client `x-request-id` (F1) | Implemented | `src/foundry_router/main.py`, `src/foundry_router/api/routes/openai.py` | `tests/unit/test_main.py` (`test_duplicate_client_request_id_creates_independent_reservations`) |
| Bounded request intake: `413` before JSON parsing, bounded token-estimation recursion (F2) | Implemented | `src/foundry_router/api/common.py`, `src/foundry_router/config/__init__.py`, `src/foundry_router/credit.py` | `tests/unit/test_api_common.py`, `tests/unit/test_credit.py` |
| Credit/pricing configuration completeness surfaced at readiness rather than a silent permanent 503 (F3) | Implemented | `src/foundry_router/api/routes/health.py` | `tests/unit/test_main.py` (readiness tests) |
| Reservation age tracking, bounded reaper, and admin visibility of reservation count/age (F4) | Implemented | `src/foundry_router/credit.py`, `src/foundry_router/api/routes/admin.py`, `src/foundry_router/config/__init__.py` | `tests/unit/test_credit.py` (reaper tests) |
| `parse_retry_after` hardened against non-ASCII digit headers (F5) | Implemented | `src/foundry_router/forwarding/__init__.py` | `tests/unit/test_main.py` (`test_retry_after_non_ascii_digit_returns_none`) |
| Streaming usage extraction pre-filter with unchanged charged-cost semantics (F7) | Implemented | `src/foundry_router/forwarding/__init__.py` | `tests/unit/test_main.py` (terminal usage tests) |
| Constant-work auth key comparison without early return (F8) | Implemented | `src/foundry_router/auth/__init__.py` | `tests/unit/test_auth.py` |
| Per-request `sync_from_settings` retained for correctness; made cheap via settings-identity fast path (F6, revised) | Implemented | `src/foundry_router/routing/__init__.py`, `src/foundry_router/credit.py` | `tests/unit/test_credit.py`, `tests/unit/test_main.py` |

F3 was implemented as a `/health/ready` diagnostic rather than a fail-fast config-load error: hard-failing config load on incomplete per-backend credit configuration or per-model pricing would have made the existing request-time fail-closed defense (`insufficient_credit_capacity`) unreachable and would have broken legitimate partial-configuration scenarios exercised by the existing test suite (see [risk register](../plans/phase-08-credit-integrity-hardening/risk-register.md)). F6 was implemented by retaining the per-request `sync_from_settings` call — removing it broke correctness for any caller that swaps the `Settings` singleton without a corresponding explicit sync — and instead adding a settings-object-identity fast path so repeated calls with the same (`lru_cache`d) settings instance are effectively free in production.

## Phase 09 Google AI Studio Multi-Key Quota Routing (Implemented; single-process scope)

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- | --- |
| Provider-specific Google OpenAI-compatible URL and Bearer header with client-header stripping | Implemented | `src/foundry_router/config/`, `src/foundry_router/backends/` | `tests/unit/test_config.py`, `tests/unit/test_backends.py`, `tests/unit/test_google_adapter.py`; vendor references in ADR-007/ADR-008 |
| One backend per key and project-scoped quota-group configuration, including unknown-group rejection | Implemented | `src/foundry_router/config/` | `tests/unit/test_config.py`, `tests/unit/test_main.py` |
| Monotonic 60-second RPM/input-TPM, Pacific-midnight RPD, bounded reservations and actual-token reconciliation | Implemented (in-memory single process) | `src/foundry_router/ratelimit.py`, `src/foundry_router/api/common.py`, `src/foundry_router/forwarding/` | `tests/unit/test_ratelimit.py`, `tests/unit/test_main.py` |
| Quota-headroom score, candidate filtering, project-wide proactive and reactive cooldown | Implemented | `src/foundry_router/routing/`, `src/foundry_router/forwarding/`, `src/foundry_router/credit.py` | `tests/unit/test_main.py`, `tests/unit/test_credit.py` |
| Homogeneous non-metered free-tier credit opt-out and zero pricing for free model pools | Implemented | `src/foundry_router/config/`, `src/foundry_router/api/routes/health.py`, `src/foundry_router/routing/` | `tests/unit/test_main.py`, `tests/unit/test_config.py` |
| Per-key/group quota diagnostics and budget/cooldown metrics | Implemented | `src/foundry_router/api/routes/admin.py`, `src/foundry_router/metrics/` | `tests/unit/test_main.py`, `tests/unit/test_metrics.py` |
| Cross-replica quota consistency and multi-worker quota/metrics aggregation | Planned | Future distributed rate-limit store | Phase 09 plan; no distributed quota adapter is implemented |

## Google AI Studio Responses Adapter (Implemented with Mocked Verification; Real Inference Planned)

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- | --- |
| Typed provider adapter boundary with Azure pass-through and Google request/response/SSE translation | Implemented | `src/foundry_router/api/adapters/` | `tests/unit/test_google_adapter.py`; [adapter evidence](../plans/google-ai-studio-adapter/evidence.md) |
| `supported_operations` validation with Azure/Google defaults and identical initial/failover eligibility | Implemented | `src/foundry_router/config/`, `src/foundry_router/routing/` | `tests/unit/test_google_adapter.py`, `tests/integration/test_google_adapter_integration.py` |
| Non-streaming Responses/embeddings translation with usage normalization and sanitized errors | Implemented | `src/foundry_router/api/adapters/`, `src/foundry_router/forwarding/` | `tests/unit/test_google_adapter.py`, `tests/integration/test_full_flow.py`, `tests/integration/test_google_adapter_integration.py` |
| Bounded incremental SSE translation with prefetch-validated commit and exactly-once terminal outcomes | Implemented | `src/foundry_router/api/adapters/`, `src/foundry_router/forwarding/` | `tests/unit/test_google_adapter.py` |
| Embeddings quota wiring on selection, failover, and finalization | Implemented | `src/foundry_router/api/routes/openai.py` | `tests/integration/test_google_adapter_integration.py` |
| Conservative estimates (instructions/history/overhead), enforced upstream output limits | Implemented | `src/foundry_router/credit.py` | `tests/unit/test_google_adapter.py` |
| Narrowed Google retries (429-only), backend-local auth cooldown, billable-failure settlement, no retry after downstream delivery | Implemented | `src/foundry_router/forwarding/`, `src/foundry_router/routing/` | `tests/integration/test_google_adapter_integration.py` |
| Real Google inference (non-streaming, streaming, embeddings, history, settlement) | Planned | Operator test topology | [Adapter plan](../plans/google-ai-studio-adapter/index.md) W7 gate; no live credentials used |

## Phase 10 Bicep Existing-Resource Support Traceability (Implemented as template code)

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- | --- |
| Mode-parameterised registry/vault (`new`/`existing`), derived image coordinates, external `registryServer`, no free-text image reference | Implemented | `infra/main.bicep`, `infra/bicepconfig.json`, `infra/modules/` | Build/lint pass with remaining BCP036 warning; BCP037 field removed after Azure rejection; `infra/parameters.example.json` |
| Registry pull + vault secret wiring with least-privilege role assignments and cross-RG modules | Implemented | `infra/main.bicep`, `infra/modules/registryPullRole.bicep`, `infra/modules/vaultSecretsRole.bicep` | Template + `infra/README.md` (first-deploy convergence, deployer permissions) |
| Name validation, daily ingestion cap + 90% alert, Analytics Classic console-log plan, source-volume reduction | Implemented | `infra/main.bicep`, `Dockerfile`, `src/foundry_router/routing/` | `tests/unit/test_routing_log_volume.py`; `infra/README.md`; Azure rejected Basic on the Classic table |
| Basic console-log plan through DCR-based ingestion migration | Planned | Current ACA integration is Classic and supports Analytics | Separate migration required; not deployed |
| Memory-mode conditional storage isolation and synthetic baseline smoke deployment | Implemented | `infra/modules/storageAccountResources.bicep`, `infra/main.bicep` | [Validation evidence](../plans/memory-mode-validation/evidence.md); real inference and Table runtime remain unverified |
| Exported Bicep mode aliases and sealed internal module contracts with compatible flat root API | Implemented | `infra/types/`, `infra/modules/`, `infra/main.bicep` | [Typing evidence](../plans/bicep-typing/evidence.md); compiler rejection checks, semantic ARM comparison and synthetic redeployment |
| Typed identity and observability resource modules | Implemented | `infra/modules/identity.bicep`, `infra/modules/observability.bicep` | [Extraction evidence](../plans/bicep-module-extraction/evidence.md); resource settings/GUIDs preserved, no credential outputs, synthetic redeployment verified |
| Typed Container Apps environment/router modules with secure password and explicit secret references | Implemented | `infra/modules/containers/`, `infra/types/containers.bicep` | [Container module evidence](../plans/bicep-container-modules/evidence.md); exact ACA payload/dependency equivalence and synthetic redeployment |
| Typed new registry/vault provisioning and resource-scoped grants | Implemented | `infra/modules/registry.bicep`, `infra/modules/key-vault.bicep`, `infra/types/resources.bicep` | [Registry/vault evidence](../plans/bicep-registry-vault/evidence.md); all four mode validations; existing/existing synthetic deployment verified |
| Opt-in public discriminated registry/vault/state interface with secure password and flat CI compatibility | Implemented | `infra/typed.bicep`, `infra/types/deployment.bicep` | [Public interface evidence](../plans/bicep-public-interface/evidence.md); branch schema rejection, parameter/output mapping and typed synthetic redeployment |
| Interim `maxReplicas: 1` guard with explicit single-revision mode and documented rollout overlap | Implemented | `infra/main.bicep`, `infra/parameters.*.json` | `infra/README.md`; deployed multi-replica shared state Partially implemented, Phase 11 Partially implemented |
| Backend/model/pricing/cycle topology wired via Key Vault secret references (`FOUNDRY_BACKENDS_JSON`, `FOUNDRY_MODELS_JSON`, `FOUNDRY_PRICING_JSON`, cycle/allowance/remaining) | Implemented (template code) | `infra/main.bicep` | Deep-review remediation; secret values remain operator-supplied out of band |

## Phase 11 Distributed State Wiring Traceability (Partially implemented)

Production configuration and cross-subscription registry pull are **Implemented**: six pools, 12 deployments and two credit groups; memory/one. [Production inference](../plans/production-inference/evidence.md) passed nonstream/stream for all pools through fs-swarm. Single-pool admission/settlement passed with fs-openclaw-served dispatches; remaining-pool coverage, live upstream 429/5xx failover and Table cut-over remain pending.

Azure Responses v1 deployment substitution, bounded SSE usage inspection and nested terminal usage settlement are **Implemented** and verified by [real inference evidence](../plans/foundry-inference/evidence.md). Embeddings remains deployment-scoped; real embeddings and provider failure traffic remain unverified.

| Requirement | Implementation Status | Package | Evidence |
| --- | --- | --- | --- |
| Conditional Azure Table provisioning, identity-only client wiring, `memory`/`table` state-backend validation | Implemented (template + settings code) | `infra/main.bicep`, `src/foundry_router/config/`, `src/foundry_router/state/azure.py` | `tests/unit/test_distributed_wiring.py`, `tests/unit/test_config.py` |
| Table writes exclude read metadata while preserving conditional ETags | Implemented; supplemental isolated live streaming settlement passed | `src/foundry_router/state/azure.py` | [Metadata evidence](../plans/table-write-metadata/evidence.md); SDK wire/strict Azurite/full suite |
| Table health/credit adapters with create-if-absent sync, ETag-guarded transactions, recompute-on-conflict | Implemented | `src/foundry_router/state/table.py` | `tests/unit/test_table_concurrency.py`, `tests/unit/test_table_client.py` |
| Failover releases first-backend reservation before second selection (no cross-partition orphan) | Implemented | `src/foundry_router/routing/` | Deep-review Finding 1; `tests/unit/test_main.py` failover tests |
| `finalize_request(backend_id=None)` scans configured partitions (not only TTL cache) | Implemented | `src/foundry_router/state/table.py` | Deep-review Finding 6 |
| Google payload substitutes `config.deployment` for logical model; `responses` maps to Google-supported `chat/completions` | Implemented | `src/foundry_router/backends/` | Deep-review Finding 3; `tests/unit/test_backends.py` |
| Azurite integration + unit collection without optional `azure` extra | Implemented | `tests/integration/azurite_fixtures.py`, `tests/unit/test_table_client.py` | `pytest -m "not azurite"` collection clean; azurite-marked tests skip without emulator |
| Rate-limit replica share wiring and per-replica effective limits | Implemented | `src/foundry_router/ratelimit.py`, `src/foundry_router/routing/` | `tests/unit/test_distributed_wiring.py` |
| Azure template validation and one-replica synthetic Table runtime | Implemented | `infra/`, `pyproject.toml`, state adapters | [Table runtime evidence](../plans/table-runtime-validation/evidence.md); token-only readiness and restart persistence verified |
| Two-replica synthetic deployment and individual container restart persistence | Implemented | Isolated Table test app | [Two-replica evidence](../plans/table-two-replica/evidence.md); real inference/provider admission traffic not tested |
| Existing-account cross-RG synthetic runtime | Implemented | Existing-account module and isolated test app | [Cross-RG evidence](../plans/table-existing-cross-rg/evidence.md); scoped token access, redeployment and restart persistence |
| Production cut-over | Planned | `infra/`, operations | Reconciled starting balances, real traffic verification and explicit cut-over runbook remain pending; production memory/one |
| Multi-worker metrics aggregation via multiprocess mode or OpenTelemetry | Planned | `src/foundry_router/metrics/` | Single-process Prometheus implemented; multiprocess planned |

## Memory Rollout Configuration

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Preserve explicit ingress IP restrictions during a memory-state deployment | `infra/main.bicep`, `infra/typed.bicep`, `infra/types/containers.bicep`, `infra/modules/containers/router.bicep` | Typed Bicep compilation and deployment passed with observed empty restrictions preserved; ingress mutation was explicitly prohibited. Exact credit continuity remains unverified; see [production rollout evidence](../plans/model-aliases-production/evidence.md) |
| Pin fresh estimated startup credit to an immutable secret version | `infra/main.bicep`, `infra/typed.bicep` | Loaded startup estimates matched fresh snapshot less existing reservations; [production rollout evidence](../plans/model-aliases-production/evidence.md) |

## Google tools and multimodal follow-up (Partially implemented)

| Requirement | Status | Boundary | Evidence |
| --- | --- | --- | --- |
| Default-off capabilities and exact combinations before initial/failover reservation | Implemented | config/google_features, routing | Feature unit/integration tests; implementation evidence |
| Unsigned function declarations/choices, complete serial/parallel history and independently charged caller turns | Implemented | api/adapters/google_tools | Pinned client round-trip and HTTP/quota tests |
| Bounded incremental call events, contiguous public indices, no retry after commitment | Implemented | Google decoder, forwarding | OpenAI 2.8.1 stream state and lifecycle regressions |
| Strict schemas/JSON objects, local completion validation and billable conversion failures | Implemented | google_schema, forwarding | Schema/refusal/usage/settlement tests |
| Small inline PNG container/raster bounds and conservative Google-only pool metering | Implemented | google_media, credit/config | Media, quota, pool and estimate tests |
| Bounded intake work/storage deadlines and cleanup before dispatch | Implemented | common/routing | Body/storage expiry and lifecycle tests |
| Native Google Responses surface | Partially implemented | Fixed URL/auth, ordered SDK replay, conservative usage/finish, independent local review | Native/PDF evidence; local PDF gate passed; live model validation pending |
| Inline native PDF input | Implemented locally | Independently reviewed bounded parser/isolated worker/immutable facts/conservative quota estimates | Native/PDF evidence; local resource/client gates passed; exact-model live gate pending |
| Signed continuation and finite WAV/AVI | Partially implemented | Owned state/media, exact profiles and accounting | Local code/client gates; signed startup and live gates remain closed |
| Larger images and generated media | Planned | Per-modality protocol/parser/pricing gates | Deferred decisions in ADR-010 |
| Live exact-model/client capability and production enablement | Planned | Operator validation | No live inference or deployment performed |

See [implementation evidence](../plans/google-ai-studio-tools-multimodal/implementation/evidence.md).

| Baseline JPEG entropy completeness/static VP8L with format opt-in and concurrent resource gates | Implemented | google_raster/google_media/profile | [Image-format evidence](../plans/google-ai-studio-tools-multimodal/jpeg-input/evidence.md); synthetic/local code gates |

| Finite native PCM WAV input and MIME-specific credit/input-TPM bounds | Partially implemented | google_audio, google_features, credit, native adapter | [Audio evidence](../plans/google-ai-studio-tools-multimodal/audio-input/evidence.md); SDK/routing/settlement and audio-only Linux maximum pass; combined/cancellation/live gates pending |

| Finite native raw DIB AVI and MIME-specific inputTPM/credit | Partially implemented | google_video, media facts, native/profile/credit | [Video evidence](../plans/google-ai-studio-tools-multimodal/video-input/evidence.md); exact-model codec and combined gates pending |

Generated image output is **Partially implemented**, with standard SDK image items, native
modality mapping, isolated bounded PNG inspection, pre-admission capacity/readiness and
conservative per-image settlement behind an unconditional startup gate. Synthetic local
and Linux HTTP evidence does not establish exact-model or production support; remaining
requirements are tracked in the [completion audit](../plans/google-ai-studio-tools-multimodal/completion-audit.md)
and [generated image evidence](../plans/google-ai-studio-tools-multimodal/generated-image/evidence.md).

Generated-audio T6/T7 is **Partially implemented** under an unconditional startup gate:
versioned SDK request/root output carrier, finite24kHzPCM WAV, strict audio-only native mapping,
separate seconds pricing/full billable reserve, shared two-unit admission and actual outer
middleware delivery/drain regressions. Maximum/malformed Linux resource checks passed;
corrected mixed-resource verification and final scoped review passed; exact-model live evidence
remains open.
See [audio output evidence](../plans/google-ai-studio-tools-multimodal/generated-audio/evidence.md).

Signed intake/worker hardening is **Implemented** locally: pre-buffer admission, active-worker
capacity ownership, abandoned-error redaction, strict canonical depth and owned snapshots.
Signed enablement remains **Partially implemented** pending resource and live gates. See
[runtime hardening evidence](../plans/google-ai-studio-tools-multimodal/signed-continuation/runtime-hardening.md).

## Shared quota accounting

| Requirement | Status | Boundary | Evidence |
| --- | --- | --- | --- |
| Full-group atomic quota across workers, independent of credit | Implemented locally | `state/quota.py`, `ratelimit.py` | `test_table_quota.py`, `test_azurite_quota.py` |
| Durable per-attempt failover and conservative cancellation settlement | Implemented locally | Routing/API/forwarding view | `test_table_quota_integration.py`, lifecycle regressions |
| Fail-closed bounds, policy changes, clocks and identity-only startup | Implemented locally | Config/state/main | [Plan evidence](../plans/distributed-quota-accounting/evidence.md) |
| Deployed multi-replica provider admission and clock guarantees | Planned | Rollout acceptance | Production remains memory/one |

## Metrics aggregation

| Requirement | Status | Boundary | Evidence |
| --- | --- | --- | --- |
| Central multi-worker/replica cumulative identities and histograms | Implemented locally | `metrics/otlp.py` | `test_otlp_metrics.py`, actual `test_otlp_processes.py` |
| Endpoint/auth bounds, partial acknowledgements, failure isolation and teardown | Implemented locally | Config/metrics/main | [Metrics evidence](../plans/metrics-aggregation/evidence.md) |
| Actual deployed collector and restart/rollout acceptance | Planned | Operations deployment | Production remains memory/one |

| Stateless Google compatible text signature output normalization | Implemented locally; exact live acceptance pending | `api/adapters/google_ai_studio.py`, generic identity output hooks | `tests/unit/test_google_stateless_signature.py`; immutable wire fixtures unchanged |

| Google compatible aggregate usage conservation | Implemented; corrected scoped local Responses against Google passed | Google usage normalization | [Correction plan](../plans/google-compatible-usage-integrity/index.md); actual Responses nonstream/stream settlement and coherent snapshot tests |

| Google unmetered pre-output failure handling | Implemented locally; production canary withheld | Default-off backend flag, routing-owned two-distinct-backend cap, per-dispatch quota and no retry after public SSE; [canary evidence](../plans/google-38-production-canary/evidence.md) retains live503 gate failures |

The [skip-DeepSeek staging continuation](../plans/roster-skip-deepseek/evidence.md) is implemented with80 focused checks and81.41% harness coverage; both execution attempts stopped before inference due health timeouts. MiMo/Spark live acceptance remains Planned.

The [passed-model staging selection](../plans/passed-openrouter-staging/evidence.md) accepts Luna/Haiku historical nonstream public/admin evidence and fresh read-only bindings/health. That staging selection did not qualify production or streaming; the later production release below records separate non-streaming acceptance.

Per-pool strict boolean `streaming_enabled` is Implemented locally with direct/alias zero-admission negative tests and nonstream/default-stream regressions. The [two-model production plan](../plans/openrouter-production-two/activities.md) records the reviewed rollout; completed acceptance is recorded below.

The [two-model production release](../plans/openrouter-production-two/deployment-evidence.md) is Implemented and deployed with an alias-safe streaming restriction before admission and four passing non-streaming staging/production checks. Wallet handoff, zero credit for the disabled account, coherent versioned secrets and baseline preservation were verified. OpenRouter streaming, Table and provider failover gates remain open.

### OpenCode native Google text routing

**Implemented with mocked verification; live/production Planned.** The
[Argon plan](../plans/opencode-gemini-argon/index.md) records the independent
review and exact rollout gates. Configuration requires a metered, priced,
text-only native thinking profile and a safe physical model segment.
`config/`, `backends/`, the adapter registry and `forwarding/` implement the
provider boundary. `tests/unit/test_opencode_google.py` and
`tests/integration/test_opencode_google_integration.py` verify raw-root/model
confinement, Bearer-only auth, native paths, thought-inclusive settlement,
pre-admission rejections, single-shot failures and no partial-stream failover.
Production remains memory/one on the existing release until live gates pass.

### OpenCode Anthropic nonstream text and five-model rollout

**Implemented with mocked verification; deployment Planned.** The
[five-model plan](../plans/opencode-zen-five-models/index.md) specifies native
Google, Responses and Anthropic Messages wires under one OpenCode account.
`opencode_anthropic.py`, configuration, backend transport and translated
forwarding implement strict bounded nonstream text, server-owned version/auth,
cache-inclusive usage and conservative ambiguous-failure accounting. New unit
and integration tests cover cache usage, malformed output, header/root/model
confinement, single-shot failures and streaming/feature rejection before egress.
`scripts/quality/opencode_five_validation.py` provides eighteen fixed immutable
slots, image/config/request binding, atomic consume-before-egress and fail-closed
replay/state/settlement checks. Live readiness, ledger acceptance and production
handoff are separate operational gates, not established by these tests.

Native Google model-status metadata validation is **Implemented** locally for
nonstream, content-stream and usage-only-stream envelopes, with bounded metadata
omitted from public output. Replacement five-model acceptance is **Planned**;
the first original staging slot failed and the consumed diagnostic identified
an unsupported envelope, without establishing its redacted field name. See the
[metadata amendment](../plans/opencode-zen-five-models/native-metadata-amendment.md).

### Subset production deployment (Flash/Argon streaming, Sonnet nonstream)

**Implemented and deployed** on ca7 (`zen-five-20261014-1`). A live Flash
streaming diagnostic established empty-`usageMetadata` early chunks as the
502 cause; the streaming decoder defers strict dimension checks for empty usage
objects only, with malformed/partial rejection, decrease detection and
conservative settlement preserved. Bounded subset staging (5/5) and production
acceptance (5/5) passed with exact debits under reviewed funding amendments;
Grok/Muse are excluded on the recorded over-bound failure. See the
[streaming resolution records](../plans/opencode-gemini-streaming/evidence.md).


## Additional Foundry protocol models

| Requirement | Implementation status | Evidence |
| --- | --- | --- |
| Foundry Anthropic root/auth with bounded nonstream Responses translation | Implemented and deployed; scoped nonstream live acceptance passed | test_foundry_translated_models.py and existing Anthropic regressions; [gates](../plans/foundry-three-models/evidence.md) |
| MAI one-image Responses projection, isolated PNG validation and positive ceiling debit without fabricated usage | Implemented and deployed; bounded live PNG acceptance and debit passed | MAI API/worker/cancellation regressions in test_foundry_translated_models.py; [gates](../plans/foundry-three-models/evidence.md) |
| Existing Terra/Sonnet/MAI deployment registration and price-backed production acceptance | Implemented and deployed;22backends/14pools, scoped live acceptance passed | [three-model evidence](../plans/foundry-three-models/evidence.md) |

MAI native metadata and one bounded CRC-valid caBX chunk are supported through a server-owned inspection profile; default Google inspection remains strict. See [final production evidence](../plans/foundry-three-models/production-evidence.md).

Responses estimation matches the validated intake size while preserving bounded work and conservative credit admission; known unestimable requests receive 422 separately from 503 pricing failures. **Implemented and deployed** with estimator boundary/no-egress API regressions and guarded production no-egress acceptance; [incident evidence](../plans/pricing-estimation-503/evidence.md).

## Optional Azure intake and completion observations

| Requirement | Status | Owning implementation and verification |
| --- | --- | --- |
| Bounded Azure capture, scratch leases and Linux child preparation without credentials | Implemented, default-off | `api/azure_intake.py`, `api/azure_intake_context.py`, `api/azure_intake_worker.py`; `test_azure_intake.py`, `test_azure_intake_runtime.py`, Linux fixture |
| Native Azure file-backed forwarding with retry/cancellation ownership and unchanged SSE boundaries | Implemented, default-off | `api/common.py`, `api/routes/openai.py`, `forwarding/`, `routing/`; runtime and Linux regressions |
| Translated Azure validation, estimation and bounded child encoding | Implemented, default-off | Azure adapters and intake worker; `test_azure_intake_translated.py` |
| Bounded redacted asynchronous completion observations and authenticated loss counters | Implemented, default-off | `metrics/completion.py`, `main.py`, admin route; `test_completion_metrics.py`, `test_completion_pipeline.py` |
| Full-runtime maximum/concurrent capacity, actual ingress and provider acceptance | Planned per environment | [Maintenance gates](../operations/production-deployment.md) |
| Destination completeness, alerts, multi-worker aggregation and scaling | Planned per environment | [Completion acceptance](../operations/completion-logs.md) |

The [public release evidence](../plans/public-runtime-release/evidence.md) records local candidate verification. Configuration ceilings and local mocks do not establish Azure deployment behavior.


## Accounting currency traceability (Implemented locally)

| Requirement | Owning boundary | Verification |
| --- | --- | --- |
| One explicit USD/CAD denomination with compatible pricing and neutral monetary configuration; legacy USD compatibility | `config/`, `currency.py` | `tests/unit/test_accounting_currency.py`, existing configuration tests |
| Versioned CAD balance/reservation/intent amounts; reject legacy or currency-mismatched state and preserve USD schema | `state/table.py`, `credit.py`, `main.py` | CAD admission, recovery, restart, shared concurrency and intent replay tests; existing state tests |
| CAD-labelled admin, Prometheus/OTLP, structured logs and completion schema without changing identifiers or token usage | `api/routes/admin.py`, `metrics/`, `logging/` | CAD diagnostics, stream settlement and telemetry tests; existing metrics tests |
| Currency-bound billing ceilings and policy fingerprints; same-currency CAD without FX | `reconciliation/` | CAD reconciliation regression and existing USD/CAD billing evidence tests |

Context/cache-write tariff accuracy, deployment acceptance, live model inference and multi-worker provider accounting remain unverified.


## Priced Azure service-tier traceability (Implemented locally)

| Requirement | Owning boundary | Verification |
| --- | --- | --- |
| Opt-in canonical Azure-only model tier policy, supported literals and no other-provider effect | `config/`, `service_tiers.py` | `tests/unit/test_azure_service_tiers.py` policy validation and legacy-provider tests |
| Copy-only omitted/auto normalization, explicit priority preservation and pre-admission rejection across aliases/failover | `api/routes/openai.py`, `routing/`, `forwarding/`, `service_tiers.py` | Actual API/wire, rejection, failover and direct-forward tests |
| Frozen tier policy in native/translated isolated intake | `api/azure_intake.py`, `api/azure_intake_worker.py` | Native/translated preparation, encoding and source-byte-preservation tests |
| Full-reservation settlement for missing/unpriced returned tiers, latched raw SSE uncertainty and no cache discount in composite configuration | `credit.py`, `api/common.py`, `forwarding/` | Nonstreaming/SSE, both stores, multi-attempt prepared reserves and clean-EOF/cancellation/malformed/discarded-evidence tests |

Tests establish local policy and accounting behavior. Billing component-count
premises, export/derived pricing accuracy, live provider tiers and production
configuration/reset acceptance remain separate gates.
