# G1 remaining-case batch continuation amendment

**Proposed for independent review before implementation.** This changes the
control-connection witness for three remaining original G1 slots. No case0 replay,
original expiry rewrite, new allocation or unseen live executable is approved.

## Evidence and immutable history

Original directory:
**/Users/achingono/.local/state/foundry-router/acceptance/20261120-core-g1-framing-6a7bd9a5**.

Read-only inspection of stopped-case-1-preflight.json confirms only case0 was
consumed and case1_dispatched=false. Case1/2/3 consumption files did not exist.
The failure was natural CLI nonzero exit with exec WebSocket429. Retry-After600
ends **2026-11-20T17:17:45.112003 UTC**; no retry before that time or automatic
reconnect is allowed.

Original packet SHA256:
**ee0dd79a97a4e646fd70b99d5b7e12714e68ce3ffce9bb86c46c581e9f9cac22**.
Original run ID: **3549da326c864a2ea695c5a8aa83e55b**.
Original expiry stays **2026-11-20T17:43:55.321315 UTC**.
Case0 passed receipt SHA256:
**c8c52bc9d639857405e2797537a685f23da8a6c30c54911b6e5d4f5011102f06**.

Case0 actual input12/output25 yielded configured-price estimated debitUSD0.00087.
Its fullUSD0.00448 reserve stays retained. Preserve the complete original
calibration/case0 consumption, source/body, loader/transfer, START/HTTP/terminal/
DONE, natural CLI closure and independent exit receipt chain.

| Remaining original index | Model | Stream | Canonical group | Retained reserve |
| --- | --- | --- | --- | --- |
| 1 | gpt-6.1-sol | true | foundry-gpt-6.1-sol | USD0.00448 |
| 2 | gpt-6-luna | false | foundry-gpt-6-luna | USD0.00448 |
| 3 | gpt-6-luna | true | foundry-gpt-6-luna | USD0.00448 |

Executable metadata must match original case/body/pricing/backend hashes. Total
original reserves remainUSD0.01792 within the same aggregate newly authorized
USD0.10; historical unknownUSD1 remains retained. No refund, allocation reset,
replacement slot or assumed authoritative provider charge is inferred.

## Narrow ownership and new execution window

After approval and sole-writer handoff, add only
scripts/quality/table_batch_completion.py and its tests. Keep every existing
G1/historical/helper/pyproject/runtime byte frozen, including REMOTE_PROGRAM,
LOADER_PROGRAM and SNAPSHOT_PROGRAM. No generic recovery engine, arbitrary
request/source executor, new infrastructure, retry or reconnect loop is added.

Recommend a **fresh explicitly approved30-minute continuation window**, created
after implementation/full code review. Old expiry cannot safely cover authoring,
review and bounded execution. Never edit or silently override that expiry.

Read originals through existing owner-only checks. Validate historical
calibration/case0 with the existing pure receipt/accounting primitives before
consumption; historical transport timestamps remain checked against the original
window. Reading an expired chain grants no effects. Do not execute an old
entrypoint whose original authorization is expired.

The new persistent owner-only packet binds original directory/packet/run and all
case0/calibration/stopped file hashes, the same allocation/reserves/liabilities,
exact ordered original cases1–3 and body/pricing/backend/group identities, frozen
source/image/runtime manifest/config/pinned secrets, fresh instance/boot/PID1/
container generation/finance/counters, exactDENY/public403, and reset boundaries.
It also binds a new continuation ID/hash, immutable new created/expires,
backoff not-before, operations exactly batch:1-3/restart/retire, new source/test/
batch/wrapper hashes and exact supervisor/child/diagnostic argv.

Keep the original G1 source_binding and add a separate batch_source_binding.
Existing primitives receive an explicitly approved new in-memory transport view
with the new window; no saved original field changes. Child dispatch argv is
bound to that new expiry and new receipt format. Require every canonical reset
strictly beyond new expiry+600seconds.

Admission before first consumption requires at least1,600seconds remaining after
all code/packet reviews and current checks. A single1,600-second execution budget
runs inside the30-minute window; remaining-work/expiry checks precede every effect.
If an unconsumed packet misses admission, propose another exact packet. Never
extend or replay a consumed one.

## Explicit control-connection budget and witness change

Maximum **six ACA exec sessions**, including preparation:

| Stage | Exec sessions | Witness |
| --- | ---: | --- |
| Fresh preparation | 1 | Existing read-only structured snapshot: ready/process/finance/config/membership/counters; naturalCLI0 |
| Three paid cases | 1 | One fixed supervisor; children/diagnostics use local processes and pipes |
| Independent batch exit | 1 | Unchanged existing remote probe targeting supervisor |
| After100-second quiet period, before restart | 1 | Snapshot equal to final batch state |
| After actual ARM-observed replacement | 1 | One snapshot of changed healthy generation |
| Optional pre-retire freshness check | 0 or1 | Only if explicitly needed/reviewed; immediate retire reuses just-proved state |

