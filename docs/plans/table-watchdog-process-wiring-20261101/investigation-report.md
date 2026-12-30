# Linux Watchdog Broker: Read-Only Feasibility and Threat-Model Report

**Status: Research completed for the approved read-only scope; feasibility is
undetermined.** This report is not a target-host contract, safety proof,
implementation recommendation, restart authorization, or approval for process
experiments. No target host, distribution, kernel release/configuration, service
manager, namespace policy, or deployment environment was selected. The watchdog
remains **Partially implemented locally** and disabled for operational use; its
full process wiring and operational acceptance remain separate blockers. See the
[watchdog protocol](../table-ingress-watchdog-implementation/protocol.md) and
[plan evidence](evidence.md).

## Scope and research result

The exact read-only feasibility plan received independent approval for
documentation research only (session `ses_e4f56ba15ffeKkzHDYgoEPC34s`,
`azure/gpt-6-astra#low`); the coordinator recorded hash verification before and
after review, while the reviewer did not independently hash the files. I read
the cited upstream Linux man-pages, versioned systemd documentation, one
revision-pinned Linux kernel source file, and the repository's watchdog references
on 2026-11-06. No Linux process experiment, process test, privileged tool,
host setting, code/test file, permission, network policy, service, or secret was
changed; no Azure/provider service, deployment, or restart was exercised. No
live-host or Azure/provider evidence was collected.

The independent plan review approved the research scope, not this report's
conclusions. A separate report review approved the corrected report, subject to
source-verification limitations. See [evidence](evidence.md).

**Finding:** published generic semantics support obtaining a stable pidfd,
requesting a signal through it, and separately observing process exit. They do
not establish that a broker which has dropped `CAP_SETUID`/`CAP_SETGID` can
signal and reap the specifically isolated child, that it can do so with
acceptably narrow authority, or that peer identity, descendants, keys, file
descriptors, and egress are confined on an unspecified host. Retaining
`CAP_KILL` may supply post-drop signal authority where the broker has that
capability in the target's user namespace or an ancestor, but then its scope is
not narrowed to the pidfd's one target. Same-UID signal permission is another
possible route, but its compatibility with distinct role identities and the
actual credentials is not established. Therefore the staged-drop candidate is
**not proven feasible or safe**; stop before implementation pending a concrete,
independently reviewed host contract.

## Classification key

- **Documented general behavior** — stated by the cited generic Linux/systemd
  source; not a guarantee for an unknown target host.
- **Unresolved host-specific fact** — depends on the actual kernel, namespace
  topology, service unit, filesystem, security modules, network policy, or
  installed configuration.
- **Assumption** — a condition a future host contract would need to establish.
- **Blocker / stop condition** — must remain unresolved and block progression
  until the required evidence is supplied and separately reviewed.

## Cited Linux and systemd semantics matrix

### pidfd acquisition, signaling, and actual exit

