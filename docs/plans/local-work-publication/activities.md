# Activities

1. Compare local and remote snapshots, separating local-only work from remote-only material and equivalent or conflicting changes. Preserve remote-only files and privacy rules.
2. Copy local-only code, tests and documentation into the remote-based checkout; merge shared-file changes rather than overwriting remote work. Keep private account, resource and billing data in ignored operator-local files. Do not publish old commits.
3. Independently review the candidate for functionality, privacy, unsupported claims and lost remote work. Run focused and full tests, lint, formatting, typing, documentation-link validation and applicable build checks.
4. Commit sanitized changes logically and fast-forward push; preserve the existing local branch and its private history.

Frozen source: `8b3a7eb036b017aa1e303ebe8eb20b615b7bb843`; remote base: `76de322410987a227f8e003b6ec52f9e54d010bf`. Use [path inventory](inventory.md) to make every disposition explicit. Preserve remote-only privacy, public-release and CI material. Do not merge or cherry-pick private history. No live Azure operation is authorized by this publication task.

Run focused added-operator tests and full suite with at least 80% coverage, lint, formatting, mypy, applicable Docker verification, documentation links and claim review. Run the Sonar script if present; otherwise record it as not applicable. Run independent deep review. Scan both the complete final tracked tree and every outgoing commit for private identifiers, balances and credentials before pushing.

## Operator privacy refactor

Replace historical production liability constants and predecessor identities with a required ignored `operator-policy.local.json` at preparation. Validate exact keys, duplicate-free JSON, finite nonnegative monetary values excluding booleans, a positive limit, bounded retained liabilities and `new_reserve + retained_prior <= limit`. Keep historical unknown liability distinct. Bind the policy values and digest into the private prepared packet and exact independent approval; execution reads only the frozen packet, never a mutable policy file. Preserve consume-before-dispatch, aggregate ceilings, no-refund accounting, expiry, predecessor verification and single-use semantics.

`production_table_batch.py` requires and freezes the policy; `table_fenced_acceptance.py` validates frozen budget values; `table_batch_completion.py` derives retained values from the authenticated predecessor packet and emits no historical numeric fallback when evidence is absent. Externalize historical predecessor run IDs, directories, windows and approval/artifact hashes rather than deriving expected hashes from untrusted artifacts. Reject missing or changed policy/predecessor data before effects. Tests use explicitly synthetic policy and exercise missing/invalid values, tampering, understated retained liabilities, overflow, predecessor mismatch and interrupted/consumed stages. No live Azure operation is permitted in this publication task.
