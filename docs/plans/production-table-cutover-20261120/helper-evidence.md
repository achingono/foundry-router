# Pure G2 helper candidate

The staged plan and its independent review were read before implementation. New
`scripts/quality/production_table_cutover.py` contains pure arithmetic, proposal and
comparison helpers only. It contains no CLI entrypoint, network dispatch, secret
write, Table row creation or operational recovery framework.

`canonical_seeds(snapshot, expected_groups)` requires exactly four canonical
groups, zero active reservations and nonnegative inflight residue at most USD1e-12.
It subtracts the residue with Decimal arithmetic before flooring to six places,
checks nonnegative/allowance bounds, and reads canonical remaining rather than
available credit or backend mirrors. `seed_json` emits reviewed decimal amounts as
numeric JSON without float conversion.

`maintenance_pools(values, original_model, selected)` retains every original setting
and pool/price entry while adding two uniquely named, streaming-enabled,
single-backend pools from the chosen original Azure Responses model. They must
resolve to different metered canonical groups; their prices copy the original
model's exact configured pricing. Full settings validation is reused.

`initialization_template` produces a raw template-only proposal for exactly the
nine approved state/table/identity/seed/model/pricing/retry settings, min1/max1.
Seed/model/pricing entries remain secretRef-only and resolve to identity-backed,
version-pinned definitions. Image, resources, other environment entries, volumes,
scale fields and all app configuration remain preserved. `verify_template_proposal`
rejects differences from that exact proposal. `restoration_template` copies exact
original model/pricing/retry entries back while keeping Table settings and the
new seed reference; an originally absent retry entry returns to absence.

`verify_initialized` recomputes seed arithmetic and compares four-group policy,
allowance, cycles, loaded seed and remaining estimates, zero reservations and new
debit/recovery counters. Old memory counters remain historical.
`verify_restored` compares post-call canonical financial continuity, policies,
cycles and independently bound effective configuration/environment expectations.

Measured checks: **41 focused tests passed; 100.00% line coverage** (156 statements),
Ruff, formatting and focused Mypy passed. Tests cover floor/residual precision,
finite/bounded amounts, canonical group identity, original provider/pool/price
preservation, temporary routing isolation, raw proposal/reference allowlists,
original reference restoration, incomplete/drifting initialization and no seed
reload across restoration/restart.

Frozen hashes:

- Helper: `bfe73ee41ef36b8ed3d1d642cabc9ceb5b3a0996163db4f6a4452d29dc517223`
- Tests: `2e6a8131e4e9e1aa7cec5fbfe54d8fb45e1787cdc3df6e2a0c89c1c6927b7865`

G1, legacy helpers, runtime and pyproject were not edited. No Azure/provider call,
production mutation, seed write or allocation occurred in this authoring task.
Writer absence, identity/resource access, empty tables, snapshot freshness, budget,
operation consumption, actual G1 completion and the exact cutover packet are
coordinator gates. Full verification and independent implementation review remain
required before live use; these local predicates do not establish deployed behavior.
