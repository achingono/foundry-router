# Disabled Azure intake foundation evidence

Status: **Implemented as an unreachable foundation; runtime integration and enablement remain Planned.**

The [integration amendment](runtime-integration-amendment.md) and
[independent review](runtime-integration-review.md) govern this increment.
One writer changed only the two new preparation modules, opt-in configuration
validation, focused tests and associated documentation in the isolated worktree.
Existing routes, routing/credit stores, forwarding/backend clients, middleware
registration and telemetry were untouched. The original checkout's live Table
acceptance source/test bytes were preserved.

The foundation provides nonqueued small/one-large leases, aggregate scratch
reservations before large writes, private spools, one outstanding file-I/O task
per lease, one active preparation child per controller and one child waiter.
Both stages receive bounded secret-free policy metadata, closed unrelated file
descriptors, explicit address-space/CPU/file/descriptor/core limits and an absolute
deadline. Prepared metadata binds actual input digest/bytes, configuration,
model, operation, candidates and finite numeric estimates. Selected-backend
output is separately digest-bound and verified after child exit, then reopened
at offset zero for byte replay.

The unregistered ASGI owner retains capacity through actual sends. Cancellation
waits for actual I/O and child termination; unproven cleanup keeps resources
charged and the controller unavailable until completion is verified.

Stdlib serialization matches pinned HTTPX 0.27.2's ASCII escaping and spaces.
Existing estimator normalization remains compact UTF-8; tests compare these
separately. No custom parser/writer or dependency was introduced.

Local checks use the original Python environment with PYTHONPATH pointing to
this worktree's src. The Mac refused RLIMIT_AS with ValueError:
current limit exceeds maximum limit. The child now requires Linux, and the
local real-launch check proves controlled refusal, clean launch options and
cleanup. Complete preparation/encoding/estimator/replay mechanics run directly
locally; separate checks verify resource-control ordering and bounded metadata.
The separate Linux receipt below proves child execution semantics. These results
do not prove production routing, mixed-traffic headroom or ACA ingress acceptance. Native helper receipts are
helper evidence, not acceptance of this new source.

Accepting an explicit configured child budget does not certify its calibration
or enable routes. No default 4 GiB child budget was introduced. Native full-path
and mixed-traffic calibration remain enablement gates. Focused check totals and
source hashes appear in the final handoff.

The next increment integrates ownership, prepared estimates, per-attempt
pre-dispatch/uncertain liability, spool transport and downstream lifetime.
Translation request-limit overrides, full acceptance, Docker/Azurite/Sonar/deep
review and the production release packet retain separate gates. Preparation
failure can release only its undispatched reservation and cannot erase earlier
possible-dispatch liability. No cloud/provider call, deployment or push occurred.

## Frozen local verification packet

Environment-specific operational details were redacted; original records remain in ignored operator-local files.