| Question | Conclusion and evidence class |
|---|---|
| Acquisition, PID reuse, and kernel support | **Documented general behavior.** `pidfd_open()` was added in Linux 5.3; `clone3()` was added in Linux 5.3, and `CLONE_PIDFD` obtains a pidfd as part of child creation (the flag is also available to `clone()` on Linux 5.2 and later). A pidfd identifies the referenced process rather than a reusable numeric PID, so later signaling through that descriptor avoids the PID-reuse race of `kill(pid, ...)`. For a post-`fork()` `pidfd_open()` sequence, the documented no-reuse assurance depends on the child remaining an unreaped zombie and on `SIGCHLD` not being explicitly ignored/`SA_NOCLDWAIT`; where that cannot be guaranteed, the man page directs callers to create the child with `CLONE_PIDFD`. `clone3()`/pidfd operations are Linux-specific; absent syscalls/features, security filters, or incompatible flags can fail (including `ENOSYS`/`EINVAL`). The target kernel and seccomp/LSM policy are **unresolved**. [R1, R2] |
| What pidfd signal permissions mean | **Documented general behavior.** `pidfd_send_signal()` (Linux 5.1+) applies signal-permission checks equivalent to `kill()`: ordinarily real/effective sender UID must match the target's real or saved-set UID, or the sender must have `CAP_KILL` in the target's user namespace. `SIGCONT` also has the same-session permission route. The target must also be visible from a PID namespace in which the caller can signal it. A pidfd is a stable target reference, not an authorization token that bypasses those checks. [R3, R5, R7] |
| Does successful signal delivery prove child exit? | **No.** A successful call returns that the signal operation succeeded; it is not an exit wait. Signals can be blocked/pending or ignored where the signal permits it; `SIGKILL` cannot be caught or ignored, but its successful request still is not an independently observed exit. Polling a pidfd becomes readable when the referenced task has exited and become a zombie (and reports hangup once reaped). `waitid(P_PIDFD, ..., WEXITED)` (Linux 5.4+) can retrieve the child's terminal status; `WNOWAIT` observes it without reaping. `waitid()` is a child-wait interface: a process which is not the target's parent/reaper cannot assume it can reap it merely because it has a pidfd. Thus a future protocol must distinguish signal-request acknowledgement, pidfd exit observation, and `waitid()` status/reaping. [R1, R3, R4, R6] |
| Exact-child creation and observation | **Design candidate, not verified.** Prefer an atomic child-creation/pidfd operation if the actual API and kernel support it; validate the resulting child/namespace identity before accepting IPC. Keep the pidfd in an independent surviving observer if broker-loss exit observation is required. `clone3(CLONE_PIDFD)` and pidfd readiness are documented primitives, but neither identifies a watchdog protocol's “exact child” unless descriptor provenance, parent/reaper relationship, and lifecycle are established by that protocol. [R1, R2, R4] |

### User/PID namespaces, capabilities, and staged privilege drop

