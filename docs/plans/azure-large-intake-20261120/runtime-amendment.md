# Azure payload runtime amendment

Status: **Proposed; independent review required before implementation.**
The author does not review this proposal. Its scope is the original production 413
remediation and vertical resource sizing, as recovered in
[scope-source-clarification.md](scope-source-clarification.md). The proposed 1 GiB
wire limit is engineering headroom for ordinary supported Azure representations,
not a human-selected arbitrary-JSON requirement or a published Azure maximum.
Do not promise every padded or pathological Unicode body fits merely because its
Content-Length is below that number. Preserve the source-backed provider scope
and idle-capability gates in [activities.md](activities.md) and the
[approved research review](../table-production-autoscaling/azure-payload-research-review.md).

This document changes no source, tests, dependencies, resources or live state.
Keep G1/G2 files frozen in the original checkout. Eventual implementation uses
`/Users/achingono/.codex/worktrees/azure-large-intake/foundry-router`, after its
base/current requirements are checked and one writer receives bounded ownership.
Planning/evidence remain in this original plan folder until copied into that
reviewable worktree with the implementation. No custom JSON AST is selected.

## Evidence and selected next experiment

The current/minimal/thread paths completed the existing giant image helper
pipeline but failed readiness. Process-spool passed both existing image cases
under amd64 emulation: 511,999,999/536,870,911 content bytes produced 682,666,830/
715,828,046 wire bytes; cgroup peaks were 2,900,434,944/3,037,683,712 bytes; readiness
maxima 0.134/0.137 seconds, zero failures, child exit/spool cleanup proven. Saved
results are `process-spool-large-511999999-01.json` and
`process-spool-large-536870911-01.json` under the private benchmark result folder.
These are helper and consuming-mock measurements, not native ACA or provider
acceptance. The benchmark's giant ASCII restriction is not runtime eligibility.

Before runtime integration, independently review a narrowly scoped benchmark
extension using the **current strict parser**, current estimator, Azure rewrite
and process/spool lifecycle. No new parser or dependency is needed. The
**immediate architecture discriminator** is small parity smoke, then native
536,870,911-byte image baseline, the same image with literal ordinary Unicode
metadata/instructions, its equivalent escaped-Unicode form, and one 8 MiB
representative text case with a late emoji. Add 32 MiB text only after that smaller
text case passes or a timing/memory question justifies it. Retain model-last
chunking. The benchmark preflight may support these narrowly generated fixtures
by counting their bounded metadata or encoded string chunks; it does not select
runtime parsing/AST behavior or manufacture general eligibility.

The following is the **final runtime acceptance matrix**, completed as the
relevant integration/provider-limit increments become available. Its translated
above-old-cap cases do not block authoring the runtime changes needed to support
them. All native measurements block provider egress and keep generator/observer/
mock outside the measured worker cgroup:

| Case | Purpose |
| --- | --- |
| Both near 512 MB bases, model first/last | Retain the demonstrated raw/Base64/full-wire capacity and strict-under content distinction |
| Same images with 8 KiB ordinary instructions and bounded Unicode metadata | Include accented/CJK text, an emoji near document end, quote/backslash escapes, literal UTF-8 and equivalent JSON Unicode escapes; observe full-source Python string widening |
| Whitespace-rich form of the same ordinary request | Keep measured headroom without asserting an unlimited padding guarantee |
| Multiple images with same near-bound aggregate, ordinary tool/schema data | Verify provider-supported representation, current media-profile/financial semantics and node/work limits |
| Format-valid near 50 MB PDF, URL and file-ID references | Separate PDF sizing; no estimator fetch/decode, no paid giant input |
| 1/8/32 MiB representative text, with late emoji and escape-rich variants | Measure supported native Responses and translated text mechanics; test above inherited Azure adapter caps; exact token/context validity stays upstream-owned |
| Current supported embedding strings/string lists | Estimation/transport parity and mocked provider semantic errors; no new tokenizer or token-array feature |
| Bounded stress outside ordinary representation, including Unicode widening | Demonstrate controlled child resource refusal, no provider reservation/dispatch and no worker OOM; this is a resource-failure test, not an idle required-format pass |

