# Completion recovery evidence

| Item | Observed result |
| --- | --- |
| OpenCode history | Latest matching root session November6, `ses_e4f706bc4ffedOtgIYdZGKVUSu`; independent scout queried local SQLite read-only. No newer project session found before this task. |
| Repository baseline | HEAD d6a26d0; pre-existing draft preserved. Focused watchdog pytest stopped at SyntaxError supervisor.py:275; no tests ran. |
| Production ARM | November20 fresh query: pricing-20261029, known immutable image, memory/min1/max1, 0.25CPU/0.5GiB, unrestricted ingress, provisioning Succeeded. No deployment performed. |
| Private prerequisite | Original handoff G1 prepared.json missing at specified temporary path. No mutable history reconstructed. |
| Planner availability | Muse request returned HTTP402 before writes; Sol fallback disclosed, consistent with current user routing. |
| Docker | Server reachable, Docker Desktop29.9.3, via approved read-only command. |
| Plan review | Pending; no source changes authorized by reviewer yet. |

Read-only resource collection is not application health/inference proof. No secrets, raw prompts or model outputs are included here. Further verification and live gates remain outstanding.

## Recovery implementation and final checks

- [Initial plan review](plan-review.md): independently approved syntax/format increment.
- [Verification amendment](verification-amendment.md) and [review](verification-amendment-review.md): independently approved read-only Protocol compatibility and Docker ownership corrections.
- [Independent deep review](implementation-review.md): no actionable Critical/Major findings in the recovery delta; existing watchdog draft is not approved by this result.
- Syntax repair applied in supervisor.py; protocol fields now read-only properties matching frozen SupervisorConfig. The surrounding untracked implementation was preserved.
- Original Docker test execution was rejected by automatic approval review because unconditional shared-name cleanup could delete an unrelated container after startup collision. The reviewed replacement uses unique image/cidfile/random loopback port and validated owned-CID cleanup. Its execution was subsequently approved and passed: **1 passed**.
- New ownership tests cover failed startup and TimeoutExpired with valid, invalid and missing CID files, plus successful owned cleanup/port discovery. Focused full-flow tests: **20 passed, 1 Docker test deselected**.
- Final complete non-Docker suite after source/test changes: **3,309 passed, 25 skipped, 1 deselected; runtime coverage90.45%**. Earlier verification spanning edits is superseded by this final run.
- Final repository Ruff and format checks pass; Mypy passes76 runtime files and15 watchdog/operator files.
- Focused watchdog tests after syntax repair: **143 passed, 4 Linux-only skipped; entire package coverage65.42%**. This is an inherited incomplete-draft gate, not an80% pass; no operational watchdog release is asserted.
- `scripts/quality/sonarqube-scan.sh` remains absent: N/A, no scan pass claimed.
- [Current state](current-state.md) records current ARM/runtime/health observations and missing historical artifacts. Production was not restarted or redeployed; no provider inference was issued.

The local Azurite check is being completed separately because no emulator was initially running. The25 full-suite skips include emulator and Linux-only checks; they are not live Azure evidence.

## Local Table emulator verification

Independent evidence verifier ran all three Azurite integration files: **18 passed**.
It verified port10002 was unused, used cached image digest
`sha256:830430c1da1a2d537e08f3e6764dd1f5ae00cf0346bcaf625b968ec3f0971fd5`,
in-memory persistence, disabled telemetry, tmpfs data and localhost-only binding.
Cleanup stopped/removed only the exact owned container ID. Port10002 was clear
and the fixture reported no emulator afterward. No live Azure resource or provider
request was involved. These18 tests resolve the emulator skips for this verification
pass; Linux-only watchdog/other conditional skips are still disclosed.

## Incremental source control and remaining decision

Commit `003f6ff` contains only the reviewed Docker test ownership fix and its regressions. It is local and unpushed; no deployment pipeline was triggered. The supervisor syntax/type repair remains in the existing untracked draft, and all unrelated changes remain preserved. This does not commit or bless the incomplete watchdog wholesale.

A [decision-ready Table acceptance proposal](../table-fenced-acceptance-20261120/index.md) received independent review as a choice, not implementation/live approval. The coordinator asked the user whether to finish the core router with trusted permanently fenced maintenance testing and defer the experimental watchdog, or retain the original isolated watchdog as a deployment prerequisite. The old design's operator/runner isolation requirement must not be silently waived. No response or deployment is claimed here.
