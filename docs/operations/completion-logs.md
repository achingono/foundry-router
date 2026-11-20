# Completion console observations

Status: Implemented locally, disabled by default; Azure ingestion, multi-worker completeness, alerts and scale acceptance remain unverified.

Set `FOUNDRY_COMPLETION_LOGS_ENABLED=true` only in the reviewed runtime configuration. The sink emits `foundry_router_completion` schema1records with a server-generated event ID and process-instance ID, configured logical model/backend identifiers, HTTP status, finite nonnegative duration and optional `estimated_cost_usd`. Unknown observation pairs become fixed `other`/`none`. Prompts, outputs, request/correlation IDs, headers, credentials, URLs and exception text are excluded. Records are redacted before serialization and do not merge ambient request context. Prices and costs remain local estimates.

The observation sites are the existing metrics sites. Nonstreaming duration starts at routing/admission and ends at response construction; streaming duration starts at forwarding and ends at stream finalization. Failover can record both a failed backend attempt and a later result. These records are completion observations, not one-record-per-client-request ingress accounting or full nonstreaming downstream delivery timings. Authentication, intake rejection and unobserved exceptions are outside this boundary. Use Azure platform request/status metrics for ingress totals.

A single process-owned daemon writes the existing console stream from a fixed256-record queue with a2048-byte bound per serialized record. A blocked writer holds at most one additional in-flight record. Request code performs no console writes, waits or retries; queue overflow drops records. Each application-lifetime sink has submitted/written/failed/dropped/invalid/observation_errors/pending counters at `/admin/status.telemetry.completion_logs`. The process-instance identity is stable across local metric resets and repeated app lifespans; a new process/fork has a fresh identity. Closing a sink rejects future observations and gives pending writes at most one second of asynchronous grace. The single dispatcher remains process-owned; repeated lifespans cannot accumulate blocked writer threads. Pending final writes can be lost on process exit. A successful console write is not proof of Azure ingestion.

## Query and acceptance

Use the existing Log Analytics destination and its current access/retention settings. Substitute an observed app name and a bounded exercise window. This query deduplicates by server event ID and retains process/replica identities; schema and numeric filters reject unrelated console rows.

```kusto
let start = datetime(<exercise-start-UTC>);
let finish = datetime(<exercise-finish-UTC>);
let Observations = ContainerAppConsoleLogs_CL
| where TimeGenerated between (start .. finish + 10m)
| where ContainerAppName_s == "<observed-app-name>"
| extend e = parse_json(Log_s)
| where tostring(e.event) == "foundry_router_completion" and toint(e.schema_version) == 1
| extend event_id=tostring(e.event_id), process_id=tostring(e.process_instance_id),
         model=tostring(e.model), backend=tostring(e.backend),
         status=toint(e.status_code), duration=todouble(e.duration_seconds),
         cost=todouble(e.estimated_cost_usd)
| where strlen(event_id)==32 and strlen(process_id)==32
| where status between (100 .. 599) and isfinite(duration) and duration >= 0
| where not(bag_has_key(e,"estimated_cost_usd")) or (isfinite(cost) and cost >= 0)
| summarize arg_min(TimeGenerated, *) by event_id;
Observations
| summarize observations=count(), errors=countif(status >= 400),
            duration_p95=percentile(duration,95), estimated_cost_usd=sum(cost)
  by process_id, ContainerGroupName_s, model, backend, status
```

The observed production workspace uses `ContainerGroupName_s` for the worker column. Two synthetic-only queries verified the finite-number functions and deduplication; the corrected query returned four unique observations with USD4 synthetic estimated cost. This validates query semantics, not deployed ingestion or completeness. Confirm table/column names again for another workspace; do not describe an unexecuted query as accepted. If `isfinite` is unavailable in the workspace, use an independently verified finite-number filter before acceptance. Collect a bounded synthetic operation schedule and each worker's local counters before/after. The expected count is the number of known observation-site calls, including explicit failover attempts. Compare deduplicated event sets/counts/statuses/costs and per-process local written deltas; a missing record keeps completeness unproved even when duplicate suppression succeeds. Allow a bounded ten-minute ingestion delay, then fail the gate on missing/unexpected events, process mismatch, local drop/failure/invalid counters or unknown ingestion. Retain only redacted identities and aggregates. Repeat across at least two actual workers and a targeted restart, validating a fresh process ID and unchanged canonical Table finance.

## Alerts and response

Before scale-out, configure independently reviewed alerts in existing Azure Monitor/Log Analytics for request5xx rates, known completion-observation errors/duration, replica restarts and resource pressure using measured normal levels and exercise thresholds. Alert on local drop/failure/pending counters in the acceptance harness; console-based alerting alone cannot detect console loss. A quiet application legitimately has no completion rows, so silence alone is not a health signal. Validate each alert with synthetic mocked failures and compare platform ingress/status metrics. Keep alert threshold/routing configuration and the actual firing/resolution evidence in the deployment packet; no alert is created by this document.

Investigate platform availability/readiness first, compare process identities and local counters, then check ingestion delay and the exact event schema. Preserve Table finance and restore maxReplicas1 if a scale exercise fails. Do not sum canonical Table balances/debit counters across workers or scrape process-local `/metrics` as an aggregate. Request failover/admission settings and empty local quota mappings are unchanged.
