# Linux Broker Feasibility Plan Evidence

## Evidence log

| Item | Reference | Notes |
|---|---|---|
| Starting working tree | `git status` before editing | Pre-existing unrelated tracked modifications and untracked watchdog source/test files were present. The plan revision touched only the seven existing documents in this folder; those other edits were preserved. |
| Independent re-review | Session `ses_e4f56ba15ffeKkzHDYgoEPC34s`, model `azure/gpt-6-astra#low` | Exact verdict: **CHANGES REQUESTED**. Coordinator verified hashes; reviewer did not independently hash the reviewed files. This is not approval. |
| Re-review Major finding 1 | Same re-review session | The plan retained namespace `CAP_SETUID`/`CAP_SETGID` while mapping broker/control/proxy UIDs. A compromised broker could switch identities, read role secrets, and bypass UID-based egress controls; claimed role separation was therefore false. The revision now treats staged capability dropping as a candidate to investigate—not a proven design—and requires analysis of residual signal authority, kernel/user-namespace/capability behavior, filesystem/network confinement, startup assertions, and future adversarial tests. |
| Re-review Major finding 2 | Same re-review session | Kernel, service manager, namespaces, `SO_PEERCRED` mapping, descendant containment, broker-loss cleanup, and startup checks were not selected or proven; therefore the plan could not authorize broker implementation. The revised phase is read-only feasibility/design research only. Implementation waits for an evidenced host contract, a separate exact implementation plan, and independent review. |
| User direction | Current task direction, 2026-11-06 | Defer watchdog restart initiation and investigate Linux broker direction. This is not current approval for investigation before its review gate, nor approval for implementation, experiments, host changes, Azure/provider activity, or deployment. |
| Scope revision | This plan folder | Changed the next-phase objective to read-only, non-deployment feasibility/design research, with independent review required before investigation. Added exact research questions, citations, threat model, stop conditions, future-only tests/startup proposals, and separate host-contract/implementation/experiment gates. |
| Actions in this revision | Current task | Plan writing only. No code, infrastructure, tests, Linux processes/experiments, privileged actions, host changes, Azure/provider calls, deployment, or restart were performed. No feasibility or security property is claimed established. |
| Feasibility-plan review | Session `ses_e4f56ba15ffeKkzHDYgoEPC34s`, model `azure/gpt-6-astra#low` | **APPROVED** for read-only feasibility research only; no Critical/Major blockers for that scope. Coordinator verified the reviewed hashes before and after review; the reviewer did not independently hash files. No implementation, experiments or deployment approved. |
| Restart, watchdog/G1, Azure, Table cutover | [Index](index.md), [risk register](risk-register.md) | Remain separately blocked; no restart/ARM initiation, live traffic, deployment or cutover is authorized. |
| Read-only feasibility report | [Investigation report](investigation-report.md) | Completed on 2026-11-06 after the recorded exact-plan approval. Published Linux man-pages 6.19, systemd 262 documentation, upstream Linux source at revision `f66469d9905b39d2c260a15d7d6db450f4db67c1`, and repository references were read. The report distinguishes generic documented semantics, a revision-pinned source observation, assumptions, and unresolved host facts; no host was chosen or validated. |
| Independent report review | Session `ses_e4f166115ffe17Tzj80tD1KqK9`, model `azure/gpt-6-astra#low` | Initially **CHANGES REQUESTED**: one Medium finding that suspension must unconditionally terminate the session. The corrected report passed re-review; the coordinator verified its hash before and after review. The reviewer could not independently fetch primary sources or hash the report. |
| Research actions and boundary | Current task; [approved plan](index.md) | Read-only documentation/repository inspection and report/evidence writing only. No source/test/host/service/permission/network-policy/secret changes, process experiment, privileged action, Azure/provider activity, deployment, or restart. No live-host, Azure, provider, G1, or cutover evidence was collected. |
| Target-host decision | Current user response | No Linux target has been selected. Broker implementation remains blocked until a suitable host is identified and its contract is evidenced and independently reviewed. |

## Investigation evidence collected

The [report](investigation-report.md) cites external factual claims to sources
with title, publisher, URL, available version/revision, and access date
(2026-11-06). The research found:

- pidfd APIs can identify a process without PID-reuse ambiguity and support
  separate signal and exit observation, but a successful signal request is not
  proof of exit; signal permission and child-reaping relationships still matter;
- retained `CAP_SETUID`/`CAP_SETGID` is incompatible with claiming UID/GID alone
  isolates mapped roles. Dropping those capabilities before IPC is only a
  candidate; post-drop `CAP_KILL` scope, same-UID permission and independent
  exit observation are not resolved for an unknown namespace topology;
- `SO_PEERCRED` values are namespace-relative in the inspected upstream kernel
  source revision. The generic man page does not define the target host's
  namespace mapping. systemd socket activation passes descriptors and does not
  by itself establish application peer authorization;
- PID-namespace-init and systemd/cgroup cleanup are conditional on exact process
  placement and effective host configuration; broker loss alone proves no
  descendant cleanup;
- UID separation, filesystem permissions, no-new-privileges, and network
  namespaces do not by themselves establish key/FD isolation or per-role egress;
  the report identifies inherited activation sockets and descriptors as explicit
  future review items;
- a threat model, stop conditions, and startup/adversarial checks were proposed
  for a separately approved future phase only. They were not executed.

No target-host evidence has been gathered. The report is generic feasibility
research and cannot prove that an unspecified host meets a safe contract.

## Evidence interpretation and gates

The prior verdict was **CHANGES REQUESTED**. The revised read-only feasibility
plan received independent approval as recorded above; the reviewer did not
independently hash the files. The approved read-only research scope is now
completed and reported. The plan review approved the research scope, not the
report's conclusions; the separate corrected-report review and its limitations
are recorded above. This does not resolve host-specific questions. Any recommendation to proceed must first be
followed by a separately documented,
evidenced target-host contract and independent review. Broker implementation
requires its own exact plan and independent approval. Linux process experiments
require documented host suitability, a separate exact experiment plan and
separate approval; this plan does not pre-authorize them.

The source-backed report is documentation research only. No host validation,
process experiment, implementation, or operational result is claimed. The
watchdog remains **Partially implemented locally** and disabled for operational
use. Restart commands and all ARM initiation remain unavailable/fail closed;
Azure feasibility, G1 acceptance and Table/production cutover remain separate
blocked gates.
