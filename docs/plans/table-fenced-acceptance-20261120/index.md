# Table acceptance: decision before execution

**Recommendation:** use a new trusted maintenance procedure for the core Table gate if the intended deliverable is the production router. Keep public DENY throughout, execute four fixed loopback cases, independently prove their child exits and Table settlement, then perform one quiescent restart. Reserve at mostUSD0.10 locally for these four new cases and retain the entire unknown historicalUSD1 allocation. This avoids creating gateway/VM infrastructure solely to prove core accounting.

This requires an explicit scope determination because the approved watchdog design demanded an unprivileged runner, dedicated internal environment, independent gateway and protected replay ledger. Trusted exec tests do not satisfy those guarantees and cannot be called watchdog completion.

| Choice | Result and tradeoff |
| --- | --- |
| Core Table acceptance uses trusted maintenance testing | New reviewed core G1 procedure on the existing Table app; permanent public DENY and exact paid-call/accounting/child-exit controls. The adversarial watchdog remains deferred/unverified. Production migration, payloads and scaling follow their existing gates. |
| Original watchdog remains required for completion | Continue the dedicated private-environment/gateway design, select and evidence the Linux host/role/secret/egress/termination contract, then implement and validate it before its G1 execution. Trusted loopback results can be supplemental only. Larger implementation/infrastructure scope; no exact deployment footprint or cost is currently approved. |

The precise question is whether **trusted maintenance testing may replace the adversarial watchdog as the core Table acceptance method, leaving that watchdog deferred**, or whether completing the original watchdog is part of the required finish/deploy outcome. A broad instruction to finish is not recorded as an explicit waiver. The coordinator should resolve this once from direct user evidence; routine approved actions should not repeatedly ask for confirmation.

## Reviewable procedure

- [Inputs and assurance boundary](inputs.md)
- [Ordered activities and failure handling](activities.md)
- [Outputs and evidence scope](outputs.md)
- [Exit criteria](exit-criteria.md)
- [Risks and open decisions](risk-register.md)
- [Evidence and accounting disposition](evidence.md)

**No executable, source/tests, live configuration, inference, allocation, restart or deployment was performed by this plan author.** Independent plan/code/exact packet review remains required after the scope decision. A missing or ambiguous remote-child identity/result/exit stops further operations and preserves liability; the local CLI exiting never proves the remote call stopped.
