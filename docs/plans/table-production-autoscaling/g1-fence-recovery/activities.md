# G1 fence recovery Activities

## Status: Planned

## Step-By-Step Activities

Environment-specific financial details were redacted. Original operator records are retained privately.

## Review Focus

- Mock delayed403/200 propagation, trickling/deadline, warm min0/new-baseline drift, no competing writers, consumed parent versus unused slots, journal crashes/marker creation, lock contention/replay, no PATCH before complete absence, financial chain and unchanged/no-op restart rejection.
- Fresh focused tests with recovery coverage≥80%, then full `.venv` pytest/source coverage≥80%, Ruff lint/format and source/runner mypy; applicable mocked/local checks only before approval. Runtime/image are unchanged: justify no rebuild/Azurite rerun by complete hashes, rather than claim new passes. Sonar absent N/A if still absent; independent contextual deep review and final exact hash-bound packet review required. Validate docs links/diff and preserve all existing USER WORK.
