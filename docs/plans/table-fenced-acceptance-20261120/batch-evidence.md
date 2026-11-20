# Remaining-slot batch implementation evidence

Implementation is local only. No preparation, provider request, restart,
retirement, or production mutation was performed by this implementation owner.
The original expiry and every frozen G1/helper source remain unchanged.

The approved plan is `batch-amendment.md`, SHA256
`d7617f1734c116d4c480e9ea60e85da3f2485c5000304b419a811a8961cb3ff3`.

## First frozen candidate

- Module: `2c1c0f5264cea291ffbf77ade7d62237ebf096459236ad12a75256f3f7d7e119`.
- Tests: `321fa2e5a533c80f4847a27163a3e56676a2490d81000f973fa8438afe6387f8`.
- Embedded supervisor: `d85db5513c2abcc14b38de6673c857586eb84305cdb8b031408e798c73e8ffbd`.
- Supervisor source: 26,960 bytes; launcher: 1,257 raw / 1,365 URL-encoded bytes.

Observed local checks:

- 64 focused tests passed, including native local subprocess and PTY fixtures.
- 513 focused plus historical/helper tests passed.
- New module coverage: 626 statements, 45 missing, **92.81%**.
- Ruff, Ruff formatting, and Mypy passed for the new module/tests.
- `scripts/quality/sonarqube-scan.sh` does not exist.
- Full repository and independent contextual review are owned by the parent.

The fixtures verify saved-packet equality, source/argv binding, original allocation,
create-only consumption, partial/fsync failures without dispatch, canonical session
order, financial/configuration/counter/server/reset drift, sequential stop on first
failure, one actual outer CLI closure, independent supervisor probe, quiet-clock
ordering, ARM replacement before its only snapshot, and truthful last verified
finance during retirement. Native subprocess tests exercise timeout, nonzero exit,
capacity, duplicate JSON, and cleanup. Native PTY fixtures exercise successful
transfer and closure plus malformed/duplicate loader, wrong record order, incomplete
record, nonzero exit, and deadline refusal.

## Real-baseline capacity finding

A read-only local measurement of the recorded case0 `after` snapshot found:

- Original snapshot serialized size: 4,630 bytes.
- Compressed/base64 snapshot argument: 2,752 bytes.
- Existing per-argument bound: 2,048 bytes.

The first candidate refuses at this boundary and is **not live-ready**. The plan
requires overflow to return for review. The parent was informed; a fixed split
into two arguments was proposed while retaining the 2 KiB/item, 33 argv items,
64 KiB decoded envelope, 16 KiB transfer, fixed original child and loader sources,
and separately bound supervisor source. No capacity limit was increased and no
frozen source was revised after this finding pending the review handoff.

A fresh continuation packet still requires its own exact independent approval and
at least 1,600 seconds remaining after admission checks. A stopped or consumed
packet cannot be extended or replayed. Original case0 remains accepted only to its
recorded scope; this evidence grants no live G1 or production cut-over acceptance.

## Reviewed correction and second frozen candidate

The parent authorized the smallest fixed two-fragment correction after the
capacity finding. The independent reviewer also identified that request counters
belong to the process lifetime. The correction keeps equality during a lifetime;
a proved changed process/container generation must expose empty or zero current
lifetime request counters while canonical Table finance/configuration remains
unchanged. A positive replacement counter refuses acceptance. The original plan
file and its approved hash were preserved; these review corrections are recorded
here.

Second frozen hashes:

- Module: `f64dd8d8840c003e7740c6cc25e02fbed286ec2ad362ee2504ab81020a5818e6`.
- Tests: `15b1f14382347660c3d5a50a794429dae922b4a80a12e960f97e8dc1b336f958`.
- Embedded supervisor: `3d88fd2ce9a21a7e9d0580c944145835798090b28a17a596e76687028304ef5e`.

Real historical case0 baseline measurement now passes the existing bounds:

| Item | Observed bytes/items | Existing maximum |
| --- | ---: | ---: |
| Baseline fragment 0 | 2,048 bytes | 2,048 bytes/item |
| Baseline fragment 1 | 704 bytes | 2,048 bytes/item |
| Fixed remaining-case metadata | 448 bytes | 2,048 bytes/item |
| Supervisor argv | 21 items | 33 items |
| Decoded stdin envelope | 32,146 bytes | 65,536 bytes |
| Framed stdin transfer | 14,898 bytes | 16,384 encoded bytes, plus existing framing |
| Raw launcher | 1,257 bytes | less than 2,048 bytes |
| URL-encoded launcher | 1,365 bytes | less than 2,048 bytes |
| Embedded supervisor source | 27,132 bytes | bounded decoded envelope |

This is a local measurement using historical public/hash-only metadata, not a
fresh app observation or approved execution packet. Current preparation must
remeasure its exact snapshot/envelope before consumption.