ARM polls, raw exactDENY checks and bounded publicHTTPS403 checks use no ACA exec.
Share existing30-second pacing, including first invocation/failure. Do not call
f.denial wholesale: its four-exec pattern recreates the quota pressure. A pure
snapshot already independently GETs loopback readiness/admin/metrics and requires
naturalCLI0; it needs no additional readiness child/probe.

Preserve raw0/0DENY/noAllow, public403, same-instance loopbackready, source/pins,
financial/configuration/membership/counter checks. Explicitly review this
consolidated trusted witness; it is not identical original per-case control
transport and does not guarantee Azure admission. Any new429/Retry-After stops,
preserving consumed state.

## Consumption under the original lock

Acquire existing original execution.lock with exclusive nonblocking flock and
owner checks; hold it across bounded completion operations. Revalidate every
original hash/current baseline and absence of original case1–3 consumption guards.

Create/fsync a new create-only batch invocation guard, then create/fsync original
case-1-consumed.json, case-2-consumed.json and case-3-consumed.json **before
supervisor launch or any paid child**. Each guard records original
f.case_binding(original,index), retained reserve, continuation packet/invocation
hash, supervisor nonce and explicit remaining-case-batch ownership. Link the
immutable case0 baseline; do not invent future case2/3 previous-finance or passed
receipt hashes.

Verify all three committed guards before dispatch. Their presence and the absent
old standard passed chain block the old entrypoint from replay/advancement after
lock-holder death. Partial guard/fsync failure launches nothing, preserves exact
committed indexes/liabilities and stops. No guard deletion, artifact reconstruction
or silent replay is permitted.

On any uncertain batch/child/settlement/exit retain all three reserves, including
slots not proved dispatched. Stop at first failure; later children never run.
Further read-only reconciliation does not automatically reclaim or retry slots.

## Fixed supervisor, diagnostics and source transport

Author one frozen BATCH_PROGRAM with only ordered indexes[1,2,3]. It launches
the exact unchanged f.REMOTE_PROGRAM bytes once per index, never case0.
Request body/loopback URL/model/stream metadata remain the original fixed
one-short-word request, maxoutput128, accepted input64, retry0 and unchanged
SSE/usage/error semantics. No alternative body/index/model/URL/source is accepted.

Reuse unchanged LOADER_PROGRAM with a **separately bound BATCH_PROGRAM hash**.
Do not mutate f.REMOTE_PROGRAM, remote_command, collect or their pins. A narrow
new collector validates the original loader/READY plus new batch hash and longer
batch deadline. Retain loader10seconds,768-byte frames,16KiB input,64KiB
decompression, <=33argv items,2KiB/item,8-second transfer, ICANON/partial writes
and both complete raw/URL-encoded launcher lengths below2KiB. Measure actual
frozen source/envelope/argv before execution review; overflow returns for review.

The supervisor installs its alarm before imports/network. It obtains four
independent app snapshots: before child1 and after each paid child. Reuse unchanged
h.SNAPSHOT_PROGRAM inside four fixed read-only diagnostic wrappers that install
35-second alarms before imports. Their named diagnostic nonces identify owned
processes without changing snapshot source. Accept only the existing filtered
snapshot schema; raw stderr/console and credentials are withheld.

Paid child wrappers install an early10-second alarm before executing unchanged
REMOTE_PROGRAM, which installs its own45-second alarm. Each wall bound is55seconds
plus at most6seconds TERM/KILL cleanup. Actual argv retains a distinct named
--nonce CHILD_NONCE, bound to supervisor/index/source/argv hashes. Each child
has an owned process group and pipes; no nested ACA exec occurs.

Fixed control flow:

    validate exact indexes[1,2,3], hashes, expiry and boot/PID1
    before = bounded diagnostic; require prepared case0-derived baseline
    for index in [1,2,3]:
        require expiry/remaining child+diagnostic+cleanup budget
        run unchanged Responses child once; drain bounded records
        require complete START/HTTP200/terminal usage/DONE/clean EOF
        require waitpid exit0 and no matching child nonce in /proc
        after = bounded independent app diagnostic
        validate exact configured-price debit, accounts/config/counters
        emit accepted-case with original slot and predecessor linkage
        before = after
    require all child/diagnostic processes exited; emit batchDONE

Before admitting each next child, supervisor and later host validators require
unchanged boot/PID1/server/environment/config/models/group membership/cycle/
recovery totals, zero reservations/bounded residue, valid full usage, configured
estimated debit<=original reserve, exactly one target-group debit/remaining change,
unchanged other groups and exactly the model/backend200 counter increment.
Use the frozen pricing semantics/public original pricing fields, checked against
current pinned settings. Never derive app settlement solely from returned usage.

