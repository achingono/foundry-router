# Trusted Azure frontend access for acceptance

Status: Proposed for independent review before implementation or any ingress change. This resolves an unspecified transport boundary in the approved final rollout plan. The previously completed recovery and all-address DENY capsules remain historical and must not be replayed.

Actual ACA ingress, HTTP autoscaling and HTTP wake acceptance require requests through the platform frontend. A loopback request under all-address DENY cannot establish those outcomes. The final rollout will bind a concrete temporary maintenance policy and both trusted and untrusted frontend observations; no loopback result can satisfy its frontend gates.

## Exact temporary policy

Discover the active operator host's public IPv4 address using one bounded TLS request to an independently operated IP-echo endpoint. Validate one globally routable IPv4 value; retain it only in the private packet. Pin the actual ACA public frontend IPv4 and hostname from fresh management configuration and DNS evidence. All driver connections use that frontend IPv4 with the correct TLS server name and Host header, preserving certificate validation. This avoids an implicit switch between public and environment-internal DNS routing or an untested IPv6 egress path.

The existing single fence PATCH installs exactly one Allow restriction for that operator IPv4/32. ACA's allow-list default denies other sources. The application authentication policy and keys remain unchanged. This trusts processes sharing the operator's public egress address, not an adversarial process-isolation boundary; the experimental watchdog remains deferred. No wider CIDR, 0.0.0.0/0 Allow, forwarding proxy, debug endpoint, credential bypass or automatic IP update is permitted. A changed operator address fails closed and requires a new reviewed access packet. Capture and eventually restore the complete original ingress restriction array exactly.

Before this policy is usable, independent review must accept the actual platform allow-list semantics, current app mode, exact proposed policy body and source/frontend bindings. The proposal itself does not prove reachability or denial.

## Two-source frontend evidence

The current Release-one baseline exec performs its normal bounded local financial/process collection and one additional no-authentication TLS GET of /health/ready through the exact public frontend IPv4/SNI/Host. Its source is the current Azure worker, outside the operator's /32. That request must return the platform denial status403, with a bounded body hash only. No client or admin credential is attached; it cannot invoke a provider. Loopback, internal cluster DNS and arbitrary redirects are prohibited. A failed public hairpin connection is incomplete evidence, not a denial pass.

The controller then makes a bounded request through the same public frontend from its pinned source address, requiring readiness200. Bind both observations to the exact same fresh ingress/configuration, selected worker and short window. The baseline exec remains one of the existing two Release-one slots, with no extra shell or observer process; the one negative GET is added to that controlled program's finite I/O inventory. Exact source/program hashing and exit checks still apply. A negative probe from the same source as the allowed driver is not accepted.

At each later ingress/scale/wake packet, confirm the exact unchanged maintenance policy, controller egress binding, frontend identity and trusted readiness. Repeat the negative no-auth frontend GET within an already allocated controlled exec when that packet requires a worker snapshot. No uncounted exec is permitted. For actual zero, rely on the most recent accepted access proof and exact unchanged policy before the one external trusted wake; no extra readiness traffic is allowed during the zero observation.

If the current worker cannot reach the public frontend, if the observed source is not distinguishable from the trusted source, or if ACA internal traffic bypasses the policy, stop preparation/acceptance and propose a separately bounded external negative vantage. Do not infer denial from a timeout, add infrastructure, widen ingress, silently substitute loopback or consume extra exec slots.

## Bounds and continuity

This changes the proposed fence body and adds separately inventoried harmless GETs within existing stage deadlines. It adds no app/template mutation beyond the approved one fence and one restore, no exec slot, provider call, ledger change or billing allocation. Full raw application/identity/reference preservation, quiet drain, five-account continuity, immutable image and rollback gates remain. The large-upload generators, observer transport, HTTP scaling pattern and each fresh live packet still require their own frozen implementation and exact review. Final public readiness after restoring the original policy is separate from this temporary trusted-source acceptance.
