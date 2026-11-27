# Final rollout inputs

## Current authoritative evidence

| Input | Evidence and required freshness |
| --- | --- |
| Accepted core recovery | [Core evidence](../af-opencode-production-recovery-20261120/evidence.md), final independent acceptance; private packet root `/Users/achingono/.local/state/foundry-router/acceptance/20261120-af-opencode-recovery` |
| Current accepted image | `grimsugar.azurecr.io/foundry-router@sha256:36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4`; refreshed app/readback and pull compatibility still required before rollback |
| Reviewed candidate | Installed runtime from completion commit `c25dcfbe3184e762724e9a146a0ba091fd4be10b`; local image ID `sha256:16151e3d79c4606c56da069b06dfe660611b95ee0cb8125a65daf4d8a7ecb88a`; remote OCI index matches that digest; Linux/amd64 child `sha256:de25a06efc5cce17cf4e97a8064c6446ad8abc8d209072e92afe54855b61f26c`, config `sha256:e742e81029c8ec916edf83297a8effd1ffeae690fcb25bd0f06fb6597be84cf7`; see `/private/tmp/foundry-image-publish-20261120232012/index-reconciliation.json`; independent artifact acceptance passed |
| Source compatibility | Main `4274e77` runtime/build inputs equal the reviewed candidate; public candidate `40dd0c9aa4c0af74b532cf87655ed5e767ac19ee` also has exact runtime equivalence, independent public-content approval and all seven PR CI checks passed; its guarded merge remains separate |
| Native capacity | Reviewed 44-memory/four-optional-Table full-runtime experiment and approved amendments in the azure-large-intake worktree; execution and independently accepted receipts remain pending |
| Registry and pull identity | `/private/tmp/foundry-release-registry-inventory.json` and publisher-role receipt; existing registry, admin disabled, runtime AcrPull observed; one published/reconciled artifact, fresh production pull acceptance pending |
| Observability | `/private/tmp/foundry-observability-inventory.json`, `foundry-observability-schema-query.json`; existing Log Analytics workspace and action group, no completion events in the discovery window, no new operational alert acceptance |
| Query semantics | [Completion log contract](../../operations/completion-logs.md), corrected KQL `/private/tmp/foundry-completion-corrected.kql`; finite-cost filtering and deduplication were synthetic-query tests, not deployed ingestion |
| Maintenance controls | [Production deployment](../../operations/production-deployment.md); ARM ETag/conditional-write semantics unverified, so one coordinated writer and pre/post exact-state guards are mandatory |

The accepted final af account estimate was USD69.9991225 remaining and USD59.9991225 spendable, with zero reservations; the original four groups were unchanged. These are past configured-price ledger observations, not Azure billing balances or permission to reseed. Refresh all five groups, policies, membership, cycles, reservation/canonical debit counters and active-worker identity at every financial stage. Retain the original configure failure, G2 upstream401 and all consumed packets.

## Budget, cycle and provider inputs

The new-inference test ceiling remains USD0.10. Retained prior allocation is USD0.031584; new maximum is USD0.068416. Historical unknown USD1 remains separate. Consume worst-case configured-price liability before each attempt and never refund retained test allocation merely because observed usage is lower or a request failed. Include every possible upload under the frozen retry/failover policy. Do not spend against a guessed Azure balance.

The day21 runtime cycle starts at 00:00 UTC. Inspection time was November20 23:18:47 UTC, so the next boundary is November21 00:00 UTC. Every finance/inference packet expires at least600 seconds before the earliest affected next-cycle boundary; no stage may start without its complete execution/cleanup/query allowance before that expiry. Later stages require a fresh baseline after normal runtime rollover. The test ceiling does not reset at midnight. A changed ledger caused by actual normal rollover must be separately verified, never forced back to the previous snapshot.

Read exact current pools/provider surfaces/deployments, streaming flags, prices and media liability from the preserved configuration before selecting paid cases. Sol/Luna already qualified in core recovery; Astra/Terra/MAI remain unqualified. Anthropic configuration is nonstreaming only; MAI is one-image, nonstreaming and positive-per-image priced. Do not infer a provider family from a model nickname or alias an unavailable model to another. Embeddings and disabled-subscription routes are unavailable unless current deployment metadata and exact model acceptance establish otherwise. No new model deployment, billing-resource move, secret rotation or provider overload is part of this plan.