| Question | Conclusion and evidence class |
|---|---|
| UID/GID mappings and namespace capabilities | **Documented general behavior.** A user namespace has UID/GID maps from IDs inside it to IDs in its parent; maps are configured under kernel rules and are not a universal/global role-ID namespace. A process gains capabilities in its own user namespace, not general authority in its parent; a capability in a namespace applies in descendant user namespaces too. The mapping and user namespace owning any target process/resource therefore matter to DAC and capability checks. Exact maps, mappings of secret-owning files, and the target's user namespace are **unknown**. [R7] |
| Risk while retaining `CAP_SETUID`/`CAP_SETGID` | **Documented capability; material threat.** `CAP_SETUID` permits arbitrary UID changes and `CAP_SETGID` arbitrary GID and supplementary-group changes in the applicable namespace. `setresuid()`/`setresgid()` describe arbitrary credential changes for a caller with those capabilities. A compromised broker that retains them and has role UIDs/GIDs mapped could attempt to assume a control/proxy identity before IPC, access files made readable to that identity, and present that identity to controls that trust only UID/GID. Exact access depends on the real mapping, capability transition, DAC/ACL/LSM, mount view, open descriptors, and egress classifier. This is enough to reject retained identity-changing capabilities as an established role boundary; it is not a claim that every target layout would expose every key. [R7, R8, R9] |
| What “drop” must mean | **Documented general behavior / future assertion.** Capabilities are per-thread. Dropping `CAP_SETUID`/`CAP_SETGID` only from the effective set is not an irreversible drop if they remain permitted and can be re-enabled. `capabilities(7)` states a capability removed from the permitted set cannot be reacquired in that user namespace except through privileged exec transitions; the bounding set constrains exec gains, while `CAP_SETPCAP` can modify the bounding set. `no_new_privs` is irreversible and inherited across fork/clone/exec; it prevents exec from granting privilege via setuid/setgid bits or file capabilities, but is not a general sandbox and does not itself clear capabilities already held. It also does not, by itself, prohibit user-namespace creation, which can grant capabilities scoped to that new namespace. A future candidate must clear every unneeded effective/permitted/inheritable/ambient capability in every thread; lower the bounding set before losing any authority needed to do so; avoid retaining `CAP_SETPCAP` or broad capabilities without a separately justified need; set and verify `no_new_privs`; and validate executable/file-capability and namespace policy. The exact sequence, thread model, exec path and allowed namespace operations are **unresolved**. [R7, R8, R10, R14] |
| Post-drop `CAP_KILL` | **Central unresolved design decision.** `CAP_KILL` bypasses ordinary UID signal checks in the target's user namespace. The user-namespace rules also make a capability apply to descendant user namespaces. Retaining it in a user namespace that governs the child can therefore make `pidfd_send_signal()` work after dropping identity-changing capabilities, but it is authority over every signal-eligible process visible in that PID namespace and governed by that user namespace/descendants—not authority restricted by the pidfd to one designated proxy. If retained in the initial user namespace, the exposure is much wider. If no suitable `CAP_KILL` remains, the remaining permission path is matching real/effective UID against the target's real/saved UID; whether that is possible without collapsing the intended broker/proxy identity boundary is unknown. The actual user/PID namespace relationship and post-drop effective/permitted sets must be specified and proven; neither route is accepted here. [R3, R5, R7, R8] |
| Exit wait after identity-capability drop | `waitid(P_PIDFD)` depends on child/reaper relationship, not on a signal permission check; **documented general behavior** supports waiting for a child by pidfd. However, an exact broker design must establish whether it remains the direct parent/reaper after the namespace and service arrangement, and what happens when it exits. An independent non-parent can poll a retained pidfd for exit but must not assume it can collect the child's wait status. The broker's post-drop parentage and independent observer are **unresolved**. [R1, R4, R11] |
| PID namespace init death and descendants | **Documented general behavior.** If the PID-namespace init process exits, the kernel sends `SIGKILL` to the remaining processes in that PID namespace and prevents new children there. This is a useful containment property only if the intended process is actually that namespace's init and all relevant descendants remain in that namespace. It is not evidence that an arbitrary broker exit kills a proxy: when a non-init parent exits, orphan adoption/reparenting rules apply (including possible subreapers), and the child namespace may remain alive. Kill initiation is also distinct from independently observed task exit. The target namespace layout and failure behavior are **unresolved**. [R11] |

### `SO_PEERCRED`, namespace ID representation, and socket activation

