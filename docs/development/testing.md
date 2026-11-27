# Testing Strategy

## Status: Implemented (unit + integration + fixtures; 90.45% runtime coverage)

The November 20 recovery run passed 3,309 tests with 25 skips and the Docker test
deselected, at 90.45% runtime coverage. The separately run Docker build/health test
passed. Docker verification uses a unique image, an unnamed container recorded in
a fresh CID file, and a random loopback port. Cleanup only removes that test's
validated container ID; a failed startup cannot remove a pre-existing container
by a shared name. See the [recovery evidence](../plans/completion-recovery-20261120/evidence.md)
for remaining emulator, watchdog and deployment gates.

The experimental watchdog is separate from runtime coverage: its focused suite
passed 143 tests with four Linux-only skips on macOS, at 65.42% package coverage.
It remains below the 80% release gate and has unresolved host/security and live
validation requirements. These local results do not establish production cutover.

Unit tests **Implemented** (`tests/unit/`: `test_config.py`, `test_auth.py`, `test_backends.py`, `test_credit.py`, `test_state.py`, `test_main.py`, `test_metrics.py`, `test_reconciliation.py`, `test_logging.py`, `test_api_common.py`) cover cycle calculation across month boundaries, leap years, start days 1 and 20, reserves, protected and conservation states, projected unused credit, scoring, weighted selection, cooldowns, failover, retry timing, safe response headers, same-backend health-state concurrency, streaming no-retry behavior, pre-output stream bounds, stream cleanup on failure and cancellation, inflight reservations, reaper, unknown models, malformed configuration, intake bounds, and negative estimates.

Integration tests **Implemented** (`tests/integration/test_full_flow.py`) use mocked backends for success, A-to-B failover, 429, 500, unavailability, both unavailable, streaming, and embeddings. Security tests cover authentication, redaction, and configured-backend restrictions.

Performance tests remain advisory; optional real-Azure end-to-end tests must be isolated from pull requests. The earlier Google feature implementation run achieved `87.08%` coverage, exceeding the `80%` gate (626 passed excluding Docker/Azurite; 14 Azurite tests passed separately). Google feature tests include actual OpenAI Python 2.8.1 stream-state consumption and stateless function replay. See [implementation evidence](../plans/google-ai-studio-tools-multimodal/implementation/evidence.md).

## Captures and test inputs

Raw plan JSON/TXT results, diagnostics and measurements are local-only and ignored. Sanitized
Markdown summaries retain historical verification scope; a fresh clone does not contain unused
captures. Eleven explicitly allowed artifacts remain because offline tests read them, including
indirect validation prerequisites. See [retained inputs](../plans/capture-history-cleanup/retained-inputs.md).
Operator validation scripts require their local capture/prerequisite files; missing captures must
be obtained or generated through a separately reviewed run. Removing captures does not authorize
replaying live traffic or recreating mutable validation ledgers. Tests use temporary copies for writes.
