# Configuration

## Status: Implemented; deployment capacity and provider compatibility require acceptance

Configuration is externalized through validated environment variables and dotenv values. Secrets must come from environment variables, Azure Container Apps secrets, or managed identity where supported. They must never be committed to source, Git history, images, logs, or diagnostic responses. Retry/cooldown/failover settings are runtime behavior, and Phase 04 local credit estimation settings are runtime-enforced.

Text pricing in `FOUNDRY_PRICING_JSON` accepts optional `cached_input_per_million`, per million
tokens in the selected accounting currency (USD by default), alongside ordinary `input_per_million` and `output_per_million`. The cached rate must be
finite, nonnegative, nonboolean and no greater than the ordinary input rate. Use exact-provider
pricing evidence; no default discount is inferred. Settlement discounts only a valid explicit
cached subset in Responses `input_tokens_details.cached_tokens` or compatible
`prompt_tokens_details.cached_tokens`, with matching explicit input totals. Missing, malformed
or conflicting cache details retains the ordinary input rate. Admission still prices all input
at the ordinary rate until the provider reports actual cache usage. Public usage stays unchanged.

## Backend and Model Pools

The configuration must support an arbitrary number of backends and an independent backend pool per model. A backend should identify subscription, project, region, endpoint, and deployment even if the first release uses only two subscriptions. Forwarding-capable backends require a deployment identifier.

`provider: openai_compatible` is **Implemented with mocked verification** for configured
Chat Completions/embedding upstreams. Supply the exact HTTPS API root in `endpoint`
(for example `https://compatible.example.test/v1`), an external `credential`, and the
physical model ID in `deployment`; namespaced body values such as `organization/model`
are allowed up to 512 UTF-8 bytes. Responses appends `/chat/completions`, and explicitly
declared embeddings appends `/embeddings`. No Azure/Google suffix or API-version query is
added. Encoded/dot/duplicate path segments, operation URLs, userinfo, queries and fragments
are rejected. Default operations are `["responses"]`; use `supported_operations` for
embeddings. Native surface and Google feature profiles are invalid for this provider.

The fixed dialect sends `max_completion_tokens` and `stream_options.include_usage`.
Text-only histories allow at most 128 messages, 128 text parts per message and 256 KiB
aggregate text including instructions. Tools, structured-output profiles, media, stored
continuation and provider state are rejected before admission. Assistant messages
and stream deltas may carry explicit-null `reasoning` (dropped on translation);
content-bearing `reasoning` and other unknown fields fail closed with sanitized
errors and a redacted debug trace. Configure quota groups,
credit metering and model prices independently; exact upstream/model live compatibility
remains unverified. See [provider contract](../plans/openai-compatible-provider/index.md).

`provider: openrouter` is **Implemented with mocked verification** for the same fixed
Chat Completions/embedding dialect against the exact HTTPS API root (for example
`https://openrouter.ai/api/v1`). Namespaced body values such as `organization/model`
are allowed up to 512 UTF-8 bytes. OpenRouter-only caller fields (provider
preferences, model lists, routes, plugins) and attribution headers are never accepted
or forwarded; the router selects the configured backend deterministically. Live
upstream/model compatibility remains unverified.

`provider: opencode_zen` is **Implemented with mocked verification** for Zen's
Responses-model rows as a native Responses pass-through upstream. Supply the exact
HTTPS API root (for example `https://opencode.ai/zen/v1`); Responses appends
`/responses` with server-owned Bearer authentication and model-only substitution.
No Chat dialect is sent. Requests are validated against a bounded stateless-text
allow-list (string/history input, instructions, metadata, generation parameters,
false-only `store`/`background`); tools, structured output, media, stored
continuation, provider state and foreign wire fields are rejected before
quota/credit admission. Embeddings is not offered. Selecting Zen declares
operator-verified Responses-model compatibility; the router does not consult the
upstream catalog. Zen `/messages`, Google-model and `systemone` wires are out of
scope. See [Zen/OpenRouter contract](../plans/opencode-zen-openrouter/index.md).

`provider: opencode_google` is **Implemented with mocked verification** for
OpenCode's native Google text-model wire. Set `api_surface: native`, the exact
HTTPS API root (for example `https://opencode.ai/inference/v1`), an external
credential, and a safe physical model segment in `deployment`. Transport appends
`/models/{deployment}:generateContent`, or `:streamGenerateContent?alt=sse` for
streaming, with server-owned Bearer authentication. It adds no Google `/v1beta`
suffix or body `model`. Raw model/operation paths, encoded/dot/duplicate segments,
queries, fragments and userinfo are rejected.

