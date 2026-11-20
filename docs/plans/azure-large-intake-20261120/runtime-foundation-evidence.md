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

91 focused foundation/configuration/intake tests passed; new-module coverage was
91.83%. Ruff, format check and Mypy passed. The final full non-Docker suite passed
3797 tests, with 21 skipped and one deselected, at 90.56% coverage measured against
the absolute owning worktree source. Log: `/private/tmp/foundry-foundation-final-full.log`.

The frozen-source Linux subprocess smoke passed with seven natural child exits
zero and exact container cleanup. It proved prepare/encode/replay parity, bounded
refusals, spool cleanup, request-specific encoded-output bounds, 2,097,151 bytes
of Unicode input producing 6,291,326 bytes of output, and small encoding while a
large delivery retains ownership. Receipt:
`/private/tmp/foundry-child-semantics-final-b73v_aey/receipt.json`; probe SHA256
`0008abb5618546dfba49c071499bb3cc71071573f4cbc35a91bc226f1fe2bbcb`.
The pinned image was `sha256:36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4`,
Python 3.12.16, HTTPX 0.27.2 and Pydantic 2.14.2. An ARM Docker daemon ran
amd64 emulation: this establishes Linux semantics, not native capacity. The
container had no network, ports or credentials, read-only root/source, UID 1000,
all capabilities dropped, no-new-privileges, 1 GiB RAM, one CPU, 32 PIDs and a
private 32 MiB tmpfs. No Docker/Azurite integration, Sonar or production
acceptance result is claimed.

| File | SHA256 |
| --- | --- |
| azure_intake.py | 29a51709d96b64c0f77607cf5992cf6b0b5fe785239dc07cd4efd2f3a0b185a5 |
| azure_intake_worker.py | 40cf024ee219e6fb0d860e82b370f7ffc54d5fc218f55fd8f77ed290cd798a97 |
| config/__init__.py | f9c7308879a268cc3d45121199fed949b348efc42a2df72881053da5c067229a |
| test_azure_intake.py | de3e3d2e03587a38076bf74e620335528bd7519a68b9d31c19001f8b837a696b |

Source and tests are frozen for independent implementation review.