| Question | Conclusion and evidence class |
|---|---|
| `SO_PEERCRED` content and time | **Documented general behavior.** For connected AF_UNIX stream sockets and stream/datagram socketpairs, `SO_PEERCRED` returns the peer credentials captured at connect/listen/socketpair time. It is a snapshot of kernel process credentials, not a nonce, executable measurement, key proof, or durable process identity. Pathname-socket permissions are Linux-specific and abstract-socket permissions have no effect; filesystem ownership/mode is therefore only one layer and must match the chosen socket type. [R12] |
| PID/UID/GID across namespaces | `unix(7)` documents the peer tuple but does not fully specify its namespace translation. **Revision-pinned implementation observation, not a target guarantee:** upstream Linux `net/core/sock.c` at commit `f66469d9905b39d2c260a15d7d6db450f4db67c1` converts the peer PID with `pid_vnr()` and maps effective UID/GID through the calling process's current user namespace (`from_kuid_munged()`/`from_kgid_munged()`). `pid_namespaces(7)` separately documents translation of SCM credential PIDs for the receiving PID namespace. Consequently, numeric values must be interpreted against the receiving process's actual namespaces/maps; unmapped values and namespace-specific mappings must not be treated as role IDs. The exact SO_PEERCRED behavior of the unknown target kernel/build and the broker's querying namespace remain **host-specific**. [R11, R12, R18] |
| Is peer credentials sufficient to authenticate the control peer? | **No, not alone.** A credential tuple can distinguish identities only to the extent that the selected UID/GID/PID view is unique and the peer cannot assume/reuse that identity. It does not authenticate protocol content or prevent replay. A future endpoint needs restrictive pathname ownership/mode (or a separately reviewed socket type), exact kernel peer checks in the receiver's namespace, fresh nonce/session binding and message authentication where required. If all candidate role processes share an identity or IDs map ambiguously, `SO_PEERCRED` alone does not establish role isolation. [R8, R9, R12, R18] |
| Socket activation semantics | **Documented systemd behavior, not target contract.** A `.socket` unit creates/listens and passes file descriptors to a service through the systemd socket-activation protocol; `Accept=no` activates a service with the listening socket, while `Accept=yes` creates a service instance for a connection. It is a descriptor handoff/on-demand activation mechanism, not by itself application-level peer authentication, authorization, nonce validation or lifecycle proof. systemd documents that a socket can be created in the host network namespace and passed to a service running in `PrivateNetwork=`. That inherited socket is an intentional communication path through the service's otherwise separate network namespace, so its presence and ownership must be accounted for in egress analysis. Exact systemd version, unit files, `LISTEN_PID`/FD handling, socket owner/mode, activation mode and namespace placement are **unknown**. [R13, R14] |

### Service lifecycle, descendant confinement, filesystem/descriptors, and egress

| Question | Conclusion and evidence class |
|---|---|
| systemd stop/restart and cgroups | **Documented configurable behavior.** systemd's `KillMode=control-group` stops remaining processes in the service cgroup; `mixed` sends the initial signal to the main process and later the final signal to the cgroup; `process`/`none` do not provide the same containment. `TimeoutStopSec=` controls a stop wait, and a later `SIGKILL` may be disabled by `SendSIGKILL=`. These documented options make a cgroup/service-manager lifecycle plausible, but do not prove the unknown host uses systemd, an appropriate mode/timeout, a non-delegated cgroup, or a healthy manager. A manager restart/crash, `Delegate=`, unit configuration, escaped/moved processes and service restart semantics require host evidence. [R14, R15] |
| Child/descendant containment and broker loss | A process that forks inherits file descriptors; systemd/cgroup cleanup and PID-namespace-init cleanup are separate mechanisms. **Assumption to prove:** proxy, helper processes and all descendants are within the exact cgroup and PID/mount/network namespaces intended, cannot migrate/escape using available privilege, and are covered by the same fail-closed lifecycle. Broker death alone proves none of this. A future independent observer must report pidfd exit and/or confirmed cgroup emptiness; no fixed termination bound follows from these generic docs. [R11, R14, R15, R17] |
| Key files and descriptor isolation | **Documented general behavior.** Ordinary filesystem access depends on effective credentials, groups, capabilities and the actual mounted object; capabilities such as `CAP_DAC_OVERRIDE`/`CAP_DAC_READ_SEARCH` can bypass portions of DAC. File descriptors are inherited across `fork()` and, unless close-on-exec, normally remain open across `execve()`. Changing UID/GID or setting `no_new_privs` does not by itself remove already-open key/socket descriptors. A future boundary needs reviewed mounts/ownership/ACL/LSM policy, no unwanted descriptor inheritance or transfer, close-on-exec defaults and an audit of every open FD. UID separation alone is not demonstrated key isolation. Exact key placement/readability and descriptors are **unknown**. [R8, R10, R14, R17] |
| Egress and identity-based policy | **Unresolved; UID-only policy is not accepted.** Retained `CAP_SETUID`/`CAP_SETGID` permits identity changes that can invalidate controls which classify only the current UID/GID. systemd `PrivateNetwork=yes` can provide a separate network namespace with loopback only, but does not negate intentionally passed host-network sockets; systemd specifically documents socket activation across that boundary. Existing inherited sockets, Unix sockets, alternate interfaces/routes, capabilities such as `CAP_NET_ADMIN`, firewall attachment and direct cloud/provider routes must all be considered. A network namespace, UID firewall rule or lack of an obvious route is not host-specific egress evidence. The actual kernel/network/firewall/service policy and per-role egress proof are **unknown**. [R7, R8, R13, R14] |

