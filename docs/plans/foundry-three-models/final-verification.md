# Final verification

**Status:** Final documentation and evidence audit completed for the approved release. The deployment, restoration and live acceptance record is [production evidence](production-evidence.md); the final independent review approved the recorded accounting and deployment claims.

## Measured gates

- Focused compatibility modules: **99 passed, 1 skipped**. Full applicable unit/integration command `.venv/bin/python -m pytest tests/unit/ tests/integration/ -m "not docker and not azurite" --cov=src/foundry_router --cov-report=term --cov-fail-under=80`: **2,867 passed, 3 skipped, 19 deselected; 90.41% coverage**.
- `.venv/bin/python -m ruff check .`, `.venv/bin/python -m ruff format --check .`, and `.venv/bin/python -m mypy src/` passed; formatting covered 1,047 files and mypy checked 76 source files.
- Final Docker image build passed. In-image liveness/readiness returned HTTP 200 with readiness true. In the isolated Linux/amd64 image, the worker accepted the synthetic PNG provenance fixture while preserving its full-byte digest; default inspection rejected that fixture, and an unknown worker flag exited 2. Separately, the production runtime worker inspected the exact live MAI output, as recorded in [production evidence](production-evidence.md). See [remediation verification](remediation-verification.md) for local worker evidence.
- Azurite was not applicable: the scoped changes do not modify Table schema or Table-specific behavior. SonarQube was not applicable because `scripts/quality/sonarqube-scan.sh` is absent; no scan pass is claimed.

## Final documentation and claim review

Environment-specific financial details were redacted. Original operator records are retained privately.
