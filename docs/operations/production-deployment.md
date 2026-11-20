# Production deployment

The automatic production deployment guard is **implemented locally and pending push**. In the updated `deploy.yml`, a production dispatch fails explicitly before image build, Azure login, infrastructure deployment or inference. The old sample parameters cannot preserve the accepted Table ledger, immutable Key Vault references and existing resource configuration. Push-to-staging behavior is unchanged.

Production releases use a separately reviewed maintenance operation. The [current deployment evidence](../plans/completion-recovery-20261120/deployment-progress.md) identifies the accepted stage and remaining gates; an implementation or successful PATCH alone is not deployment acceptance.

Before a production change:

1. Identify the tested source and immutable image digest, applicable full/static/Docker checks, independent review, actual provider/capacity acceptance and approved configuration proposal. Do not substitute a mutable tag or an arbitrary image from the same repository.
2. Observe the current app, identity, registry authentication, immutable secret references, ingress, Table coordinates, resource limits and actual workers. Preserve existing ledger rows and account policies. Never reseed, select memory defaults or revive a stale memory revision as rollback.
3. Establish one maintenance owner and coordinate other deployment/configuration writers. A local or GitHub lock covers only participants using that lock. The current ARM response exposes no ETag; conditional-write semantics have not been verified. Readback detects many changes but does not prove that a concurrent update could not have been overwritten. If writer coordination cannot be established, do not perform the change.
4. Use the reviewed, bounded, single-use proposal and exact target revision. Treat an ambiguous mutation as consumed; reconcile its actual result before considering any new operation. Preserve failed-stage evidence, remaining inference allocation and all ledger state.
5. Verify the exact configuration and image readback, expected workers, readiness, financial continuity and required process-exit/restart/streaming checks. Reopen a maintenance fence only after its reviewed acceptance gates pass. Record what was observed and what remains unverified.

The [deployment-preservation plan](../plans/production-deployment-preservation-20261120/activities.md) selects this guard and runbook. Automated image promotion remains a **Design target** requiring verified conditional writes plus trusted source/test-to-image provenance. No unused promotion framework was added.
