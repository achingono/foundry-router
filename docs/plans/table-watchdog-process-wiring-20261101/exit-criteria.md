# Linux Broker Feasibility Investigation Exit Criteria

These criteria govern only a read-only feasibility/design investigation.
Passing them does not approve broker implementation, Linux process
experiments, host changes, Azure activity, deployment, or restart.

## Gate 0 — independent approval before investigation

- [x] A reviewer in a separate model/session reviews this exact seven-document
      plan and approves it with no unresolved Critical/Major findings.
- [x] Review confirms scope is limited to reading published/repository sources
      and producing the cited report; no Linux process runs, privileged
      experiments, code/tests, host changes, Azure/provider calls, deployments,
      or restarts.
- [x] The reviewer confirms that no target host or kernel/service-manager
      baseline is assumed and that current approval is not claimed.

Until every Gate 0 item passes, investigation is not authorized.

## Gate 1 — investigation report (read-only work only)

- [ ] A cited research matrix covers pidfd acquisition, signaling, wait/exit
      observation and permissions; namespace UID/GID mapping and capabilities;
      socket activation and `SO_PEERCRED`; kernel and service-manager lifecycle;
      descendant containment; broker loss and independent exit observation;
      startup assertions; filesystem/network confinement; egress and key
      protection.
- [ ] The staged candidate performs fixed child setup and irreversibly drops
      `CAP_SETUID`/`CAP_SETGID` before accepting IPC. The report investigates
      whether signal/exit authority remains afterward and the actual kernel,
      user-namespace, capability, filesystem, and network semantics. It does
      not assume feasibility or claim that role secrets or egress are isolated.
- [ ] Threat model covers compromised broker/control/proxy, identity switching,
      secret access, egress bypass, forged/replayed IPC, descendants, process
      identity confusion, service-manager/broker loss, and host suspension.
- [ ] Each technical statement cites source title, publisher, URL or repository
      path, source version/revision, and access date. Claims distinguish
      documented general behavior from target-host-specific facts.
- [ ] Target host remains explicitly unknown; unresolved assumptions and
      evidence needed are recorded as blockers.
- [ ] Startup checks and adversarial test cases are proposals only and are not
      reported as executed. Stop conditions are explicit.
- [ ] Investigation closes without code, test execution, process experiment,
      privileged action, host change, Azure/provider call, restart, or deployment.

## Gate 2 — future host contract (separate work; not authorized here)

- [ ] Only if the report supports proceeding, a separate document identifies a
      concrete host/kernel/service-manager baseline and resolves namespace and
      credential mapping, capability lifecycle/signal authority, descendants,
      broker-loss cleanup and independently observed exit, startup checks,
      filesystem/network confinement, egress, and key protection.
- [ ] Host facts are evidenced rather than inferred from generic documentation.
- [ ] This contract receives independent review. It is not approval to implement
      or conduct process experiments.

## Gate 3 — implementation and experiments (separate approval required)

- [ ] A separate exact broker implementation plan is based on the documented
      host contract and independently reviewed/explicitly approved before any
      implementation.
- [ ] Any Linux process experiments have documented host suitability, their
      own exact experiment plan, and separate explicit approval before running.
      Approval of this plan or the future host contract does not pre-authorize
      them.
- [ ] Any host installation/configuration, Azure/live activity, deployment, or
      restart has its own explicit authorization and applicable review.

## Still blocked

- [ ] Broker/launcher implementation, process tests, and privileged experiments.
- [ ] Host configuration or filesystem/network/identity/secret changes.
- [ ] Watchdog restart authorization/initiation, ARM mutation, and restart proof.
- [ ] Full watchdog wiring, G1 acceptance, Azure feasibility, live provider
      traffic, and Table/production cutover.

No item here asserts that any host, implementation, or operational gate has
passed.

## Recorded review and decision state

| Role/event | Status | Notes |
|---|---|---|
| User direction | Recorded for 2026-11-06 | Defer watchdog restart initiation; investigate Linux broker direction. This is not implementation, experiment, host-change, or deployment authorization. |
| Independent review | `ses_e4f56ba15ffeKkzHDYgoEPC34s` (`azure/gpt-6-astra#low`) | **CHANGES REQUESTED**. See [evidence](evidence.md) for precise findings and hash caveat. Not approval of this revision. |
| Independent review of this exact feasibility plan | **APPROVED** | Read-only research only; see [evidence](evidence.md) for the session and coordinator hash-verification caveat. |
| Host contract / implementation / experiment approvals | Not present | Separate future gates; none is pre-authorized here. |
| Host deployment / Azure / restart approval | Not approved | No host installation, Azure resource/live run, deployment, restart, or cutover authorized. |