The backend requires metered credit, Responses-only operations and an exact
text-only `google_features` profile containing `native_thinking_level: low`
(or `minimal` for an operator-verified compatible model) and
`thought_token_pricing: true`. Other profile values keep defaults. Tools, media,
structured output and continuation remain disabled. The existing native adapter
includes thought tokens in output usage/cost and drops ordinary text signatures.
Argon uses `low`; Flash/Argon streaming and Sonnet nonstream passed bounded
staging/production acceptance and are deployed on ca7 (Grok/Muse excluded, see
the [streaming resolution records](../plans/opencode-gemini-streaming/evidence.md)).
OpenCode native Google does not use Google's free-tier retry policy.
See the [Argon plan and evidence](../plans/opencode-gemini-argon/index.md).

```yaml
backends:
  sub_a:
    endpoint: ${FOUNDRY_A_ENDPOINT}
    credential: ${FOUNDRY_A_CREDENTIAL}
models:
  gpt-5.4:
    backends:
      sub_a: {weight: 1}
```

The initial logical model set is `gpt-5.6-luna`, `gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`, `gpt-5.3-codex`, `gpt-5.2-chat`, and `text-embedding-3-large`.

## Logical Model Aliases (Implemented with mocked verification)

`FOUNDRY_MODEL_ALIASES_JSON` is an optional object mapping explicit client-facing alias
names to canonical model IDs (for example `{"codex-auto-review": "gpt-6.1-sol"}`).
It defaults to `{}` and creates no new capacity, pools, prices, or resources.
Resolution is exact, case-sensitive, and one-hop before provider and deployment
selection; alias chains, wildcards, fuzzy matching, and unknown-model fallback are
rejected. Alias keys must not collide with canonical IDs, targets must exist in
`FOUNDRY_MODELS_JSON`, and pricing must be keyed by canonical targets (alias price
overrides are rejected). Upstream JSON bodies and SSE bytes are preserved, including
the provider's reported `model`; an accepted alias therefore does not imply
equivalence to a specialized provider reviewer. Roll out or roll back by changing the
validated configuration through the normal drain/restart procedure; in-flight requests
settle against their captured canonical target. Bicep exposes optional nonsecret
`modelAliases` (default `{}`) through root/typed/container wiring into
`FOUNDRY_MODEL_ALIASES_JSON`.

## Shared Resource Credit (Implemented)

Set `credit_group` on each deployment backend belonging to the same resource credit account.
Omitted or null membership defaults to the backend ID. Any number of deployments and model pools
can share an account; the intended production topology is twelve deployment backends in six model
pools with two credit groups. Health remains backend-owned and provider quota remains `quota_group`-owned.

The existing `FOUNDRY_BACKEND_CYCLE_START_DAY_JSON`,
`FOUNDRY_BACKEND_CYCLE_ALLOWANCE_USD_JSON`,
`FOUNDRY_BACKEND_INITIAL_ESTIMATED_REMAINING_USD_JSON` and
`FOUNDRY_RECONCILIATION_OVERRIDES_USD_JSON` names remain compatible. Their keys must be canonical
credit-group IDs. Provide each account's cycle and estimates once; duplicated backend entries are
rejected. Group IDs reject blank values, surrounding whitespace, Table-forbidden/control characters
and UTF-16 encodings exceeding 1,024 bytes. A group cannot overlap a backend alias mapped elsewhere
or combine metered and non-metered backends. Missing values fail readiness and credit admission.

See [migration and operations](../operations/shared-resource-credit.md) before regrouping existing state.
Incomplete Table group initialization/config merge raises a typed failure and blocks routing;
failed Settings are not cached and can be retried unchanged after storage recovery.

### Per-Credit-Group Reserve Overrides (Implemented)

`FOUNDRY_CREDIT_GROUP_RESERVES_JSON` is an optional object mapping canonical metered
credit-group IDs to `{min_credit_reserve_usd, min_credit_reserve_percent}` pairs
(for example `{"zen-production": {"min_credit_reserve_usd": 0.05, "min_credit_reserve_percent": 5.0}}`).
It defaults to `{}`. Groups absent from the map inherit the app-wide
`FOUNDRY_MIN_CREDIT_RESERVE_USD` / `FOUNDRY_MIN_CREDIT_RESERVE_PERCENT` settings;
there is no partial inheritance — an override must contain exactly both fields.
The effective reserve formula is unchanged:
`max(flat reserve, cycle allowance * percent / 100)`, applied per group balance.

Keys must be canonical metered credit groups: unknown groups and overrides for
non-metered groups fail startup. Numeric zero is a valid override and never falls
through to inheritance. Malformed input, duplicate keys, unknown fields,
non-numeric values, non-finite or negative numbers, and percentages above 100 are
rejected with sanitized errors. `/admin/status` exposes each group's effective
pair and whether it is `inherited` or `overridden`, so mixed policies are
verifiable without relying on readiness alone. Bicep exposes optional nonsecret
`creditGroupReserves` (default `{}`) through root/typed/container wiring.

## Google AI Studio Keys

Each Google AI Studio API key is configured as a separate backend with
`provider: "google_ai_studio"`, the compatibility endpoint, its Gemini model name, and its own
credential. Set `quota_group` to the Google Cloud project ID when multiple keys belong to one
project; those keys share RPM, input-TPM, RPD accounting, and cooldown state. When omitted, the
backend ID is used as the group. Only distinct projects add independent project quota.

