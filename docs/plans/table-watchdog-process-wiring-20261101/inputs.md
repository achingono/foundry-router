# Linux Broker Feasibility Investigation Inputs

## Required inputs

| Input | Source | Status / use |
|---|---|---|
| Repository contribution and review rules | [Root AGENTS.md](../../../AGENTS.md) | Read for this plan amendment; workflow and review gates apply. |
| Existing watchdog trust/component model and suspension boundary | [Protocol](../table-ingress-watchdog-implementation/protocol.md) | Design reference only; no process isolation, Azure behavior, or live G1 is established. |
| Prior host/watchdog design | [Design](../table-ingress-watchdog-20261030/design.md) | Design reference; does not identify or prove a target Linux host. |
| Independent re-review | [Evidence](evidence.md), session `ses_e4f56ba15ffeKkzHDYgoEPC34s` | `azure/gpt-6-astra#low`; exact verdict and findings recorded in evidence; CHANGES REQUESTED, not approval. |
| User direction | [Evidence](evidence.md) | Defer restart and investigate Linux broker direction. Does not authorize implementation, experiments, host changes, or deployment. |
| Versioned primary Linux and service-manager documentation | To be identified during the gated investigation | Required citations for documented semantics; no host distribution/kernel/service manager is selected. |

## Unknown host facts (must not be inferred)

- Target host, distribution, kernel release/configuration, available syscalls,
  namespace policy, security modules, and capability policy.
- Service manager, socket activation behavior, service identity/mapping,
  restart/cleanup semantics, and independent process-exit observation.
- UID/GID mappings; `SO_PEERCRED` representation; pidfd permissions and lifecycle;
  available filesystem, descriptor, and network isolation mechanisms.
- Egress policy enforcement per identity and protection of each role's keys and
  secrets.

No host baseline or evidence is supplied. Any fact dependent on that baseline is
an unresolved question until a separate target-host contract is documented and
reviewed.

## Required before any later implementation

- A cited read-only feasibility report and threat model, with all feasibility
  claims separated from unknown host facts.
- A separately documented, concrete host contract covering kernel, service
  manager, namespace/mapping model, capability lifecycle, peer authentication,
  descendant containment, broker-loss cleanup/exit observation, startup checks,
  egress, and key protection.
- A separate exact broker implementation plan based on that contract and its
  own independent review and explicit approval.
- If Linux process experiments are needed: documented host suitability, a
  separate exact experiment plan, and separate explicit approval. This plan
  does not authorize or pre-approve those experiments.

## Not inputs / not authorized

- Azure resource IDs/endpoints/subscriptions/credentials, provider endpoints,
  target host details, deployment authorization, or restart authority.
- Permission to modify code, infrastructure, host configuration, services,
  permissions, egress, filesystems or secrets; to run processes or privileged
  tests; or to create/deploy resources.
- Existing watchdog code/tests, synthetic Table evidence, source documentation,
  or a design hypothesis as proof of host feasibility, role isolation, egress
  enforcement, termination, or end-to-end watchdog acceptance.

## Input validation checklist

- [x] Root instructions, affected plan documents, review record, and watchdog
      protocol/design references inspected.
- [x] User direction and absent implementation/deployment authorization recorded.
- [ ] Independent reviewer approves this exact read-only plan before
      investigation begins.
- [ ] Required versioned technical sources are cited in the resulting report.
- [ ] Any future host contract is separately documented and independently
      reviewed before a broker implementation plan is considered.
