# Read-Only Linux Broker Feasibility Activities

This is a **proposed, gated investigation only**. No activity below is
authorized until an independent reviewer approves this exact plan. If approved,
activities are limited to reading published/repository documentation and
writing the cited report described in [outputs](outputs.md). Do not modify
source, tests, infrastructure, host configuration, permissions, services,
network policy, or secrets. Do not run Linux processes, process tests, privileged
experiments, Azure/provider calls, deployments, or restarts.

## Ordered activities (only after the plan-review gate)

1. **Freeze the question and assumptions.** Record that no target host, kernel
   version/configuration, distribution, service manager, namespace policy, or
   deployment environment has been selected. Keep the user direction to defer
   restart and investigate the broker direction separate from technical
   feasibility or implementation approval.

2. **Build a cited Linux semantics matrix from read-only sources.** Research:
   - pidfd acquisition (`clone3(CLONE_PIDFD)` and `pidfd_open`), PID reuse,
     `pidfd_send_signal`, wait/exit observation, permissions, unsupported
     kernels, and what signal delivery does and does not prove;
   - user and PID namespace UID/GID mappings, capability sets/transitions,
     `no_new_privs`, and the exact effect/limits of dropping
     `CAP_SETUID`/`CAP_SETGID` before broker IPC begins;
   - whether the candidate staged lifecycle can both perform only fixed child
     identity setup and subsequently terminate/observe that child after those
     capabilities are irreversibly dropped. Identify any remaining capability
     (including possible `CAP_KILL`), same-UID permission, or other authority;
     do not assume a safe answer;
   - Unix socket activation and `SO_PEERCRED` UID/GID/PID representation across
     relevant namespace boundaries, and whether the proposed mapping can
     authenticate a specific control peer;
   - host kernel/service-manager prerequisites and lifecycle behavior, including
     namespace-init death, service restart, broker loss, and independent
     observation of child exit;
   - child/descendant containment, filesystem and descriptor isolation, key
     ownership/readability, and whether host egress rules can distinguish roles
     after any permitted identity transition.

   Prefer primary kernel documentation/man pages and the chosen service
   manager's versioned documentation. The target baseline is unknown, so do not
   present one source/version as a selected host contract.

3. **Write the threat model.** Identify assets (role keys/secrets, proxy
   sockets, host and unrelated processes, control socket, egress paths, and
   watchdog state), trust boundaries, attacker capabilities (including
   compromised broker/control/proxy, forged/replayed IPC, service-manager
   failure, namespace/credential confusion, descendants, and host suspension),
   security objectives, and residual risks. Explicitly analyze how a broker
   retaining `CAP_SETUID`/`CAP_SETGID` could switch to mapped control/proxy
   identities, access role-owned material, or evade UID-based network policy.
   Treat the staged capability-drop sequence as a candidate requiring source
   evidence and a future host-specific proof; do not claim that it isolates
   keys, restricts egress, or leaves adequate signal authority.

4. **Assess feasibility without selecting an implementation.** For every
   question, label the conclusion as documented general behavior, unresolved
   host-specific fact, assumption, or infeasibility concern. Do not resolve
   unknowns by installing/configuring a test environment or by running a probe.
   Where facts require host evidence, list the exact evidence needed and stop.

5. **Specify startup checks and adversarial tests as future proposals only.**
   Propose, without executing, assertions for kernel/syscall availability,
   namespace mappings, effective/permitted capabilities before and after the
   drop, identity and socket peer mapping, socket ownership, executable/config
   integrity, descriptor/key access, egress policy, descendant containment,
   service lifecycle, and independent exit observation. Propose adversarial
   tests for compromised broker identity switching before/after the drop,
   secret reads, egress bypass, unauthorized peer/nonce, child/descendant
   survival, broker loss, ambiguous exit, PID reuse, unsupported syscalls, and
   service-manager restart. These are **not executable steps or acceptance
   criteria** for this plan; any process experiments require a separate exact
   plan and approval after documented host suitability.

6. **Record explicit stop conditions and open decisions.** If the sources leave
   signal authority, credential mapping, containment, broker-loss cleanup, key
   protection, or egress enforcement ambiguous, report the uncertainty and stop
   before recommending implementation. Do not broaden privilege or replace
   kernel/host guarantees with a claim based on UID separation alone.

7. **Produce the investigation report and close this phase.** Use citations in
   the required form from [outputs](outputs.md), state that the target host is
   unknown, and list all unproven premises. If further work is justified, the
   next deliverable is a separately documented target-host contract. Broker
   implementation still requires its own exact plan and independent review;
   experiments require their own separate exact plan and approval.

## Review focus

- Scope remains read-only, non-deployment and non-experimental.
- Candidate staged capability lifecycle accounts for both identity-setting
  privileges and post-drop signal authority; no unsafe UID-based isolation claim
  survives.
- Citations support every technical assertion and match the cited version.
- Host-specific facts are not invented; unknowns and stop conditions are
  explicit.
- Threat model covers secrets, egress, descendants, lifecycle, and attacker
  control of the broker.
- No implementation, process experiment, host change, live Azure/provider
  activity, restart, or deployment is authorized.

## Deferred protocol reference (not authorized work)

The existing [watchdog protocol](../table-ingress-watchdog-implementation/protocol.md)
and [earlier design](../table-ingress-watchdog-20261030/design.md) describe
separate full-watchdog requirements. They remain design references and blockers;
this investigation neither implements nor validates their IPC, deadlines,
supervisor-abort, EOF/settlement, suspension, restart, or G1 behavior.