`FOUNDRY_QUOTA_GROUP_RATE_LIMITS_JSON` maps configured quota-group IDs to active limits. Obtain
the values for each model and tier from the [AI Studio Rate Limits page](https://aistudio.google.com/rate-limit);
there is no universal limit triplet, and the values below are illustrative only:

```json
{"project-a": {"rpm": 15, "tpm": 1000000, "rpd": 1500}}
```

Groups with no configured limits are not tracked by the rate-limit store. Configured groups must
be declared by at least one backend. RPM and input TPM use a monotonic trailing-60-second window;
RPD resets at midnight Pacific Time with daylight-saving rules.

Set `credit_metered: false` on free-tier backends to opt out of dollar-credit assessment. A model
pool must be homogeneous: it cannot mix metered and non-metered backends because pricing and cost
are configured per logical model. An all-non-metered model always receives zero pricing,
regardless of any pricing entry. Metered pools still require explicit pricing and complete
per-credit-group configuration for readiness.

Each backend declares the operations it serves via `supported_operations`. Azure backends default
to `["responses", "embeddings"]`; Google backends default to `["responses"]` and must explicitly
declare `["embeddings"]` to serve embeddings (existing Google embeddings configurations must add
the declaration; there is no automatic model discovery). Empty, duplicated, or unknown operations
are rejected at config load.

Synthetic environment-loaded examples (placeholders only; never real keys, endpoints, or model IDs
beyond the documented compat root):

```bash
FOUNDRY_BACKENDS_JSON='{
  "gemini-text-a": {
    "provider": "google_ai_studio",
    "endpoint": "https://generativelanguage.googleapis.com",
    "credential": "${GEMINI_TEXT_A_KEY}",
    "deployment": "gemini-2.5-flash",
    "quota_group": "text-project",
    "credit_metered": false,
    "supported_operations": ["responses"]
  },
  "gemini-emb-a": {
    "provider": "google_ai_studio",
    "endpoint": "https://generativelanguage.googleapis.com",
    "credential": "${GEMINI_EMB_A_KEY}",
    "deployment": "gemini-embedding-001",
    "quota_group": "emb-project",
    "credit_metered": false,
    "supported_operations": ["embeddings"]
  }
}'
FOUNDRY_MODELS_JSON='{
  "gemini-text": {"backends": {"gemini-text-a": 1.0}},
  "gemini-embeddings": {"backends": {"gemini-emb-a": 1.0}}
}'
FOUNDRY_QUOTA_GROUP_RATE_LIMITS_JSON='{"text-project": {"rpm": 15, "tpm": 1000000, "rpd": 1500}}'
```

Paid (metered) Google pools keep `credit_metered: true` with explicit pricing and complete
per-credit-group cycle configuration; free-tier pools use `credit_metered: false` with zero
pricing. Non-metered opt-out affects dollar credit only; it never bypasses quota admission.
Paid balances and prices remain local operator estimates with no Google billing synchronization.

## Core Settings

The implementation validates client authentication, reconciliation interval, minimum credit reserve in dollars and percent, retry attempts and maximum delay, logging level, pricing, per-backend cycle start day, backend API version, and whether protected backends may be emergency fallbacks. It also validates optional per-backend local estimate and reconciliation inputs:

- `FOUNDRY_BACKEND_CYCLE_ALLOWANCE_USD_JSON`
- `FOUNDRY_BACKEND_INITIAL_ESTIMATED_REMAINING_USD_JSON`
- `FOUNDRY_RECONCILIATION_OVERRIDES_USD_JSON` (optional mock/adapter input for authoritative remaining values)

It also validates two request-intake and reservation-lifecycle bounds introduced in Phase 08:

- `FOUNDRY_MAX_REQUEST_BODY_BYTES` (default 2,097,152 bytes / 2 MiB): maximum accepted request body size, enforced before JSON parsing for `/openai/v1/responses` and `/openai/v1/embeddings`. Responses text/tool cost estimation uses this validated intake bound (at least the legacy 2,000,000-character bound), preserving depth checks. Compact UTF-8 feature serialization has a bounded normalization allowance and charges all serialized bytes. Embeddings and media-output profiles retain their existing estimation limits.
- `FOUNDRY_RESERVATION_MAX_AGE_SECONDS` (default 900 seconds): maximum reservation age before conservative settlement. Valid retained settlement intent wins; otherwise the full reserved estimate is charged, including legacy/pre-egress rows. Confirmed explicit releases charge zero.

The optional distributed state backend is `memory` by default. When `FOUNDRY_STATE_BACKEND=table`, configure `FOUNDRY_TABLE_ENDPOINT`, `FOUNDRY_TABLE_HEALTH_NAME`, and `FOUNDRY_TABLE_CREDIT_NAME`; the endpoint must be HTTPS and contain no credential or query string. `FOUNDRY_TABLE_REQUEST_TIMEOUT_SECONDS` bounds Table SDK connect/read timeouts. `FOUNDRY_RATE_LIMIT_REPLICA_SHARE` is set by Bicep from `maxReplicas` and divides configured provider quota limits per replica; readiness names any group/dimension whose effective share is zero. Storage fields are used when either credit/health or quota selects Table. Table-mode wiring and tests are implemented, but a two-replica Azure deployment and production cut-over remain unverified.

`GET /health/ready` reports whether every unique routable metered credit group has complete credit configuration and every configured model has pricing, surfacing incomplete configuration without failing config load outright. Non-metered backends are excluded only from dollar-credit completeness checks. Table probes require one balance row per routable metered group and still check health-table reachability for non-metered topology.

Pricing values and local credit balances are estimates; zero is valid for an uncharged dimension. Missing local credit estimates make a backend ineligible for credit-aware routing rather than defaulting to unlimited capacity. Reconciliation is Partially implemented through a periodic background loop that can apply externally supplied remaining-credit snapshots while preserving local fail-safe behavior.

## Authoritative Data

Keep these sources separate:

- Authoritative configuration.
- Authoritative Azure usage and cost data.
- Locally estimated usage and cost.
- Ephemeral health, cooldown, and inflight reservation state.

Local estimates must be labeled as estimates and must never be presented as exact balances.

## Opt-in Google tool, structured text and image profiles

`google_features` is a validated per-backend profile, defaulting to no enabled features.
Features: `function_tools`, `parallel_calls`, `json_object`, `json_schema`, `inline_images`.
Every multi-feature request must match an explicit `combinations` entry; individual support
never enables combinations. Tools require `continuation_policy: "unsigned"`. Signed
profiles are rejected at startup. Images require `image_input_tokens >= 258`,
`image_token_pricing: true`, and a Google-only logical pool. These declarations require actual
operator/model evidence before enablement; names do not infer support.

See [profile example and resource bounds](../operations/google-features.md).
`FOUNDRY_INTAKE_TIMEOUT_SECONDS` defaults to 30 (range 0.1–120), starting before Responses
and embeddings body intake. Remaining intake time bounds admission; Google delivery is bounded
by the tighter of remaining intake time and the original reservation deadline without reset.
Azure execution uses the reservation deadline only and is never truncated by body intake.
Body parsing rejects duplicate keys, nonfinite values and excessive depth/work. The default
request cap remains 2 MiB. Malformed `input` shapes fail with controlled validation errors.
Inspector child cleanup is bounded: a stalled reap transfers its single wait task to explicit
orphan tracking (never a second waiter) and releases capacity promptly. Tracking clears only
after successful, confirmed reaping (exit observed); failed or cancelled waits stay retained
against the admission limit with a warning diagnostic. New inspections are rejected when eight
killed-but-unreaped children are tracked per inspector pool. Already admitted inspections can
still transfer their children, temporarily exceeding that threshold; rejection continues until
reaping catches up, without suppressing request cancellation.

Google backends may explicitly select `api_surface: "native"` (Partially implemented local code;
review gates in progress). Default `openai_compat` preserves existing routing. Native requires
`supported_operations: ["responses"]`, service root and a profile affirming
`native_thinking_disabled: true`; no automatic surface switch or native embeddings route exists.
See [native contract/gates](../plans/google-ai-studio-tools-multimodal/native-pdf/index.md).

PDF profiles are **Implemented locally**, with independent review/resource/client gates passed; exact-model live validation remains pending. Default-off
`inline_pdfs` requires native transport and Google-native-only pools, `pdf_token_pricing: true`,
`pdf_input_tokens_per_page >= 258` and `pdf_native_text_tokens_per_page >= 65536` affirmed for the
exact model. Bounds: `max_pdfs`<=4, `max_pdf_bytes`<=65536, `max_total_pdf_bytes`<=131072,
`max_pdf_pages`<=4. Estimates reserve the full configured visual/text page ceiling and document
byte ceiling for every document. Worker readiness requires Linux, pinned pypdf and a successful
bounded isolated self-test. Do not enable pending profiles before their remaining gates pass.

Optional `FOUNDRY_GOOGLE_STATE_KEYS_JSON` is **Partially implemented** for the signed-continuation
increment. It contains secret canonical32byte caller-scope and1–3distinct Fernet keys, active key
ID, configuration generation and bounded TTL. Parsing rejects duplicate keys, invalid IDs, key
reuse and oversized configuration; keys are excluded from settings serialization. Successful
authentication derives a nonpublic caller binding under that scope key. This setting enables
no signed capability: profiles remain disabled until history/routing/native/client gates pass.
See [signed design/evidence](../plans/google-ai-studio-tools-multimodal/signed-continuation/evidence.md).

Finite WAV `inline_audio` is **Partially implemented**, default-off pending
[audio gates](../plans/google-ai-studio-tools-multimodal/audio-input/evidence.md). It requires
native Google-only pools, `audio_input_tokens_per_second` (32–10000), `audio_token_pricing: true`
and `audio_tpm_tokens: true`. Each file reserves configured seconds × rate + 64 input tokens;
pools use the maximum enabled backend bound. Free-tier zero-price still consumes input TPM.
Bounds: `max_audio_files`<=2, `max_audio_bytes`<=320044, `max_total_audio_bytes`<=640088,
`max_audio_seconds`<=10 and `max_total_audio_seconds`<=20. Exact model pricing and provider TPM
semantics must be verified before opt-in; operator declaration alone is not live evidence.

Finite AVI `inline_video` is **Partially implemented**, default-off; native Google-only pool,
`video_input_tokens_per_frame`>=258 (operator-affirmed ceiling), `video_token_pricing: true`,
`video_tpm_tokens: true`. Each clip reserves maxframes×rate+maxbytes+64; largest enabled backend
bound applies to the pool. Bounds: max_video_files2, max_video_bytes65536, max_total_video_bytes
131072, max_video_frames4, max_total_video_frames8, max_video_pixels4096. Fixed1fps determines
duration from frames; it does not establish model token counting. Exact combinations explicit.
See [video evidence](../plans/google-ai-studio-tools-multimodal/video-input/evidence.md).

Generated image `image_output` is **Partially implemented and startup gated**. Its finite
profile requires `generated_output_tokens_bound` (2048–32768),
`image_output_price_ceiling_usd`, `image_output_input_token_pricing`,
`image_output_quota_via_rpm`, `image_output_input_tpm_tokens`, `image_output_ipm` and
`native_thinking_disabled`. Only native Google pools with identical output profiles and
explicit project quota groups are eligible; RPM must not exceed IPM and input TPM is required.
Emergency fallback is incompatible. Separate `PricingConfig.image_output_per_image` must match
the declared ceiling; non-metered pools require zero image price. Every billable outcome retains
the full conservative input/output/image reserve. These estimates are not provider balances.
Settings rejects this feature until the remaining gates in
[generated image evidence](../plans/google-ai-studio-tools-multimodal/generated-image/evidence.md)
are cleared; adding profile fields does not enable it.

The gated generated-image implementation reserves both output capacity units for every request
in an `inline_images` output pool, including auto text-only requests. Such pools admit one
request at a time; output-only pools may admit two one-unit requests. Both share the same global
nonqueued capacity. This policy follows exact combined-cap resource measurements and does not
change project quotas, token bounds or full-reserve settlement.

Generated audio `audio_output` is **Partially implemented and startup gated**. The audio-only
native profile requires `generated_output_tokens_bound` (2048–32768), `audio_output_voices`,
`audio_output_thinking_policy` (`omit` or `disable_zero`) and explicit
`audio_output_thinking_affirmed`. Required price/quota fields are
`audio_output_price_ceiling_usd_per_second`, `audio_output_input_token_pricing`,
`audio_output_quota_via_rpm`, `audio_output_input_tpm_tokens` and `audio_output_rpm`.
Identical native profiles across a pool and explicit shared project groups are required;
project RPM cannot exceed the audio ceiling, input TPM must be configured, and emergency
fallback is incompatible. Separate `PricingConfig.audio_output_per_second` must match the
ceiling; non-metered audio pools require zero price. Every billable outcome retains the full
input/server TOTAL token allowance plus10seconds of audio cost; known usage updates input TPM
and public usage without generic output repricing. Settings rejects `audio_output` until
[remaining gates](../plans/google-ai-studio-tools-multimodal/generated-audio/evidence.md) pass.

## Shared quota configuration

**Implemented** locally with mocked API and real Azurite verification. Default
`FOUNDRY_RATE_LIMIT_BACKEND=memory` retains process-local replica shares. Opt-in `table`
uses identity-only `FOUNDRY_TABLE_ENDPOINT` and a separate `FOUNDRY_TABLE_QUOTA_NAME`
(default `routerquota`), independently of credit/health `FOUNDRY_STATE_BACKEND`.
Every backend quota group needs nonempty configured limits; shared Table limits are full
project/group limits and are not divided by `FOUNDRY_RATE_LIMIT_REPLICA_SHARE`.
Table quota reservation age must be positive and ≤3,600 seconds (default 900).

The store has a conservative 70-second minute window and blocks admissions in the
five-second interval on either side of Pacific midnight. Participating hosts must be
UTC-synchronized within five seconds; deployment clock and real provider admission remain
rollout gates. One atomic state row holds at most 256 retained attempts and 48 KiB of
serialized UTF-16 storage bytes per group; capacity fails closed. Each dispatched attempt,
including failover, consumes quota independently of monetary credit.
See the [shared quota plan](../plans/distributed-quota-accounting/index.md) for lifecycle,
policy fingerprints and drained rollout requirements. No production settings changed.

## Opt-in central metrics

**Implemented** locally. `FOUNDRY_TELEMETRY_ENABLED=true` enables cumulative OTLP metrics
alongside authenticated local Prometheus output. Supply an exact HTTPS
`FOUNDRY_TELEMETRY_ENDPOINT` ending `/v1/metrics`, optional secret
`FOUNDRY_TELEMETRY_AUTHORIZATION`, and `FOUNDRY_TELEMETRY_SERVICE_NAME`. Optional
`FOUNDRY_TELEMETRY_REPLICA_ID` and `FOUNDRY_TELEMETRY_REVISION_ID` identify topology;
each worker generates its own process-lifetime instance ID. No collector is provisioned.

Interval defaults to 15 seconds (5–60); timeout defaults to 3 seconds (1–10).
`FOUNDRY_TELEMETRY_SERIES_BUDGET` defaults to 2,048 (maximum 16,384); startup rejects
insufficient baseline capacity. Additional status combinations consume the same bounded
budget and are dropped at capacity, with safe local diagnostics. Request bodies, outputs,
credentials and request IDs never enter exported metrics. SDK-disable environment settings
fail enabled startup explicitly. Install the `telemetry` extra; the Docker image includes it.


## Azure Cost Management ceilings (Implemented locally)

`FOUNDRY_RECONCILIATION_PROVIDER=azure_cost_management` opts into public Azure cost
queries; default `static` retains existing explicit replacement overrides. Configure
`FOUNDRY_COST_MANAGEMENT_GROUPS_JSON` as an object whose canonical metered credit-group
keys map to `{"scope": "<subscription-or-resource-group-ARM-path>",
"resource_ids": ["<Cognitive-Services-account-ARM-path>"]}`. Supply actual identifiers
externally, explicit cycle allowances/start days, and no static reconciliation overrides.
Every resource belongs to one account and must lie within its query scope. Resource-group
names support documented Unicode letters/numbers and `_-.()` with bounded segments.

Set `FOUNDRY_COST_MANAGEMENT_SUBSCRIPTION_CURRENCIES_JSON` to a subscription UUID mapping,
for example `{"00000000-0000-0000-0000-000000000000":"CAD"}`. Supported currencies are
`USD` and `CAD`; unmapped subscriptions default to USD. Keys must belong to configured cost
scopes. Duplicate normalized keys, unused subscriptions and other currencies fail validation.
Every billing row must match its subscription's configured currency. Allowances, prices,
reservations and remaining estimates remain USD.

CAD refreshes fetch one Bank of Canada FXUSDCAD daily average (CAD per USD) and divide the
cycle-to-date CAD cost by that rate. The latest published Toronto-date observation must be
at most four calendar days old. This is a local operational estimate, not Azure's billed
exchange rate. Converted costs round upward and ceilings downward; currency changes invalidate
previously fetched ceilings. USD-only refreshes make no public exchange-rate request.
See the [currency contract](../plans/azure-cost-currency/index.md).

The background provider uses managed identity in Container Apps and the developer identity
chain locally, with public ARM read access supplied by the operator. Refreshes are bounded
to 30 seconds, 64 groups, 32 resources/group, 10 pages/group, 10,000 rows/group and 1 MiB/page;
JSON depth is bounded to 16. Invalid/empty/partial/currency-mismatched responses preserve
local estimates. No request-path billing I/O, automatic RBAC grants or infrastructure changes.
See the [contract and evidence](../plans/azure-cost-reconciliation/index.md). Azure live
acceptance remains unverified.

## Per-pool streaming policy

Each `FOUNDRY_MODELS_JSON` pool accepts `streaming_enabled` (strict boolean,default`true`). Set it to`false` for nonstream-only Responses pools. Aliases inherit the resolved pool policy. A stream request is rejected before provider preparation or quota/credit admission; other pools retain their own policy. Admin model diagnostics reports the effective flag. Example: `{"logical":{"backends":{"backend":1.0},"streaming_enabled":false}}`.

## OpenCode Anthropic text models

`provider: opencode_anthropic` is **Implemented with mocked verification** for
non-streaming text Responses translated into Anthropic Messages. Configure an
exact HTTPS API root such as `https://opencode.ai/inference/v1`, a safe physical
model segment, external credential and metered credit. Transport appends
`/messages`, sets server-owned Bearer authentication and `anthropic-version:
2023-06-01`, and strips caller version/beta/auth headers. Raw operation paths,
unsafe roots and native/Google feature profiles are rejected. Default operations
are Responses only.

The bounded text adapter maps instructions/system/developer history into system
blocks and user/assistant text into Messages content. Streaming, tools, schemas,
media, thinking, cache controls and stored continuation reject before admission.
Set the Sonnet pool `streaming_enabled:false` for the public policy; the adapter
also rejects streaming when a pool mistakenly enables it. Usage includes actual
input, cache creation and cache read tokens; malformed output preserves known
usage for conservative settlement. The planned Sonnet input estimate4USD/M
covers up to twice ordinary2USD/M cache-write cost; output estimate10USD/M.
These are deliberately conservative local estimates, not measured provider bills.
See [five-model rollout](../plans/opencode-zen-five-models/index.md).

Native Google text responses accept bounded, documented `modelStatus` metadata
(`modelStage`, `message`, `retirementTime`). The adapter validates it in both
nonstream and stream envelopes, then omits it from public responses and state.
Unknown envelope or metadata fields continue to reject. See the
[native metadata amendment](../plans/opencode-zen-five-models/native-metadata-amendment.md).

Native text responses also accept bounded, valid RFC3339 `createTime` metadata
from the documented Vertex native response envelope. Creation timestamps are
validated and omitted from public output/state. See the
[Vertex timestamp amendment](../plans/opencode-zen-five-models/vertex-time-amendment.md).

OpenCode Anthropic Responses accept only absent/null `container`, `diagnostics`
and `stop_details` metadata, and absent/null/empty-list text `citations`. These
forms are omitted from public output. Non-null state, active citations and
unknown fields remain unsupported; cache-inclusive usage is retained for
settlement if conversion rejects. See the
[nullable metadata amendment](../plans/opencode-zen-five-models/anthropic-nullable-amendment.md).


## Additional Foundry protocol providers (Implemented and deployed)

`azure_anthropic` requires a metered resource-root endpoint, a safe deployment
segment and Responses-only operations. Its pools must set streaming_enabled=false.
It translates bounded text Responses into Anthropic Messages and counts ordinary,
cache-creation and cache-read input tokens together at the configured input
ceiling. It does not enable tools, media, streaming or automatic cached discounts.
The backend injects both server-owned x-api-key and api-key plus anthropic-version;
inbound authentication and version/beta overrides are discarded.

`azure_mai` requires an image-only pool with streaming_enabled=false and unsigned
continuation. Configure input/output token rates as zero, no cached-input rate,
and a strictly positive image_output_per_image estimate for the entire
bounded generation (including prompt billing). This is an operator estimate,
not a claim that Azure bills per image: MAI retail meters can bill text/image
tokens while its provider usage has not been established as billable token usage. Verified rates or an explicitly approved operator estimate are
required before production activation; an operator estimate is not a proven
Azure billing ceiling. All candidates in such a pool must use
azure_mai; existing credit account and credential sharing remain supported.

MAI requests use Responses with a string input (at most 64KiB), store=false,
stream=false, and exactly one tool:
`{"type":"image_generation","output_format":"png","size":"1024x1024"}`.
History, instructions, edits, output-token limits, web grounding and aspect-ratio
controls are rejected. The router sends fixed dimensions and the deployment
model to /mai/v1/images/generations and returns one image_generation_call with
usage=null. Bounded PNG inspection and delivery require Linux; Google image
startup gates remain unchanged. See [implementation and live gates](../plans/foundry-three-models/evidence.md).

MAI native envelope metadata is ignored; provider usage is not interpreted as
billable tokens. MAI alone selects a server-owned PNG inspection profile that
preserves one CRC-valid, nonempty `caBX` provenance chunk up to 64 KiB between
IHDR and IDAT. Embedded provenance is opaque and its authenticity is unverified.
The 1 MiB image, 1024 RGB/RGBA raster, chunk and expansion bounds remain. Other
ancillary chunks fail; the default Google inspection profile rejects `caBX`.

## Optional Azure intake budgets

Status: Implemented locally and disabled by default. Raising the request limit requires measured full-runtime capacity and deployment acceptance.

| Environment variable | Default and validation |
| --- | --- |
| `FOUNDRY_AZURE_INTAKE_ENABLED` | `false`; enables bounded capture and isolated preparation |
| `FOUNDRY_AZURE_MAX_REQUEST_BODY_BYTES` | Unset inherits `FOUNDRY_MAX_REQUEST_BODY_BYTES`; integer from 1,024 through 1,073,741,824 |
| `FOUNDRY_AZURE_INTAKE_TIMEOUT_SECONDS` | Unset inherits ordinary intake timeout; finite 0.1 through 120 seconds |
| `FOUNDRY_AZURE_INTAKE_CHILD_WALL_TIMEOUT_SECONDS` | 30 seconds; finite 0.1 through 120 seconds |
| `FOUNDRY_AZURE_INTAKE_CHILD_ADDRESS_SPACE_BYTES` | Unset; explicit calibrated integer budget required when Azure input bound exceeds the ordinary bound; 67,108,864 through 68,719,476,736 |
| `FOUNDRY_AZURE_INTAKE_SCRATCH_BYTES` | 2,415,919,104; integer from 1,024 through that ceiling, at least twice the effective Azure input bound |
| `FOUNDRY_COMPLETION_LOGS_ENABLED` | `false`; independent bounded console completion sink |

Byte budgets reject booleans and noninteger values. Input and prepared output are covered by scratch reservations. Linux address-space limits, JSON/Base64/Unicode expansion, concurrent preparation and stream ownership all affect actual capacity. The 1 GiB wire ceiling does not establish that a configured worker can accept that size. Keep ordinary provider limits independent. Completion console observations do not require enabling OTLP; see [completion logs](../operations/completion-logs.md).


For prerequisites, cleanup ownership and activation gates, see [Azure intake operations](../operations/azure-intake.md).


## Accounting currency (Implemented locally)

`FOUNDRY_ACCOUNTING_CURRENCY` selects one denomination for all model prices, credit
balances, reserves, reservations and reconciliation in an instance: `USD` (default)
or `CAD`. This is a denomination contract, not an automatic currency conversion.
For CAD, each pricing entry must explicitly contain `"currency":"CAD"`. A missing
pricing currency means USD for backward compatibility; mismatched entries fail validation.

CAD requires explicit neutral settings:

| Setting | Meaning |
| --- | --- |
| `FOUNDRY_MIN_CREDIT_RESERVE_AMOUNT` | Nonnegative reserve floor in the selected currency |
| `FOUNDRY_BACKEND_CYCLE_ALLOWANCE_AMOUNT_JSON` | Canonical credit-group cycle allowances |
| `FOUNDRY_BACKEND_INITIAL_ESTIMATED_REMAINING_AMOUNT_JSON` | Canonical group starting estimates |
| `FOUNDRY_RECONCILIATION_OVERRIDES_AMOUNT_JSON` | Optional replacement estimates, default empty |

USD continues to support the existing USD-named settings. Supplying a legacy
USD value with its neutral replacement is rejected. In CAD mode, explicitly
supplied USD settings are rejected even if their numeric values happen to agree.
Internal defaults do not count as supplied settings. Per-group reserve overrides
use `min_credit_reserve_amount` and `min_credit_reserve_percent` in CAD mode;
USD retains `min_credit_reserve_usd` and the percentage field.

CAD Table state uses schema version 2, explicit `currency: CAD`, and monetary
fields with `_amount` rather than `_usd`. Balance, reservation and settlement
intent reads reject legacy, malformed and incompatible currency records. USD
retains the legacy schema and rejects CAD records. An in-memory credit store is
also bound to its first configured currency and cannot reinterpret its balances
when settings change. Switching denomination requires a separately reviewed
migration into isolated state; setting currency alone does not reset or convert
existing balances.

Admin monetary fields and metrics use `_cad` in CAD mode, with the explicit
accounting currency on admin status. Completion observations use schema version
2 with `currency` and `estimated_cost`; USD retains schema version 1. Azure cost
reconciliation keeps CAD billing amounts unchanged for CAD accounting, and uses
validated dated conversion only across USD/CAD. Policy fingerprints and ceilings
include currency, so old evidence cannot apply to a new denomination.

This currency core does not add context-tier or cache-write tariffs. Pricing
unit validation and tariff coverage remain separate
gates; historical billing exports do not establish current authoritative balances.


## Opt-in Azure service-tier policy (Implemented locally)

A canonical Azure Foundry-only pool can set `azure_service_tiers: ["default"]`
or `["default", "priority"]` in `FOUNDRY_MODELS_JSON`. The policy must contain
`default`, use only these two literals, and contain no duplicates. Other providers
cannot use this Azure policy; pools without it retain existing behavior. Aliases
inherit their canonical pool policy, including streaming and failover.

For configured pools, omitted `service_tier` and explicit `auto` are normalized to
outbound `default` using a request copy. Explicit `default` is accepted. Explicit
`priority` is accepted only when it is included in the pool's priced policy; it
is never silently downgraded by the router. Null, non-string and other values
return HTTP 422 `unsupported_service_tier` before credit admission or egress.
Embeddings do not inherit this Responses service-tier policy. The same frozen
policy is included in isolated Azure intake preparation and encoding.

A returned tier must explicitly match the priced policy to settle at the reported
usage estimate. Missing, null or unexpected tiers retain the full reservation,
including a prepared request's multi-attempt reserve, and emit only a redacted
`service_tier_unverified` reason. Raw Azure SSE settlement requires priced terminal usage and clean upstream EOF.
Keepalive-only, partial, cancelled, truncated, malformed or discarded evidence
retains the full reservation. Uncertainty latches: a later priced event cannot
undo earlier unsupported or unusable evidence. SSE bytes are
preserved and there is no post-output failover. A legitimate downgrade to a
configured `default` tier remains priced.

The proposed billing-export configuration uses one composite input estimate:
maximum ordinary-input price plus maximum cache-write price plus maximum
cached-read price over the included context classes and priced service tiers;
output uses the maximum included output price. It omits `cached_input_per_million`
so reported cached tokens do not discount that composite. No monetary tariff is
hard-coded in the implementation. This assumes each component's billed count is
no greater than the input count; that premise and initial token estimates are
not verified provider bounds. These are conservative estimates under stated
assumptions, not invoice-exact prices or proven billing ceilings. The production
configuration, tariff evidence and rollout remain separately reviewed gates.