## Candidate staged lifecycle (not selected or validated)

The candidate can be described only as a set of hypotheses that would need an
actual host contract:

1. A narrowly trusted launcher establishes the exact user/PID/mount/network
   namespaces and maps; creates the proxy child with an atomic pidfd if supported;
   performs only fixed identity/group setup; closes unneeded inherited FDs; and
   allows the proxy child itself to drop all unnecessary capabilities and set
   `no_new_privs` before executing untrusted service code. Identity changes before
   IPC must not expose a window in which attacker-controlled code runs with
   `CAP_SETUID`/`CAP_SETGID`.
2. The broker verifies child setup through a private, bounded channel and checks
   actual UID/GID/groups, capability sets, namespace membership, executable and
   FD inventory before opening the untrusted IPC endpoint.
3. Before accepting any IPC, the broker irreversibly removes
   `CAP_SETUID`/`CAP_SETGID` from its permitted set and any capability path that
   could reintroduce them, sets `no_new_privs`, and confirms the resulting sets
   in all threads. This is a proposal, not a tested sequence.
4. The broker either retains a separately justified signal capability whose
   namespace scope is explicitly bounded, uses matching-UID signal permission
   without invalidating role separation, or delegates termination to a
   separately trusted supervisor. It does not assume pidfd possession solves
   this policy choice. A surviving observer separately checks pidfd readiness
   and, where it is the parent/reaper, `waitid(P_PIDFD)` status.
5. A systemd/cgroup or PID-namespace policy contains the proxy and descendants;
   a separate mount/descriptor and network policy prevents key and egress access.

This candidate has a key unresolved tension: the design wants distinct role UIDs
and needs post-drop signal/exit control. Retaining `CAP_KILL` may make signaling
possible but grants broader signal authority within its namespace scope; relying
on matching UID may undermine the identity separation the topology intends.
Delegating signal authority outside the broker changes the trust architecture and
requires separate design/review. No available generic source resolves this
tradeoff for an unspecified topology.

## Threat model

| Element | Threat-model treatment |
|---|---|
| Assets | Role signing/API/client keys and other secrets; control/proxy sockets and all inherited FDs; proxy and unrelated host processes; egress routes and provider credentials; broker/watchdog state, child identity and termination evidence. The repository's protocol keeps role keys separate and warns that process isolation, Azure behavior and live G1 are not established. [P1] |
| Trust boundaries | Untrusted IPC/client to broker; broker to control/proxy; launcher/service manager to broker/child; user/PID/mount/network namespaces to host; file/FD access to key material; proxy to upstream network; independent observer to process/cgroup status. Host kernel and actual security policy are implicit enforcement dependencies, not validated inputs here. |
| Adversary capabilities considered | Full broker compromise before or after the staged drop; full control/proxy compromise; forged, unauthorized or replayed IPC; attempts to switch mapped UID/GID or forge ancillary credentials; forked descendants and inherited FDs; broker or observer loss; service-manager restart/failure; stale/mis-mapped peer PID/UID/GID; unsupported syscall/filtered syscall; host suspension. These are threat assumptions for future review, not observed events. |
| Security objectives | A signal may target only the intended process through an unambiguous handle; actual child exit must be independently observed; broker loss must not leave unaccounted forwarding descendants; one role cannot read another role's key or use its network authority; control peers must be authenticated and replay-resistant; every unknown host condition fails closed. |
| Residual risks | A compromised broker retaining identity-changing caps can switch to mapped identities and possibly read identity-owned material or satisfy UID-only egress controls. A retained `CAP_KILL` is broader than the pidfd target. A pidfd/signal acknowledgement is not process-exit proof. A filesystem path/UID boundary does not revoke leaked FDs. Network namespaces do not erase passed sockets. PID-namespace init and service-manager cleanup apply only under their documented topology/configuration. Total host suspension stops local enforcement; the repository protocol explicitly treats whole-host suspension as outside any finite in-suspension socket-closure bound. [R3, R7, R8, R11, R13, R14, R15, R17, P1] |