Require peak whole-worker cgroup memory at most 70% of 8 GiB, no OOM, zero readiness
failures/max at most 2 seconds, exact bytes/semantic JSON and estimator parity,
child/actual-I/O termination and owned cleanup. Exercise one large request mixed
with bounded small traffic. Keep all failures and emulation/native distinctions.
Do not relabel a failed ordinary required idle case as overload or lower the
payload allowance to hide it.

Use an **already authorized x86_64 Linux Docker host** with verified native CPU/
Docker architecture and at least the worker 8 GiB plus separately bounded driver/
mock/system headroom. Inventory/discover its actual identity read-only before a
reviewed execution packet; no hostname, ID or existing free capacity is assumed.
If no such host is available, return a concrete priced native execution option
before creating resources. Native candidate image/source hashes, Python/library
versions, cgroup limits, scratch mode, CPU, peak and phase results are required.
The ARM Mac result is not the native gate. A separate bounded live no-provider
probe later verifies the actual ACA/proxy path above the old 2 MiB default, without
sending a giant synthetic request to an inference endpoint.

## Recommended runtime shape after those measurements

Use the measured 4 CPU / 8 GiB single-worker shape if the ordinary native matrix
passes. Keep full JSON parsing in an independently bounded child and private
per-request ephemeral spools; preserve mature existing strict semantics. Add a
small bounded JSON **writer/size walker**, not a new parser/AST. It emits existing
Python dict/list/scalar values with the pinned HTTPX serialization semantics,
escaping string slices in bounded chunks. Small-fixture byte parity covers
Unicode/surrogates, floats, long numeric spellings, dictionary order, separators
and escapes. This removes the benchmark's ASCII-only preflight and unbounded
whole-string encoding. Large values remain ordinary parsed Python strings, so
resource refusal still protects the worker against exceptional widening.

The child has a native-measured address-space ceiling (initial candidate 4 GiB,
Linux RLIMIT_AS; do not call it an RSS limit), an absolute deadline and no provider
credentials/client. Native calibration must prove that this ceiling fits the
required image+ordinary-Unicode matrix. MemoryError/encoding/resource failures
return bounded controlled metadata and never escape as a parent OOM. Keep the
worker 8 GiB cgroup as the hard aggregate boundary. Sample actual cgroup pressure
before bounded output writes; include parent/store/telemetry/32-small-intake and
existing inspection headroom. If safe headroom is exhausted, abort preparation
before provider dispatch and complete exact cleanup. A fixed child ceiling alone
does not prove the 70% aggregate gate: native mixed-traffic measurements do.

Retain separately bounded 1 GiB input/output scratch files and an aggregate scratch
reservation with one large lane; 2,304 MiB worker-local tmpfs is the measured
starting option. Output length is counted by the bounded writer and checked
before each write. An output that exceeds the selected normalized transport
budget is a distinct request-resource failure, not partially forwarded JSON.
The selected input/output/child budgets are validated together and exposed as
router settings. Required native representations must pass these budgets; any
failure requires a sizing decision, not silent truncation or ASCII eligibility.
Never persist prompts in Azure Files, logs or durable storage. If native tmpfs
pressure defeats required cases, compare private ephemeral disk spooling with
charged/reclaimable page cache before a new storage service.

## Concrete settings proposal

All new Azure overrides inherit existing ordinary values when unset; the larger
process/resource path is explicitly enabled only when the Azure allowance is
larger. Do not change today's ordinary 2 MiB / 30 second defaults or 100,000,000 byte
ordinary configuration ceiling.

| Setting/control | Initial candidate and validation |
| --- | --- |
| `FOUNDRY_AZURE_MAX_REQUEST_BODY_BYTES` | Unset inherits ordinary bound; opt-in candidate 1,073,741,824 wire bytes, validated finite integer and documented as router policy |
| `FOUNDRY_AZURE_INTAKE_TIMEOUT_SECONDS` | Unset inherits ordinary absolute timeout; opt-in native-tested 120 second ceiling, no extension of late non-Azure deadline |
| Small/large resource lanes | 32 intake slots / one large slot when feature enabled; one large slot is fixed for the measured shape, not arbitrary per-request input |
| Azure child address-space budget | Native candidate 4 GiB RLIMIT_AS, calibrated after required normal-Unicode tests; separate from worker 8 GiB cgroup |
| Input/output file maxima | Each selected Azure wire budget, initially 1 GiB; byte counts and actual writer output are enforced |
| Scratch reservation/mount | 2,304 MiB aggregate, private owner-only files; actual Linux mount/cgroup/prerequisites validated before readiness |
| Output write chunk/metadata | At most 64 KiB escaped output chunks and 64 KiB typed metadata; one awaited bounded I/O submission at a time |

