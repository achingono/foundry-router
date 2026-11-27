# Linux Broker Feasibility Investigation Outputs

## Output of this plan amendment

| Output | Description | Status |
|---|---|---|
| Revised investigation plan | Coordinated scope/gate updates across the seven documents in this folder. | Plan text only; independent pre-investigation review is pending. No investigation has been approved or performed. |

## Sole possible output of the gated next phase

| Output | Required contents | Boundary |
|---|---|---|
| Cited read-only feasibility and threat-model report | Source-backed analysis of pidfds and exit observation; UID/GID/user namespaces and capability transitions; staged capability-drop candidate and residual signal authority; socket activation and `SO_PEERCRED` mapping; kernel/service-manager baseline; descendant containment; broker-loss cleanup; startup assertions; target-host unknowns; filesystem/network confinement, egress and key protection; threats, assumptions, unresolved questions, stop conditions, and proposed future tests. Cite source title, publisher, URL/repository path, version/revision and access date for every external technical claim. | Documentation/research only. No host chosen, test run, design declared proven, implementation, process experiment, configuration change, Azure/provider activity, or deployment. |

The report must label each conclusion as documented general behavior, unresolved
host-specific fact, assumption, or blocker. It must not present a proposed test
as executed evidence. In particular, it must not claim that mapped UIDs enforce
secret or egress isolation, or that retaining `CAP_SETUID`/`CAP_SETGID` is safe.

## Possible later deliverables (not outputs or authorization of this plan)

- A separately documented target-host contract, only if the investigation
  justifies proceeding. It must identify and substantiate the actual host/kernel,
  service manager, namespace and capability model, peer-credential behavior,
  lifecycle/exit observation, descendant containment, startup checks, egress,
  and key protection.
- A separate exact broker implementation plan based on the host contract,
  independently reviewed and explicitly approved before implementation.
- A separate exact Linux process-experiment plan, requiring documented host
  suitability and separate explicit approval before any experiment.

## Explicitly not outputs

- Broker/launcher or watchdog code, tests, process executions, privileged
  experiments, host configuration changes, `Dockerfile.gateway`, or
  infrastructure changes.
- Evidence of host suitability, role/secret isolation, egress enforcement,
  termination guarantees, Azure feasibility, restart proof, G1 acceptance,
  Table cutover, resource creation, or deployment.

## Output quality checklist

- [ ] Exact plan independently approved before any investigation.
- [ ] Every technical assertion cited to a versioned source; access date recorded.
- [ ] Threat model explicitly considers broker identity switching and possible
      secret access/egress bypass before and after staged capability dropping.
- [ ] Residual signal authority, filesystem/network confinement, and startup
      checks are investigated rather than assumed.
- [ ] Unknown target-host facts are named as blockers, not inferred.
- [ ] Proposed adversarial tests are marked future-only and unexecuted.
- [ ] No code, process experiment, host change, Azure/provider call, restart, or
      deployment is claimed or authorized.
