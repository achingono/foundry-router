# Preserve production admission and use existing operational services

Environment-specific financial details were redacted. Original operator records are retained privately.

## Observed scope

The captured November20 production environment lacks local quota backend/limit overrides; runtime defaults are memory and an empty quota mapping. Therefore production currently has no router-enforced RPM/TPM/RPD limits. Configured providers own their admission limits. Table health shares reactive per-backend cooldowns, while Table credit shares canonical financial reservations; neither is proactive provider quota enforcement.

The runtime supports a separate Table quota store, but existing Bicep provisions only credit/health. This is a real generic configuration gap, not sufficient justification to invent quota limits for this production deployment. Preserve the exact empty local quota mapping and current providers. Any later nonempty quota mapping on a multi-replica deployment must use shared quota with separately reviewed provider-correct settings and scoped Table access. Do not claim that absent local limits have been enforced or tested as provider limits.

Read-only Azure discovery on November20 confirmed an existing Consumption environment and Log Analytics destination. Production metric definitions include Requests, ResponseTime, UsageNanoCores, WorkingSetBytes, RestartCount and Replicas. Last-hour Requests/resources/restarts/replicas had populated data; ResponseTime had no populated points. A two-hour aggregate Log Analytics query found42console rows from one replica, including27structured rows with routing-decision/reaper fields. It did not expose request bodies or outputs. This proves available existing services, not multi-worker aggregation acceptance.

## Recommended bounded implementation

Use the existing Azure platform metrics for request/status totals, resources, replicas and restarts, and the existing Log Analytics destination for structured routing/admission and completion measurements. Do not provision a new collector merely to duplicate these services.

Add an opt-in structured completion-event sink at the existing metrics observation boundary. Preserve the current metrics and settlement call sites and their semantics. Each event contains only a server-generated unique event ID, process-instance ID, configured model/backend identifiers, status code, finite nonnegative duration and explicitly estimated cost when present. No caller-controlled request ID, headers, prompts, model outputs, URLs, keys or exception strings enter the event. The default is disabled; production enables it only in the later reviewed image/configuration packet. Logging failure must not replace a successful financial cleanup or become a reason to retry upstream. Preserve existing redaction.

Document the exact duration semantics of existing observation sites: routing/admission through nonstreaming response construction, or stream lifetime through stream finalization. These are not measurements of every authentication/intake failure or necessarily full downstream nonstreaming delivery. Platform request/status data cover the broader ingress surface. Deduplicate Log Analytics completion events by the server-generated event ID before aggregation; retain instance IDs across scale/restart observations. Shared Table balances and ledger counters remain nonadditive canonical views. Local `/metrics` remains explicitly process-local.

Use existing console-log retention and access controls. Verify queryable event fields and compare known synthetic completions/statuses and unique IDs across two workers/restart with local expected counts. Confirm real routing decisions identify admission exclusions without collecting content. If this cannot provide accurate traffic/admission/error/duration visibility, the operational gate remains open and the next alternative receives independent review.

## Admission and scaling acceptance

Environment-specific financial details were redacted; original records remain in ignored operator-local files.

## Ownership and verification

No source/test implementation starts until this amendment is independently approved and the current sole writer releases ownership. Implement as a bounded telemetry change in the eventual runtime candidate, without altering frozen G1/G2 helpers. Focused tests cover redaction/field allowlisting, numeric rejection, opt-in default, unique event/process identity, no financial behavior change and query deduplication semantics. Maintain at least80%coverage, run the full/static/applicable Docker checks and independent deep review, and update telemetry configuration/operations/traceability. Verify actual deployed query results before describing this alternative as accepted.