The per-replica limits apply while the larger Azure feature is enabled because
provider identity is unresolved before strict parsing. Non-Azure caller byte,
feature and deadline policy stays unchanged; a simultaneous request can see the
explicit new resource-busy response, rather than unbounded aggregate allocation.
Native mixed-traffic acceptance validates the configured lane counts and reserves
headroom for existing signed/output-inspection work. Expose the effective values
and safe lane state through admin/readiness; never expose paths/content/keys.

## Exact module boundaries and request flow

| Boundary | Concrete responsibility |
| --- | --- |
| New `api/intake_resources.py` | Nonqueued per-replica 32-small-intake/one-large lease, scratch ledger, native process/address-space limits, owned I/O/child cleanup and response-lifetime owner |
| New `api/azure_intake.py` and child entrypoint | Bounded private spooling; strict parse/alias/eligibility; immutable preparation metadata; selected-backend encoding; no network/credentials or parent body IPC |
| New `api/json_wire.py` | Bounded JSON size/writer over existing parsed values, chunked string escaping, explicit dialect/byte/work budgets; reusable financial scratch count |
| `api/common.py`, `api/routes/openai.py` | Early resource lease and intake dispatch, preserved syntax/response precedence, ordinary-path compatibility, transfer owner through final response delivery |
| `config/__init__.py`, admin/readiness | Azure-local wire/deadline/resource settings with safe defaults, supported native/Linux prerequisites and safe effective-envelope/active-lane visibility |
| `credit.py` | Explicit per-request estimator envelope and bounded normalized JSON byte counting; unchanged prices/media profiles/estimates/uncertain liability |
| `routing/__init__.py` | Accept server-owned prepared estimate/feature results, preserve ranking/credit/quota/failover/exclusion rules and reserved lifetime |
| `forwarding/__init__.py`, `backends/__init__.py` | Reopenable owned encoded spool per attempt, actual Content-Length, same allow-listed URL/auth, unchanged response/SSE/settlement, prepared translation context |
| Azure adapters + feature-local compatible-text helper parameter | Provider-local effective text limits passed through check/build rechecks; preserve every non-Azure default and existing supported shape |
| Existing Docker/IaC/ops/docs | Native child and private scratch prerequisites, exact static sizing/configuration packet, test/operational/traceability status; no new Azure infrastructure by default |

1. Auth precedes resource ownership. Acquire one bounded small-intake lease for
   Responses/embeddings before bytes; health/admin/models bypass this lane.
   Before accepting a chunk that crosses 2 MiB, atomically acquire the one large
   lease and its scratch budget, or return 503 `router_intake_busy`. This threshold
   is a resource boundary even when an ordinary/non-Azure bound is configured
   higher. No waiting queue/unbounded executor submission exists. Count bytes
   before copying/writing and retain only bounded prefix/chunks in the parent.
2. If Azure large intake is enabled, unresolved intake may use its candidate wire
   and deadline envelope. Final strict parsed data plus the frozen server settings
   snapshot resolves aliases/model/operation. Larger eligibility requires every
   configured candidate to belong to supported Azure operations; mixed non-Azure
   or operation-ineligible pools retain their ordinary bound. Provider hints from
   callers never select this policy. Above ordinary bound, unknown/invalid/non-
   eligible model or malformed API shape retains size 413 precedence; no 404/422
   escape from the old limit. A late non-Azure model retains its original absolute
   intake deadline and bound. Within ordinary bound, existing errors remain.
