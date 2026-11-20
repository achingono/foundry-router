# G2 whole-table scan implementation evidence

**Implemented; live Table emptiness remains unverified.** The approved
[scan amendment](scan-amendment.md), frozen plan SHA256
`3c150c245a17bdac007d564e5e08c631e62d135d1a14854434e31b69163e0931`,
is implemented only in the new narrow scan module and its unit tests. The parent
owns exact-packet approval, no-writer observations, role propagation and every G2
mutation/provider operation.

The plan's recorded digest identifies its reviewed version before subsequent
whitespace-only end-of-file normalization; executable source was unchanged.

The fixed source is byte-identical to the approved design. It uses the production
UAMI only after exact ACA app/client/boot/PID1 checks, scans unfiltered SDK pages
through exhaustion with zero retries and fixed time/page bounds, and emits bounded
redacted records. It never initializes or writes a table. The complete command is
built from fixed compressed source and validated public argv; raw and URL-encoded
lengths must each remain strictly below 2,048 bytes for the actual packet.

The collector preserves terminal CR/LF framing across read chunks, bounded output,
natural CLI exit zero within 60 seconds and owned local process cleanup on failure.
The observation function shares existing G1 pacing, checks raw ARM identity and
the current replica/container generation before launch and after the independent
probe, and creates immutable invocation/closure/hash-linkage artifacts. The
unchanged G1 remote probe and transport validators independently verify original
child disappearance and no nonce-bearing survivors. Receipt validation rejects
incomplete, changed, duplicate or negative evidence, including semantic probe
failure when its rewritten hashes otherwise match. No G1 loader/program/source pin
was weakened or monkeypatched by the implementation.

The parent-supplied packet uses the unchanged G1 `source_binding` plus separate
`scan_source_binding()`. Its exact `table_scan` object has:
`endpoint`, `credit_table`, `health_table`, `client_id`,
`uami_resource_id` and `uami_principal_id`. Existing structured snapshot instance
fields include the current `generation`; top-level `app_id` and `immutable` bind
the current raw ARM parent. Full production models/aliases remain intact. Scan
receipt success is a sequential, time-bound service observation under the parent's
no-writer premise, not an atomic cross-table guarantee or a production cutover.

Measured local verification, November20:

- **620 focused and dependent tests passed** across the new scanner, G1 capsule,
  existing snapshot helper, pure cutover helper and legacy recovery/continue/
  finish/resume suites.
- New scanner coverage: **100% of 283 statements**.
- Ruff, formatting and focused Mypy passed; final diff whitespace checks passed.
- Two native local POSIX PTY subprocess cases passed natural exit zero, including
  CRCRLF framing. Their payloads are controlled synthetic records.
- Exact embedded source tests exercise unfiltered continuation exhaustion,
  nonempty later pages, page65 refusal, identity/instance/expiry drift, no retries,
  timeouts, SDK/auth/close errors and redacted output with mocked SDK/proc state.
  They are not live Azure, managed-identity or provider verification.
- Existing Python/SDK deprecation warnings were reported, with no test failure.

Frozen implementation hashes:

| Artifact | SHA256 |
| --- | --- |
| `scripts/quality/production_table_scan.py` | `7dbd0fbf1a9cce3f622b767adbe447982e1c3a72b89463e71e2dcf2d9ad3ed66` |
| `tests/unit/test_production_table_scan.py` | `0bbbe5c7e1c125346b0469da3d79aee868e3a119bd12c77f361f68ca59003610` |
| Fixed `SCAN_PROGRAM` | `aafdd2d5a3ee5ac09f20a57cc1b326f3f73e5a1ff536632fd228b4de0a60df2f` |

Measured fixed launcher remains **1,442 raw bytes / 1,562 URL-encoded bytes** before
the actual packet argv. The builder checks the completed command; these base
measurements alone do not approve a live command.

Verified unchanged source hashes:

| Existing source | SHA256 |
| --- | --- |
| G1 capsule | `1241647496fcbc0411abb8923c4739748dc9d9a753ada1281345a1507cfe9c86` |
| Snapshot helper | `f34421bd0d819457558af80dc548ba7520bd7c49189d0796e26396df12808541` |
| Historical recovery | `e3c47d6c7b7634c5578032df06795d4363205804f475d58d80f4560e7c8b6f45` |
| Historical continuation | `a2b3e20c24141528ff92560c9675eebb6289a29339bb51257ea16566724280ee` |
| Historical finish | `a6dc898566616c846000b7a3a1f6df9d52b5d8a8dc127b4308b1353465263231` |
| Historical resume | `f5244b2a91024d32d4ebfb0f201f512051f1c7e2961b04f9457dd3ed3fa2d999` |

No existing G1/helper/pyproject/runtime source byte was edited in this turn. No
live Azure/provider request, table/role/secret change, ingress operation, restart,
historical artifact write or allocation occurred. Unknown historical USD1 and the
remaining aggregate newly authorized USD0.10 allowance are unaffected.

Independent frozen contextual review, full applicable repository verification,
Sonar and any applicable build remain coordinator gates. Actual G1 completion and
fresh G2 exact-packet review precede production effects; successful local scan
tests do not close those gates.