Observed correction checks: **67 focused tests passed**, including realistic
process-metric reset and complete large-baseline reconstruction. Coverage is
641 statements, 45 missing, **92.98%**. Ruff, formatting, and Mypy passed. Existing
G1/helper file hashes still match all six frozen pins. No live effects occurred.
Final independent review and whole-repository checks remain with the parent.

## Final handoff observations

A fresh read-only comparison of `f.source_binding()` against the original prepared
packet found **81 entries exactly equal**, with no drift paths. The unchanged
Responses program and loader program also match their original fixed SHA256 pins.
The new source binding contains only the two second-candidate files, supervisor
hash, and approved plan hash listed above.

The parent reported that independent contextual review approved the corrected
candidate with no remaining Critical or Major finding, and independently ran all
67 focused tests successfully. The successful large-baseline test reconstructs
all fields from both fragments; explicit missing/swapped/oversized-fragment
negative fixtures were suggested but are not present and are not claimed here.

The final sandboxed dependent run observed **515 passed and one failed** among
516 tests. The failure was in the incomplete-output native PTY negative fixture:
after the expected `Batch transport incomplete` refusal, local process-group
cleanup returned `PermissionError: EPERM`. No successful CLI closure receipt was
written. A subsequent isolated run of that exact fixture passed. Source/tests were
kept unchanged; assertions were not broadened to conceal the environmental error.
The parent owns the authoritative full suite with required localhost/process
permissions and will record that result separately.

Implementation ownership is released to the parent with source/tests frozen at
the second-candidate hashes. No live execution window, request, restart,
retirement, or production behavior is certified by this local evidence.


## Final corrected implementation and live scoped acceptance

The historical approval binding was corrected to the two actual original files, `approval-fence-calibrate.json` and `approval-paid-restart-retire.json`; no combined original approval was invented. Final module SHA256: `4029f85f2f03b5de270057735c4cf4c383829a76ff56f48d3f72eb6586497641`; tests: `1331a81d2129d95c5ea6d2d289daa715a9572bd306b0d635b30c324d2fe3cee9`. Embedded supervisor remains `3d88fd2ce9a21a7e9d0580c944145835798090b28a17a596e76687028304ef5e`. All81 original source bindings and six helper pins stayed unchanged.

Final local checks:78focused tests,94.10% new-module coverage, Ruff/format/Mypy pass. The full original-repository suite passed3,889tests,25skips,oneDocker deselection and90.45% runtime coverage in84.12seconds (`/private/tmp/foundry-batch-history-final.log`). Independent contextual review approved the final implementation and exact continuation packet.

Continuation packet SHA256 `496a91b093693ec0c7952438aa68fdfdce28b31f4baca67a9f1e1da897152943` ran remaining cases1–3 once, retaining original case0. Batch receipt `2aba5ebd90be81ae46d0c190943020ccbc5a3f5496e03ce0eeee0f168a840528`; independent supervisor-exit receipt `85bb373c98e4ac0ce5ad82839d4b442221df03608348c35ddacf8c04a10340f2`; quiet117.264seconds receipt `71f0935974d854f693b2c25a7be87606c82fb697d9441a425e61747a0adeb793`. Case debits were0.00087/0.00078/0.00123/0.00111 USD estimates; total0.00399. Original0.01792 reservation stays retained. Five exec sessions were consumed, with no replay.

Actual restart succeeded once, but the original180-second replacement gate was not demonstrated. Separately approved later read-only reconciliation proved replacement, zero process-local counters and unchanged canonical Table finances/configuration: receipt `553a918fb5407b1f130ea73f4abf2c571d47fa271d4f507dcb821a35bc7b88e2`. The precise initial stop cause is unknown. The original restart marker remains consumed, and no `restart-passed.json` was synthesized.

The exact independently reviewed min1→0 PATCH ran once. Initial control-plane readback lag and a subsequent worker-template comparison refusal were preserved. Final ARM-only observation verified min0/max1, unchanged other configuration/identity, exact DENY/public403 and zero workers. Distinct receipt `retire-reconciled.json` SHA256 `7ffc8d164505c347782ffe25a80d86a3a51ef82a0cb02a1b4dd19f54c1c40da0` binds the original consumed retirement, proposal/body and restart reconciliation. It reports post-retirement finance as not observed and the original180-second gate as not claimed. No mutation, exec or inference was replayed for this observation.

Astra reviewer `/root/recovery_plan_review` independently validated the complete chains and accepted scoped G1 as satisfying the dependency for reviewed G2 resource preparation. This is trusted-maintenance acceptance, not experimental watchdog assurance. Production fencing, migration and scaling need their separate exact gates. See [current progress](../completion-recovery-20261120/deployment-progress.md).