3. Child stage A parses actual bounded input with `load_bounded_json`, validates
   ordinary API shape, resolves the canonical model and checks every candidate's
   actual adapter/operation/stream feature policy. It computes the exact existing
   conservative estimate using the explicit effective request envelope. Return
   only typed bounded server-owned model/stream/estimate/rejection/translation
   metadata, content digest and configuration binding; exit is proven. Keep input
   spool for one selected attempt/failover. Parent never unpickles a giant body or
   substitutes a tiny fabricated body for financial estimation.
4. Parent keeps existing health/ranking, canonical Table credit, separate quota
   and admission-ticket behavior. Add an explicit `prepared_intake` argument and
   centralized prepared-estimate/feature helpers, rather than a second routing
   engine. All initial, retry, failover, deadline and uncertain-settlement estimate
   reads use the bound full-request estimate. Freeze one settings snapshot per
   request; reject stale prepared metadata, backend/config mismatch or missing
   price. Do not mutate shared Settings or adapters to enlarge one request.
5. After selecting/reserving a backend, stage B reparses the same owned digest-
   bound input under the same lease, runs the actual selected adapter, writes one
   bounded encoded spool and exits. Only then does parent send bytes through
   `AllowedBackendClient` to its existing configured route with server credentials.
   Child preparation remains **confirmed pre-dispatch**: a child/OOM/deadline/
   adapter/spool error releases undispatched credit/quota rather than charging or
   retrying an invented provider failure. Preserve conservative liability after
   any real or ambiguous dispatch. Sequential children and one output spool avoid
   unbounded prebuilding for arbitrary backend counts.
6. Reopen the exact encoded spool at offset0 for bounded retries to the same
   backend. For authorized single failover, stop the prior producer/attempt, close
   and delete its output, preserve input ownership and create the second backend's
   output under the new existing reservation/deadline. Do not reset reservation
   age or reuse one quota reservation for two dispatched attempts. Meaningful
   streaming output permanently ends retries/failover. URL/path allow-list,
   header redaction, proxy policy and deployment routing stay backend-owned.
7. Resource ownership covers intake, queued/active child or I/O, both spools,
   retries, response processing and **actual downstream delivery**. Attach an
   explicit response owner/finalizer to streaming and nonstreaming ASGI delivery;
   returning a StreamingResponse or JSONResponse is not cleanup. Preserve the
   existing credit/output-inspection finalizers. Cancellation/deadline/disconnect
   waits for outstanding I/O to finish, then terminate/kill/wait the exact child;
   never unlink/release while work persists. Unproven termination keeps the lane
   unavailable and unhealthy until verified process-tree shutdown; it cannot
   become cleanup success. Startup removes only exact task-owned orphan scratch
   after proving no child/producer still owns it, with no persistent request data.

## Provider-specific and financial rules

Native Azure Responses preserves resource-level v1 routing, physical model
rewrite and raw SSE event boundaries. Azure embeddings preserves the current
versioned deployment route and existing string/string-list feature surface.
No v1/token-array migration or local token/context validator is introduced.

Azure Anthropic overrides only the request-local text byte budget across its
inherited compatible-text/Anthropic check and build paths. Keep 128-item/part,
roles, sampling, text-only and nonstream rules; preserve non-Azure defaults and
Anthropic response limits. Eliminate large joined-string copies only if native
measurements require it, using the same bounded writer/sequence projection.
Azure MAI gets the same effective prompt budget through check/build and validated
response-context rechecks. Preserve one PNG generation, metadata restrictions,
fixed image price liability, Linux isolated output inspection and no edits or
streaming. Prepared translation contexts contain only already bounded metadata
and validated shape flags, never a giant prompt or invented request body.

Use the existing estimator for the full parsed request. Pass an explicit resource
envelope to traversal/normalized scratch count instead of reading a globally
inflated Settings bound. The bounded size walker must equal today's
`ensure_ascii=False,allow_nan=False,separators=(",",":")` byte count and all
current media/text/tool framing estimates on ordinary fixtures. Do not fetch/
decode media for estimation or invent image/PDF token bounds. Missing/invalid
pricing and genuinely unestimable input remain fail-closed. Preserve full uncertain
liability, MAI image cost, quota separation and Table/account cycle/reserve policy.