## Proposed future startup assertions

These are **proposals only**, not commands run or acceptance criteria for this
phase. A later host-specific plan must select exact methods and fail closed on
missing/ambiguous results.

- Assert the exact kernel release/configuration and availability of the required
  `clone3`/`CLONE_PIDFD`, pidfd signal/poll and `waitid(P_PIDFD)` behavior; account
  for seccomp/LSM denial and unsupported syscall/flag errors. Do not silently fall
  back to PID-only signaling.
- Assert exact user/PID/mount/network namespace identities and parentage; read and
  validate intended `uid_map`/`gid_map`; verify broker and child PID visibility,
  credential mapping and target user namespace.
- Assert all real/effective/saved/fs IDs, supplementary groups, and per-thread
  effective/permitted/inheritable/ambient/bounding capability sets before and
  after setup/drop. Require the expected absence of `CAP_SETUID`/`CAP_SETGID`,
  `CAP_SETPCAP` and other unapproved authority; explicitly document whether
  `CAP_KILL` is retained and its namespace scope. Assert `NoNewPrivs=1` and
  inspect executable file capabilities, `nosuid`/exec policy and namespace-entry
  permissions.
- Assert exact launcher/service-manager version and effective unit properties:
  stop/restart policy, finite timeout, final kill behavior, `KillMode`, cgroup
  path/delegation, socket activation mode, listener FDs and service dependencies.
  Require intended descendants to stay in the controlled cgroup and namespaces.
- Assert executable/config/socket ownership and integrity; pathname socket
  directory/socket modes; systemd activation PID/FD metadata; FD list and
  close-on-exec status; key-file ownership/modes/ACL/LSM labels. A future test
  must show denied cross-role opens and descriptor access without reading or
  logging real secrets.
- Assert `SO_PEERCRED` values from the receiving process's namespace match the
  expected independently provisioned peer, and reject unmapped, ambiguous,
  stale or same-identity peers; validate a fresh nonce and authenticated message.
- Assert network namespace interfaces/routes/firewall policy and egress denial
  independently for broker, proxy and control roles, including attempts to use
  inherited/activated sockets and filesystem Unix sockets. Do not use UID-only
  filtering as the sole check while identity changes or shared mappings remain
  possible.
- Assert that the exact pidfd is held by an independent observer; signal result,
  pidfd exit readiness, terminal `waitid()` status and cgroup-empty status are
  separately represented. Unknown or conflicting states keep the watchdog
  closed.

## Proposed adversarial tests (future approval required; not executed)

1. Compromised broker attempts `setresuid`/`setresgid` and group changes to every
   mapped role before the drop; attempt role-key reads and UID-based egress. After
   the drop, test the same operations, capability reacquisition through exec,
   forked threads, user-namespace creation/entry and ancillary credential
   forgery. Any pre-IPC untrusted-code privilege window or cross-role access is a
   stop condition.
2. Exercise authorized/unauthorized socket clients, duplicate UID/GID, mapped
   and unmapped IDs, reused PID, stale accepted socket, forged/replayed nonce,
   `SCM_CREDENTIALS`, wrong activation FD/order and an FD passed by an unintended
   process. Confirm `SO_PEERCRED` is interpreted in the receiver's actual
   namespace and is not the only authorization input.
