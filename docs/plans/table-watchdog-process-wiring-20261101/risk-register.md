# Linux Broker Feasibility Investigation Risk Register

| ID | Risk / blocker | Impact | Read-only investigation response | Status |
|---|---|---|---|---|
| R1 | Target host, kernel, distribution, service manager, namespace policy and deployment topology are unknown. | Generic Linux documentation cannot prove host integration or feasibility. | Keep host-specific facts explicitly unknown. Identify evidence needed; require a separate documented host contract and independent review before any implementation plan. | Open; blocks implementation. |
| R2 | pidfd acquisition, signaling, permission or exit-observation semantics vary by kernel and lifecycle. | Wrong-target signaling, unsupported operations, or an unobserved live process. | Cite primary versioned sources for `clone3(CLONE_PIDFD)`, `pidfd_open`, `pidfd_send_signal`, PID reuse and wait/exit semantics. List target-host confirmation needs; run no probes here. | Open; no target baseline. |
| R3 | Namespace-mapped distinct broker/control/proxy UIDs combined with retained `CAP_SETUID`/`CAP_SETGID` gives the broker identity-switch authority. | Compromised broker may assume another mapped UID, read role-owned secrets, or bypass UID-based egress rules; claimed role separation is false. | Explicitly reject retained identity-switching capabilities during IPC as an established safe boundary. Investigate a candidate staged lifecycle: fixed child setup, irreversible `CAP_SETUID`/`CAP_SETGID` drop before IPC, then determine what signal authority and exit observation remain. Study actual namespace/capability/filesystem/network behavior. No feasibility or isolation claim absent host-specific evidence and future adversarial tests. | Major; unresolved. |
| R4 | Cross-namespace `SO_PEERCRED`, socket activation and credential mapping may not match the proposed identities. | Control could be misidentified or unauthorized local termination requested. | Research documented semantics and identify exact host-specific mapping questions; do not select a contract or assert authentication works. | Open. |
| R5 | Broker loss may leave a proxy or descendants alive, while lifecycle code assumes they are stopped. | Orphaned processes/sockets or false safe-state assertion. | Research namespace-init and service-manager cleanup semantics, descendant containment, and independent exit observation. List evidence and adversarial tests as future proposals only. | Critical; unproven. |
| R6 | UID separation alone may not protect keys/files/descriptors or enforce role-specific egress. | Broker or proxy compromise may access another role's material or use unauthorized network paths. | Analyze filesystem permissions/mounts, descriptor inheritance, capability transition, network namespace/firewall/service policy, and the limits of UID-scoped controls. Require source citations and actual-host evidence later; make no present claim of isolation. | Open; unproven. |
| R7 | Startup checks may fail to detect unsupported or weaker-than-expected host conditions. | System starts in a state where peer authentication, signal authority, or containment guarantees do not hold. | Propose fail-closed checks (kernel/features, mappings, capability sets, socket peer, files/FDs, egress and service lifecycle) for future review; do not execute them or treat them as sufficient until adversarially validated. | Open. |
| R8 | Research may conflate source-documented general behavior with host-specific guarantees. | Unsupported implementation recommendation or false assurance. | Cite source title/publisher/URL or repo path/version/access date; label general semantics, assumptions, unknowns and blockers separately. | Controlled by report requirements; review needed. |
| R9 | Restart-initiation race across proxy state and remote operator ARM transport remains unresolved. | A remote operator may initiate ARM after any proxy gate/deadline. | Restart authorization, commands, ARM mutation and proof remain unavailable/rejected; require a separate enforceable protocol and independent review before any future restart work. | Blocking; deferred. |
| R10 | Read-only plan could be mistaken for authorization to experiment or change a host. | Unauthorized processes, privilege use, configuration changes, deployment, or live traffic. | Require independent approval before investigation; prohibit process tests, privileged experiments, host changes, Azure/provider calls, deployment and restart. Each later experiment or implementation needs a separate exact plan and approval. | Current authorization absent. |
| R11 | Full watchdog protocol guarantees are mistakenly assumed satisfied by broker feasibility research. | Deadline, abort, settlement, or IPC failures remain undetected. | Keep protocol, phase deadlines, supervisor abort, EOF/settlement, restart and G1 acceptance as separate deferred blockers. | Not evaluated by this phase. |

## Decisions and precise blockers

- **Current phase:** read-only, non-deployment feasibility and design
  investigation only, contingent on independent approval of this exact plan.
  No source, host, process, test, permission, network, secret, or service changes;
  no Azure/provider calls, deployment, or restart.
- **Broker security:** the earlier topology retaining namespace
  `CAP_SETUID`/`CAP_SETGID` while mapping broker/control/proxy identities is not
  accepted as role separation. A compromised broker's ability to switch mapped
  identity undermines UID-based secret and egress claims. Staged capability
  dropping is a research candidate only; the post-drop signal/exit authority and
  real host confinement are unresolved.
- **Feasibility:** kernel baseline, namespaces, service manager, peer credential
  mapping, descendant containment, broker-loss cleanup, exit observation,
  startup checks, egress, and key protection are not selected or proven.
  Document the target host contract and obtain independent review before any
  broker implementation plan. Do not pre-authorize implementation or process
  experiments here.
- **Experiments:** Linux process experiments, including non-deployment local
  experiments, are outside scope. They require documented host suitability, a
  separate exact experiment plan, and separate approval.
- **Restart and operations:** restart/ARM initiation remains unavailable and
  fail closed. No watchdog-fenced G1/Table acceptance workflow, Azure feasibility,
  live traffic or production cutover is authorized by this plan.

## Independent review

The prior Astra re-review in session `ses_e4f56ba15ffeKkzHDYgoEPC34s` returned
**CHANGES REQUESTED**. It identified (among its major findings) that the proposed
retained `CAP_SETUID`/`CAP_SETGID` undermined identity-based secret and egress
separation, and that critical kernel/namespace/service-manager/peer-credential/
lifecycle prerequisites were neither selected nor proven. See [evidence](evidence.md)
for the recorded verdict, scope direction, and exact gate state. This plan
requires new independent approval before investigation.
