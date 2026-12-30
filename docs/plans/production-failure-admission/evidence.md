# Evidence

## Evidence Log

Environment-specific historical details were redacted. Original operator records are retained privately.

## Live results — executed 2026-10-09 (operator-authorized, `[redacted]`-pool scope)

Environment-specific historical details were redacted. Original operator records are retained privately.

### Baseline (before probes)

Environment-specific historical details were redacted. Original operator records are retained privately.

### Admission matrix (sequential, short spacing; one shot each)

| Probe | Result | Egress evidence |
|---|---|---|
| No-auth model discovery | HTTP 401 `detail` only | No counter series created |
| Bad-auth Responses | HTTP 401 `detail` only | No counter series created |
| Unknown model | HTTP 404 `model_not_found` | No counter series created |
| Malformed body | HTTP 422 `invalid_request` | No counter series created |
| `previous_response_id` (pre-specified 422 candidate) | HTTP 400 `invalid_request_error` (observed 400, not 422) | One backend-labeled 400 series with multi-second latency: apparent upstream provider rejection, zero-charge (no cost-series movement); zero active/inflight and zero cooldown after |

No live retry was performed on any probe; no 429/5xx was induced or observed on test traffic.

### Inference settlement (pinned pool `gpt-6-luna`, `max_output_tokens` 128, `store:false`)

| Request | Result | Usage | Settlement |
|---|---|---|---|
| Non-streaming Responses | HTTP 200 `completed` | input 7 / output 13 / total 20 | Test-attributed 200 series +1; cost total matches 2-request local estimate exactly (see below) |
| Streaming Responses | HTTP 200, 17 SSE events (`created`, `in_progress`, `output_item.added`, `content_part.added`, 9× `output_text.delta`, `done` chain, exactly one `response.completed`), no partial trailing frame | Terminal usage input 7 / output 13 / total 20 | Same 200 series +1 (total +2); combined local estimated debit 0.0000144 at operator prices |

Reservations sampled before the inference block and at close: zero active/inflight both times; per-request intermediate state not separately sampled. No retry after streaming output began. No `Retry-After` observed (no exhaustion path exercised).

### Failure-state snapshot (at close)

Environment-specific historical details were redacted. Original operator records are retained privately.

### Close

Environment-specific historical details were redacted. Original operator records are retained privately.