3. For the exact candidate capability topology, try signaling the designated
   child and other visible processes before/after dropping identity caps; test
   missing/retained `CAP_KILL`, same-UID permission, parent/child user namespaces,
   PID namespace visibility, permission denial and pidfd closure/transfer.
   Confirm the authority scope is acceptably narrow before any use.
4. Demonstrate that a successful signal call is not recorded as exit. Test
   ignored/blocked termination signal, `SIGKILL`, zombie, independent pidfd poll,
   `waitid(P_PIDFD)` exit status, reaping and the fork-to-open PID reuse race.
   Exercise unsupported `clone3`, pidfd and P_PIDFD paths and seccomp denial;
   every unsupported/ambiguous path must fail closed.
5. Kill/loss-inject broker, proxy, namespace init, observer and service manager
   independently; create descendants/helpers; test cgroup escape/delegation,
   orphan adoption, unit restart and `KillMode` variations. Verify all surviving
   processes and FDs are independently accounted for; test that broker loss
   cannot leave a forwarding descendant.
6. Attempt key access by path, via inherited/open FDs, `/proc`/ptrace and
   alternate mount/identity paths. Attempt egress via UID switching, existing
   activated sockets, direct routes, Unix sockets, and every role's permitted
   network namespace. Any cross-role key access or unapproved egress is a stop.
7. Test host suspension/resume and ambiguous process observation separately.
   Local process controls cannot enforce socket closure while the whole host is
    not executing. On resume, host suspension is a terminal session failure:
    close inherited sockets before accepting traffic and never renew or resume
    the suspended case, even if host safety can subsequently be re-established. [P1]

All tests above are future design proposals only. Process experiments require a
separate exact plan, documented host suitability and separate explicit approval.

## Evidence required before proceeding and stop conditions

Do not recommend implementation until a separate host contract supplies and
independently reviews: actual kernel release/configuration and syscall/security
policy; exact user/PID namespace topology and mappings; capabilities before/after
the drop and a justified post-drop signal path; signal scope and independent
exit/reaping observer; exact systemd/service-manager version and effective unit
and cgroup behavior; socket activation and `SO_PEERCRED` mapping; descendant
containment and broker-loss cleanup; executable, filesystem, key and FD
separation; network namespace, firewall and per-role egress evidence; and
startup assertions with an explicit unknown-state response.

**Stop** if any of the following remains ambiguous: `CAP_KILL` scope or
same-UID permission after dropping `CAP_SETUID`/`CAP_SETGID`; which process is
the child/reaper or what exit observation survives broker loss; namespace ID
mapping for the actual peer; whether descendants survive; inherited key/network
descriptors; any route that bypasses egress controls; or whether unsupported or
filtered kernel/service-manager behavior can be detected reliably. Do not
broaden privilege or treat UID separation, pidfd possession, successful signal
submission, a systemd option, or generic documentation as proof of isolation or
bounded termination.

### Decision and gates

- **Research scope:** completed as read-only published/repository documentation
  work. Sources cited below support generic Linux/systemd behavior only.
- **Report review:** the corrected report passed separate re-review. The reviewer
  could not independently fetch the external sources or hash the report.
- **Feasibility:** **undetermined / blocked** pending the evidence and host
  contract above. The staged drop is not approved or established as safe.
- **Implementation, source/tests, host changes and Linux process experiments:**
  not performed and not authorized by this report; each remains a separate
  reviewed gate.
- **Restart initiation/proof, ARM mutation, G1 acceptance, Azure feasibility,
  live provider traffic, Table cutover and deployment:** remain separately
  blocked and unauthorized. [P1, P2]

## Sources

All web sources below were accessed 2026-11-06. Unless noted, the Linux man pages
are from **Linux man-pages 6.19 (2026-02-08)**, whose rendered pages identify the
man-pages project and source tarball; this is a documentation revision, not a
selected kernel baseline. systemd pages report **systemd 262**; “latest” URLs are
versioned here by the version displayed at access and do not identify the target
host. Repository and source-code revisions are identified separately.

