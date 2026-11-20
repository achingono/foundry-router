# Production Table cutover evidence

Plan authored November20 from current ARM/runtime observations and existing migration mechanics. G1 is in implementation; no production mutation, allocation, rowcreation, seedwrite, restart or cutover has occurred.

Fresh storage observation: HTTPS-only, TLS1.2, shared-key accessfalse, StorageV2/LRS/eastus, existing Table endpoint, network defaultAllow. Private identifiers will be bound in the exact packet.

Current repo quality evidence is in [completion recovery](../completion-recovery-20261120/evidence.md):3309tests,90.45%runtimecoverage,Dockerpass,18Azuritepass. This is not verification of any future migration helper extension or live cutover.

Independent staged preparation/development review: approved; see [plan review](plan-review.md). Exact resource/implementation packet: pending actual G1 result and fresh preparation. Unknown previousUSD1 liability retained; new overall test budgetUSD0.10 must include G1 and subsequent paid acceptance reservations rather than allocating fresh full budgets per phase.

## Read-only resource preparation

Existing table module compiles and lints. ARM validation of proposed production tables and table-scoped runtime grants returned Succeeded. ARM what-if returned Succeeded with exactly four Create changes: two new tables (`frproductioncredit20261120`, `frproductionhealth20261120`) and their two scoped role assignments; existing resources were Ignore, with no Modify/Delete. Current account list confirms neither proposed table exists. No resources were created.

The runtime UAMI/client/principal were discovered from current production ARM. The built-in Storage Table Data Contributor definition was queried and matched the existing module. Private compiled template/parameters/what-if remain outside the repository for exact packet review.

Fresh effective production settings:22backends/14models, quota backend memory, divisor1, configured local quota limits empty, telemetry disabled; intake/shutdown30seconds. This is material to the later scaling plan: do not invent upstream quota values or claim a local quota policy exists. Shared credit/health and upstream-provider throttling semantics must be distinguished from optional configured router quota admission.

The current production vault uses RBAC. A read-only effective-permissions query returned vault data actions covering secret writes for the current operator; no additional operator grant appears necessary. No secret was written and no role assignment was changed. Actual unique secret/version creation remains an approved cutover-stage operation.

Fresh read-only pool inspection found `gpt-6.1-sol` is streaming-enabled and has exactly two Azure candidates, one in each of the `fs-openclaw` and `fs-swarm` canonical accounts. Both use the matching physical deployment. The current configured price is USD5/million input, USD15/million output and USD0.20/million cached input. At the capsule's 64-input/128-output bounds, the price-floor reservation is USD0.00224 per case and USD0.00896 for four cases; the final packet must also take the maximum with its computed local estimate. Original model/pricing/seed settings are secret references, and the app has 17 secret definitions. These are discovery observations, not authorization to mutate a particular unreviewed body or proof of live acceptance.


## Dedicated production resources created and reconciled

After independent G1 acceptance, fresh identity, target absence, unchanged parent settings and exact template/parameter/what-if hash checks passed. Independent review approved exact create proposal SHA256 `374a4e9c55c9eb5258e15cfb997a9bdd0404e9a0027d1904086e7800158bdf8e`, including deployment name `fr-prod-tables-20261120`. A persistent create-only marker preceded the single Incremental deployment; Azure reported Succeeded.

The initial postcheck used unsupported Azure CLI `role assignment list --scope ... --all` together and stopped after deployment. The command log confirms: “group or scope are not required when --all is used”. No deployment replay occurred. Subsequent read-only reconciliation verified both dedicated tables, exactly one intended Table Data Contributor grant per table for the existing production runtime identity, unchanged storage parent and unchanged production configuration. Receipt SHA256 `56676906e9db2bead46fb629000316de394ebda821f88d0d8b0cc51479c40be6`, stored privately under `20261120-production-tables` in the persistent acceptance directory.

Whole-table emptiness through the runtime identity is still pending. No seeds, app secrets, ingress, production revisions or Table initialization were changed by this resource operation. Production remains memory/min1/max1. The [fixed batch amendment](batch-amendment.md) has [independent implementation approval](batch-review.md) to reduce exec connections during later paid tests.
