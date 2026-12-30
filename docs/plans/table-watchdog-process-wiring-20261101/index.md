# Linux Watchdog Broker: Read-Only Feasibility and Design Investigation

## Companion documents

- [Inputs](inputs.md)
- [Activities](activities.md)
- [Outputs](outputs.md)
- [Exit criteria](exit-criteria.md)
- [Risk register](risk-register.md)
- [Evidence](evidence.md)

## Status and authorization boundary

This is a **plan-only amendment** for a non-deployment, read-only feasibility
and design investigation. The user direction recorded for 2026-11-06 is to defer
watchdog restart initiation and investigate the Linux broker direction. This
direction is not approval to conduct the investigation until this exact plan has
passed the independent pre-investigation review below; it is not approval for
implementation, host changes, process experiments, Azure activity, or
deployment. No current approval is claimed.

The prior independent review, session `ses_e4f56ba15ffeKkzHDYgoEPC34s`, returned
**CHANGES REQUESTED**. That review is not approval of this revised investigation
plan. The watchdog remains **Partially implemented locally** and disabled for
operational use. Restart and ARM initiation remain unavailable and fail closed.

## Exact scope

After an independent reviewer approves this exact plan with no unresolved
Critical/Major findings, the next phase may only read documentation and
published technical sources and produce a cited feasibility/threat-model/design
report. It may not run Linux processes or tests, perform privileged experiments,
change host configuration, modify code or infrastructure, contact Azure or a
provider, deploy, restart, or make network/identity/secret changes. The target
Linux host and its kernel/service-manager baseline are currently unknown.

The investigation is to determine whether a safe host contract is even
plausible, not to select or claim a proven implementation. In particular,
namespace-mapped broker/control/proxy UIDs plus retained `CAP_SETUID` and
`CAP_SETGID` cannot be treated as role separation: a compromised broker able to
switch identities could potentially read role secrets or bypass UID-based egress
policy. The report must assess a **candidate staged capability lifecycle** in
which the broker performs only fixed child setup, then irreversibly drops
`CAP_SETUID`/`CAP_SETGID` before accepting IPC. It must establish what signal
authority remains after that drop and analyze actual user-namespace, kernel,
filesystem, and network behavior. This is a hypothesis to investigate, not an
assumed-feasible design. Neither UID separation nor this candidate proves secret
isolation or egress enforcement.

## Required investigation questions

The cited report must cover the evidence list in [outputs](outputs.md), including
pidfd acquisition/signal/wait semantics; UID/GID and user-namespace mappings;
`SO_PEERCRED` interpretation and socket activation; candidate kernel and service
manager requirements; descendant containment; broker-loss cleanup and
independent exit observation; startup assertions; target-host uncertainty;
egress and key protection; and a threat model. It must distinguish documented
semantics, host-specific unknowns, assumptions, and proposed tests. A source
citation is required for every externally sourced technical claim, with source
title, publisher, URL or repository path, version/revision and access date.

## Gates and later work

1. **Before investigation:** an independent reviewer/session approves this exact
   read-only feasibility plan. Until then, no investigation activity is
   authorized.
2. **After investigation:** if the report supports further consideration, first
   document a concrete target-host contract (including kernel, service manager,
   namespaces, identities/capabilities, IPC, lifecycle, egress and key
   protection). This report does not select that contract.
3. **Before any broker implementation:** create a separate exact implementation
   plan based on the documented host contract and obtain an independent review
   and explicit approval of that plan. This plan does not pre-authorize
   implementation or experiments.
4. **Linux process experiments:** not authorized here. If later needed, they
   require documented host suitability, a separate exact experiment plan, and
   separate explicit approval. No privileged experiment may be inferred from
   approval of this feasibility plan.
5. Any host installation, configuration change, Azure/live activity,
   deployment, restart, or provider call requires its own explicit authorization
   and applicable review. None is granted here.

## Explicitly out of scope

- Broker/launcher, watchdog, protocol, or test implementation; running Linux
  processes or process tests; privileged experiments; host configuration or
  filesystem/network changes.
- Azure/ARM, provider traffic, resource creation/validation, deployment,
  restart initiation/proof, G1 acceptance, or Table/production cutover.
- Claiming the proposed broker direction is feasible, that UID-based egress or
  secret isolation is established, or that any future design provides a bounded
  termination guarantee.

The future full-watchdog deadlines, supervisor-abort, EOF/settlement and IPC
requirements remain deferred blockers as described in the [watchdog protocol](../table-ingress-watchdog-implementation/protocol.md).