Supervisor alarm is375seconds:3*(10+45)=165 paid child seconds,4*35=140 diagnostic
seconds,7*6=42 cleanup seconds,28 framing/process-scan/validation seconds.
Loader+supervisor<=385seconds; local collector420seconds includes transfer/drain/
natural closure and must fit packet expiry. Global timeout signals the active
owned group before exiting. Abrupt supervisor death can leave a child alive until
its own alarm; without full evidence retain uncertainty and fence.

Bound each pipe/record at64KiB and total outer console at512KiB. Validate exact
redacted schema/order/index/nonces/source/argv hashes. No model text, raw SDK/CLI
data, credential or exception content is persisted.

## Honest batch receipts and independent exit

There is **one actual natural CLI0 receipt at batch end**. Do not create original
case1/2/3 CLI-closed/loader/transfer/exit files or standard case1/2/3-passed.json.
Internal per-child waitpid/nonce facts are labeled trusted-supervisor evidence.

New directory artifacts bind packet/invocation, actual loader/transfer/START,
four diagnostic observations, per-child redacted original-schema records and
process-exit facts, accepted-case chain, actual batchDONE/naturalCLI closure,
failure records and original slot/case0/predecessor hashes. Host validators
independently recompute usage/debit/config/accounts/counters and exact argv.

After successful closure launch one unchanged f.remote probe with new approved
transport window, targeting supervisor PID/start/boot/nonce. Require distinct
probe nonce, same boot/PID1, no supervisor target/nonce survivor, original probe
loader/transfer/START/PROBE/DONE hashes and actual probeCLI0. This proves supervisor
disappearance, not fabricated independent child probes. Complete successful
internal child evidence is separately mandatory; supervisor-only exit after
failure does not prove children or settlement.

Final acceptance needs all three ordered accepted cases, real outer closure,
independent supervisor probe and unchanged current ARM/fence/source. Do not
fabricate f.baseline(...,4); a narrow pure batch-chain validator returns final
verified state linked to the fully validated original case0 chain.

## Quiet, restart and retire with primitive checks

Start a host monotonic quiet clock when final batch state/closure is received.
The separate probe may run during it; restart waits at least100seconds after
that host receipt. Require rawDENY/public403/source/pins throughout. Take exactly
one postquiet snapshot; final finance/config/membership/counters/process must be
unchanged with no reservations. Ambiguous snapshot stops without retry.

Consume original restart guard with continuation/final-batch linkage under the
original lock before one revision restart. Reuse ARM all-revision ready/started
checks and180-second actual replacement gate. Poll ARM only until one healthy
changed container generation exists, then take the only replacement snapshot
inside that gate. Require changed process identity/generation and unchanged
canonical finance/debit/recovery/cycles/config/models/membership/no reservations/
no reseeding. RawDENY/public403 plus snapshot loopbackready corroborate the fence;
do not add f.denial's extra readiness/probe sessions. Persist a specifically
labeled continuation restart/persistence receipt, not fake old-stage completion.

Immediate retirement reuses just-verified replacement state with fresh rawARM/
public checks; an explicitly needed optional sixth snapshot is the only addition.
Consume retirement once under the same lock and use existing template-only min0
primitive, preserving every other field/DENY. Bound restart ARM command+polling
to248seconds (<=68 command +180gate) and retirement patch/verification/worker
observation to180seconds within the shared budget. No exec after retire.

Enumerate all revisions/workers via ARM. Distinguish observed zero workers from
min0 configured with worker pending. Report last verified postreplacement finance
and actual receipt hash, **no new post-retirement finance observation**. This
module never changes production.

## Verification and independent approval

Tests cover immutable original/case0 linkage; fresh versus historical window/reset
guards; exact three cases/body/pricing/source/argv; lock/partial/fsync consumption
failure and old-entrypoint refusal; all child/diagnostic timeout/cleanup/nonzero/
partial/duplicate/late/survivor paths; valid stream usage and debit/counter/config/
membership/cycle drift stopping before next child; no synthetic per-case CLI
receipt; one real outer closure plus supervisor probe; abrupt death retaining
liabilities; no retries/reconnects; <=6connections;100-second quiet clock; changed
healthy ARM generation before one replacement snapshot; ambiguous restart/min0
and truthful last-finance retirement.

Run focused/dependent/full applicable checks,>=80% new-module coverage,
Ruff/format/Mypy/native controlled process/PTY tests, applicable Sonar and
independent contextual code review. Freeze programs/wrappers/helper/test hashes.
Prepare/review exact fresh packet/command envelope before consumption/provider
effects. Original files and source pins remain unchanged.