Wire excess remains 413 with the existing size meaning. A single request exceeding
an explicitly measured child/output/resource envelope returns a distinct 413
`router_request_resource_exceeded`, before dispatch; this is not a claim about an
Azure limit. Contention alone returns 503 `router_intake_busy`. Unexpected worker/
storage/child availability faults return 503 with controlled safe context. None
passes required idle capacity or authorizes truncation, provider retry or billing.

## Alternatives, native sizing and cost packet

The recommended current-parser process path is selected for maintainability,
subject to the ordinary native matrix. `json.loads(bytes)` internally decodes,
so byte input alone is not proof of reduced Unicode memory. A mature byte-oriented
parser may be compared only if duplicate/depth/work/UTF-8/nonfinite/number semantics
can be proven; libraries that silently drop duplicate keys cannot replace today's
strict loader. No dependency is selected now. Spooling individual string values
or introducing a general AST is the last option, requiring a new concrete review
only if simpler measured designs cannot serve required formats.

If 4 CPU / 8 GiB genuinely fails a required idle representation, prepare a measured
larger **actually supported** profile (for example 16/32 GiB only after availability
is verified) before custom parser work. The reviewed 2026-10-30 ACA contract caps
Consumption at 4 CPU / 8 GiB; larger pairs may require a different existing workload
profile/environment and cannot be assumed available or free. This proposal does
not create one. Refresh the actual region/profile/resource inventory and official
pricing before selecting any change, then independently review the exact costs
and resource diff. Vertical sizing is static CPU/memory selection; horizontal
scale-out remains a later gate.

For an existing Consumption profile, quote current regional active/idle per-second
CPU and GiB rates in the release packet. Active hourly estimate is
`3600 × (vCPU × CPU_rate + GiB × memory_rate)`; monthly scenarios show measured
active/idle occupancy, min 1 / max 1, included allowances and current baseline delta.
A dedicated alternative includes any profile/environment minimum charge rather
than applying Consumption rates. Label these as local infrastructure estimates,
separate from Azure bills and the remaining overall USD 0.10 provider-test allocation.
No current rate, free host capacity or exact bill is asserted in this plan. An
existing authorized native host avoids new Azure provisioning, but its availability
and operating cost still require inventory evidence.

## Implementation, acceptance and deployment gates

Implement in small reviewed increments in the isolated worktree: 1) native/Unicode
measurement and child/resource/JSON-writer foundation; 2) ordinary intake and
prepared-estimate/routing/transport integration; 3) Azure adapter text limits and
delivery lifetime; 4) complete runtime consuming-mock/native/regression evidence
and exact release packet. One source/test owner per handoff; preserve unrelated
edits and G1/G2 bindings. No production feature/deployment begins merely because
this document or ASCII helper benchmark was approved.

Test model-first/last/aliases/mixed pools, absent/false/negative/oversize declared
length, actual crossing chunks, strict duplicate/nonfinite/UTF-8/depth/work and
API precedence, unchanged non-Azure deadlines/caps, idle formats before genuine
contention, all normalized-wire/estimator parity, prices/media-bound failures,
operation adapters above old caps and faithful mocked semantic errors. Exercise
slow upload/upstream/downstream, each cancellation stage, failed/partial writes,
child/address-space/deadline/metadata failure, preserved reservations before/after
real or ambiguous dispatch, retry/failover rebuilds, response delivery, MAI
inspection lifetime, repeated leaks/orphans and shutdown. No giant fixture is
committed or sent to paid providers.

New/final runtime coverage is at least 80%; focused/full tests, Ruff/format/Mypy,
Docker/Azurite, conditional Sonar and independent deep review are required. Check
relative links, source hashes, no secrets/unsupported present-tense claims and
API/configuration/security/operations/architecture/requirements traceability.

Production payload deployment follows the separately verified Table/one migration,
uses the exact reviewed image/resource/envelope packet, preserves all configured
providers, funds/rows/reserves/secrets and keeps maxReplicas 1. Readiness checks
child/scratch/resource prerequisites when enabled. A bounded above-old-cap
no-provider probe through actual ingress proves parse/shape handling before
reservation; declared-over-envelope rejection avoids giant upload. Distinguish
these from native consuming-mock capacity and real inference. No Table reseeding,
old memory revival, giant paid inference or scale-out is part of this amendment.
