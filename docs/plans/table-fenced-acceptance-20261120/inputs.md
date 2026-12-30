# Permanently fenced Table maintenance acceptance inputs

**Status: Proposed amendment for independent review; no implementation or live execution approved by this artifact.**

## Required inputs

| Input | Source / owner |
| --- | --- |
| Current objective | User direction on November20 to finish/deploy; coordinator must retain the actual scope and prior security requirements |
| Core Table gates | [Table production exit criteria](../table-production-autoscaling/exit-criteria.md), G1 before G2; G3 payload and G4/G5 scaling remain subsequent gates |
| Prior security decision | [Watchdog design](../table-ingress-watchdog-20261030/design.md), [design review](../table-ingress-watchdog-20261030/design-review.md), [G1 rejection](../table-production-autoscaling/g1-ready-finish-resume/evidence.md) |
| Latest research | [Broker investigation](../table-watchdog-process-wiring-20261101/investigation-report.md): no host contract or operational proof |
| Current-state discovery | Coordinator November20 ARM/replica snapshots: production memory/one,14 model pools/four accounts; isolated current image Table/one, two single-candidate models, no reservations, November cycle at100 per test group |
| Image/source binding | Current immutable digest and full runtime source/dependency manifest, with exact executable/helper hashes; fresh discovery supersedes old prose |
| Configuration / provider binding | Existing app, model/backend/price/cycle maps, secretRef version and effective environment hashes; selected test resource disjoint from production inference hosts; secrets stay in memory |
| Durable fresh program | New non-ephemeral operator-owned directory, exclusive run ID, separate four-call allocation and exact packet; no recreation of missing historic G1 ledger |
| Independent decisions | Assurance-scope verdict, exact implementation plan/code verdict, exact executable/identity/configuration/budget verdict |

The latest current-state facts above are coordinator observations, not inspection executed in this plan-authoring session. The original private preparation/ledger directories are absent at their recorded path. Historical case1/2 are not imported as fresh passes and case3/4 are not replayed. A new cycle's100 rows do not prove historical charges were refunded correctly and must not be used to release old liability.

## Assurance decision needed before source or live work

This procedure proposes **trusted maintenance testing of core Table settlement and persistence**. It does not complete the separately requested watchdog, prove hostile-runner confinement, or validate public ingress forwarding. The prior design excludes the shared app regardless of bypass-test results and forbids the privileged operator from issuing inference. Under this amendment the trusted operator issues a fixed loopback call via exact-replica exec and holds the budget/operation ledger; those earlier constraints would be superseded **only for this new core G1 maintenance procedure** after the independent assurance verdict and an authorized scope determination.

The coordinator must determine from direct user/session evidence whether the watchdog's hostile-runner guarantee remains a required deliverable or a chosen acceptance implementation. A broad finish/deploy instruction must not be described as an explicit waiver of that guarantee. If it is still a user requirement, this plan is supplemental accounting evidence only until the precise scope decision is resolved. Otherwise an independent reviewer may approve the new core acceptance boundary within the current authorized objective. No repeated human permission is required merely because an old plan contained routine approval language.