### Linux man-pages

- **[R1] `pidfd_open(2)`**, Linux man-pages project, Linux man-pages 6.19,
  <https://man7.org/linux/man-pages/man2/pidfd_open.2.html>.
- **[R2] `clone(2)` (`clone3`, `CLONE_PIDFD`)**, Linux man-pages project, Linux
  man-pages 6.19,
  <https://man7.org/linux/man-pages/man2/clone.2.html>.
- **[R3] `pidfd_send_signal(2)`**, Linux man-pages project, Linux man-pages
  6.19, <https://man7.org/linux/man-pages/man2/pidfd_send_signal.2.html>.
- **[R4] `waitid(2)`**, Linux man-pages project, Linux man-pages 6.19,
  <https://man7.org/linux/man-pages/man2/waitid.2.html>.
- **[R5] `kill(2)`**, Linux man-pages project, Linux man-pages 6.19,
  <https://man7.org/linux/man-pages/man2/kill.2.html>.
- **[R6] `signal(7)`**, Linux man-pages project, Linux man-pages 6.19,
  <https://man7.org/linux/man-pages/man7/signal.7.html>.
- **[R7] `user_namespaces(7)`**, Linux man-pages project, Linux man-pages
  6.19, <https://man7.org/linux/man-pages/man7/user_namespaces.7.html>.
- **[R8] `capabilities(7)`**, Linux man-pages project, Linux man-pages 6.19,
  <https://man7.org/linux/man-pages/man7/capabilities.7.html>.
- **[R9] `setresuid(2)` / `setresgid(2)`**, Linux man-pages project, Linux
  man-pages 6.19, <https://man7.org/linux/man-pages/man2/setresuid.2.html>.
- **[R10] `PR_SET_NO_NEW_PRIVS(2const)`**, Linux man-pages project, Linux
  man-pages 6.19,
  <https://man7.org/linux/man-pages/man2/PR_SET_NO_NEW_PRIVS.2const.html>.
- **[R11] `pid_namespaces(7)`**, Linux man-pages project, Linux man-pages
  6.19, <https://man7.org/linux/man-pages/man7/pid_namespaces.7.html>.
- **[R12] `unix(7)`**, Linux man-pages project, Linux man-pages 6.19,
  <https://man7.org/linux/man-pages/man7/unix.7.html>.
- **[R17] `fork(2)` and `execve(2)`**, Linux man-pages project, Linux
  man-pages 6.19, <https://man7.org/linux/man-pages/man2/fork.2.html> and
  <https://man7.org/linux/man-pages/man2/execve.2.html>.

### systemd documentation

- **[R13] `systemd.socket(5)`**, systemd project, version 262,
  <https://www.freedesktop.org/software/systemd/man/latest/systemd.socket.html>.
- **[R14] `systemd.exec(5)`**, systemd project, version 262,
  <https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html>.
- **[R15] `systemd.kill(5)`**, systemd project, version 262,
  <https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html>.

### Revision-pinned kernel source and repository references

- **[R18] Linux kernel `net/core/sock.c`**, upstream Linux source, commit
  `f66469d9905b39d2c260a15d7d6db450f4db67c1` (2026-11-06),
  <https://github.com/torvalds/linux/blob/f66469d9905b39d2c260a15d7d6db450f4db67c1/net/core/sock.c>.
  This is a source-code observation for that revision, not a claim about an
  unidentified deployed kernel.
- **[P1] Watchdog protocol**, repository,
  [`../table-ingress-watchdog-implementation/protocol.md`](../table-ingress-watchdog-implementation/protocol.md),
  inspected 2026-11-06; design reference only.
- **[P2] This plan's index and approved-scope evidence**, repository,
  [`index.md`](index.md) and [`evidence.md`](evidence.md), inspected
  2026-11-06.
