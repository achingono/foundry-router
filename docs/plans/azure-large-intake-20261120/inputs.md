# Azure large intake inputs

## Required inputs

| Input | Source / owner |
| --- | --- |
| Authorized objective | November 20 user selection: finish the production router and defer the experimental watchdog; Table acceptance/migration precede payload deployment |
| Current owning code | `api/common.py::request_body`, `api/routes/openai.py`, `config/`, `credit.py`, `backends/`, `forwarding/`, provider adapters |
| Payload contract and review | [Research](../table-production-autoscaling/azure-payload-research.md), [review](../table-production-autoscaling/azure-payload-research-review.md); sources accessed October 30 must be refreshed before final upstream claims |
| Canonical documentation | [API](../../api/index.md), [configuration](../../configuration/index.md), [security](../../configuration/security.md), [architecture](../../architecture/index.md), [operations](../../operations/index.md), [testing](../../development/testing.md), [traceability](../../decisions/requirements-traceability.md) |
| Release prerequisite | Reviewed current production Table/one migration evidence, current source/image/configuration bindings and canonical group accounting; no memory restart with stale seeds |
| Capacity evidence | Actual Linux candidate image on 4 CPU / 8 GiB, bounded generator and consuming upstream mock, cgroup/process memory and readiness observations; no paid giant-payload inference |
| Writer ownership | G1 writer remains sole source/test writer until handoff; this author owns this plan folder only |

## Observed code constraints

The current global default is 2,097,152 bytes and its configured ceiling is 100,000,000. Common intake collects a bytearray, copies/decodes it, and invokes the strict loader. The loader also UTF-8 encodes and scans full strings before JSON decoding. The current Responses route offloads only when a bound-history pool exists; embeddings parses synchronously. Thread scheduling alone cannot establish responsiveness when C parsing/serialization holds the GIL.

The current estimator uses depth 32 and expands its 2,000,000-character/normalized-wire budgets from the global request bound. It excludes typed image/PDF payloads from the text projection only when the configured server-owned media token bound is valid; missing bounds remain fail-closed. Shared signed-provider work has two slots and must not become the large-body lane.

Azure Anthropic currently inherits a 4 MiB history bound and Azure MAI a 64 KiB prompt bound plus shared compatible-text checks. These are separate from OpenAI Responses; output-inspection and SSE response limits are not intake limits. All existing supported request shapes and other providers' limits remain relevant.

Muse planning returned HTTP 402 in the coordinating task. The coordinator disclosed Sol fallback under the user's routing rule; this plan still needs an independent reviewer. No source or live inspection was performed by this document author beyond repository reads.
