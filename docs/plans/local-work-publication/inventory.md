# Integration inventory

Source and remote base are pinned in [activities](activities.md). Deletion on the local side means remote-only content is retained. CAD migration artifacts contain operator-specific billing/production evidence and remain private; the generic CAD implementation is already on the remote. Shared files require semantic merge and privacy review.

| Path | Disposition |
|---|---|
| `AGENTS.md` | Keep remote; local changes are redundant, private or superseded |
| `docs/api/index.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/configuration/index.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/configuration/security.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/decisions/requirements-traceability.md` | Keep remote; local changes are redundant, private or superseded |
| `docs/development/testing.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/features/index.md` | Keep remote; local changes are redundant, private or superseded |
| `docs/index.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/operations/azure-intake.md` | Copied local-only and privacy reviewed |
| `docs/operations/completion-logs.md` | Keep remote; local changes are redundant, private or superseded |
| `docs/operations/index.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/operations/observability.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/operations/production-deployment.md` | Keep remote; local changes are redundant, private or superseded |
| `docs/operations/shared-resource-credit.md` | Keep remote; local changes are redundant, private or superseded |
| `docs/plans/azure-large-intake-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/hosting-cost-observation.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/implementation-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/index.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/native-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/native-host-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/native-route-integration-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/network-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/network-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/outputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/plan-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/process-measurement-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/process-measurement-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/risk-register.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/route-integration-addendum-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/route-integration-addendum.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/runtime-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/runtime-foundation-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/runtime-integration-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/runtime-integration-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/scope-source-clarification.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/source-refresh-20261120.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/translated-integration-addendum.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/translated-integration-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/translated-integration-remediation-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-large-intake-20261120/translated-integration-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-production-recovery-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-production-recovery-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-production-recovery-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-production-recovery-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-production-recovery-20261120/risk-register.md` | Copied local-only and privacy reviewed |
| `docs/plans/azure-production-recovery-20261120/transition-reconciliation.md` | Copied local-only and privacy reviewed |
| `docs/plans/cad-accounting-migration/activities.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/cutover-design.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/deployment-proposal.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/derived-meter-table.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/discounted-tariff.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/evidence.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/exit-criteria.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/inputs.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/outputs.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/risk-register.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/simple-cutover.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/cad-accounting-migration/tariff-evidence.md` | Omit private operator evidence; CAD code already published |
| `docs/plans/ci-lint-compatibility/evidence.md` | Keep remote-only |
| `docs/plans/ci-lint-compatibility/inputs.md` | Keep remote-only |
| `docs/plans/completion-recovery-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/current-state.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/deployment-progress.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/implementation-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/outputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/plan-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/risk-register.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/verification-amendment-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/completion-recovery-20261120/verification-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/openrouter-production-two/activities.md` | Keep remote; local changes are redundant, private or superseded |
| `docs/plans/privacy-redaction/activities.md` | Keep remote-only |
| `docs/plans/privacy-redaction/evidence.md` | Keep remote-only |
| `docs/plans/privacy-redaction/exit-criteria.md` | Keep remote-only |
| `docs/plans/privacy-redaction/inputs.md` | Keep remote-only |
| `docs/plans/privacy-redaction/outputs.md` | Keep remote-only |
| `docs/plans/privacy-redaction/risk-register.md` | Keep remote-only |
| `docs/plans/production-availability-recovery-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-availability-recovery-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-availability-recovery-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-availability-recovery-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-deployment-preservation-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-deployment-preservation-20261120/deferred-image-promotion.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-deployment-preservation-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-deployment-preservation-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-deployment-preservation-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/batch-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/batch-implementation-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/batch-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/execution-shape-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/execution-shape.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/helper-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/helper-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/operator-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/outputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/plan-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/resource-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/risk-register.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/scan-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/scan-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/production-table-cutover-20261120/suffix-recovery-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/public-runtime-release/activities.md` | Keep remote-only |
| `docs/plans/public-runtime-release/evidence.md` | Keep remote-only |
| `docs/plans/public-runtime-release/exit-criteria.md` | Keep remote-only |
| `docs/plans/public-runtime-release/index.md` | Keep remote-only |
| `docs/plans/public-runtime-release/inputs.md` | Keep remote-only |
| `docs/plans/public-runtime-release/outputs.md` | Keep remote-only |
| `docs/plans/public-runtime-release/risk-register.md` | Keep remote-only |
| `docs/plans/router-final-rollout-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/index.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/ingress-observer-proposal.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/outputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/packet-contract.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/risk-register.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/rollback-compatibility.md` | Copied local-only and privacy reviewed |
| `docs/plans/router-final-rollout-20261120/trusted-ingress-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/batch-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/batch-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/closure-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/framing-fixture-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/implementation-details.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/independent-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/index.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/outputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/review.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/risk-register.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/scope-decision.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/throttle-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/throttle-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/transport-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/transport-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-fenced-acceptance-20261120/verification.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-production-autoscaling/completion-implementation-evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-production-autoscaling/exit-criteria.md` | Integrated sanitized local delta, preserving remote behavior |
| `docs/plans/table-production-autoscaling/production-preservation-amendment.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-production-autoscaling/production-preservation-review.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/activities.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/evidence.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/exit-criteria.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/index.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/inputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/investigation-report.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/outputs.md` | Copied local-only and privacy reviewed |
| `docs/plans/table-watchdog-process-wiring-20261101/risk-register.md` | Copied local-only and privacy reviewed |
| `infra/README.md` | Integrated sanitized local delta, preserving remote behavior |
| `pyproject.toml` | Integrated sanitized local delta, preserving remote behavior |
| `scripts/quality/azure_intake_benchmark.py` | Copied local-only and privacy reviewed |
| `scripts/quality/ingress_watchdog/config.py` | Copied local-only and privacy reviewed |
| `scripts/quality/ingress_watchdog/control.py` | Copied local-only and privacy reviewed |
| `scripts/quality/ingress_watchdog/evidence.py` | Copied local-only and privacy reviewed |
| `scripts/quality/ingress_watchdog/proxy.py` | Copied local-only and privacy reviewed |
| `scripts/quality/ingress_watchdog/relay.py` | Copied local-only and privacy reviewed |
| `scripts/quality/ingress_watchdog/signing.py` | Integrated sanitized local delta, preserving remote behavior |
| `scripts/quality/ingress_watchdog/state.py` | Integrated sanitized local delta, preserving remote behavior |
| `scripts/quality/ingress_watchdog/supervisor.py` | Copied local-only and privacy reviewed |
| `scripts/quality/openrouter_direct_probe.py` | Keep remote; local changes are redundant, private or superseded |
| `scripts/quality/production_table_batch.py` | Copied local-only and privacy reviewed |
| `scripts/quality/production_table_cutover.py` | Copied local-only and privacy reviewed |
| `scripts/quality/production_table_scan.py` | Copied local-only and privacy reviewed |
| `scripts/quality/table_batch_completion.py` | Copied local-only and privacy reviewed |
| `scripts/quality/table_fenced_acceptance.py` | Copied local-only and privacy reviewed |
| `scripts/quality/table_production_acceptance.py` | Integrated sanitized local delta, preserving remote behavior |
| `tests/unit/test_azure_intake_benchmark.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_ingress_watchdog_control.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_ingress_watchdog_supervisor.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_ingress_watchdog_wiring.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_production_table_batch.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_production_table_cutover.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_production_table_scan.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_state.py` | Keep remote; local changes are redundant, private or superseded |
| `tests/unit/test_table_batch_completion.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_table_fenced_acceptance.py` | Copied local-only and privacy reviewed |
| `tests/unit/test_table_production_acceptance.py` | Integrated sanitized local delta, preserving remote behavior |
| `tests/unit/test_table_production_acceptance_continue.py` | Integrated sanitized local delta, preserving remote behavior |
| `tests/unit/test_table_production_acceptance_finish.py` | Integrated sanitized local delta, preserving remote behavior |
| `tests/unit/test_table_production_acceptance_recovery.py` | Integrated sanitized local delta, preserving remote behavior |
