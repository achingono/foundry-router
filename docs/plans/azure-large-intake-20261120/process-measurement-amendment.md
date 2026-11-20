# Process-isolated helper measurement amendment

Status: **Proposed; requires independent approval before source implementation.**
This amendment covers the existing local no-provider benchmark only. It does not
approve runtime intake features, a production 1 GiB envelope, credit/admission
integration, a deployment, new Azure infrastructure or a general JSON serializer.
The author is not the independent reviewer. Preserve frozen G1/runtime source and
all unrelated edits; the sole writer owns only the benchmark script, its tests
and this plan's evidence after a new explicit handoff.

## Observed trigger and limits of the evidence

The saved `current`, `minimal` and `minimal-thread` large repeat01 results under
`/private/tmp/foundry-intake-bench-20261120/` all received 511,999,999 content bytes,
682,666,830 JSON wire bytes and 682,666,846 rewritten bytes at the consuming mock.
Their worker cgroup peaks were 2,143,449,088,2,142,769,152 and2,143,244,288 bytes,
respectively, below 70% of 8 GiB. Each completed without OOM, with verified
confinement and exact owned-resource cleanup, but each had **two readiness
failures**, with maxima 5.055,5.078 and5.045 seconds. Therefore **all three failed
the capacity gate**. Combined intake/parse was 15.803,15.009 and14.676 seconds;
combined encoding/transport was 14.930,14.921 and14.508 seconds. Estimate/rewrite
were submillisecond for these fixtures.

These are Linux/amd64 helper-pipeline measurements on an arm64 Docker host using
emulation. They neither establish the exact stall source nor predict native ACA
latency. The shared 5 second observer timeout also censors failed calls: report
failures and timeout duration instead of claiming measured stalls ended at 5 seconds.
Do not weaken the existing 2 second readiness gate, discard timeouts or call the
memory success a capacity pass. The approved phase1 failure rule permits a
concrete separately reviewed process comparison at this point.

## Smallest comparison candidate

Keep the same three cached-image containers, synthetic credentials, fresh owned
internal network, no published ports and confinement-before-dispatch gate. Keep
worker 4 CPU / 8 GiB/no swap, driver 1 CPU / 512 MiB and mock 1 CPU / 256 MiB. Generator and
independent readiness observer remain outside the worker cgroup. Add only one
benchmark mode, `process-spool`, and one nonserver child command in the mounted
benchmark script. No dependency, image build, provider route, application source
or shared executor modification is required.

1. The authenticated benchmark parent keeps its existing one-case-per-worker
   gate, which permits one active case and no queued independent work. It owns
   the entire case until child exit, transport completion and spool cleanup are
   proven. Create one unpredictable owner-only directory and two 0600 exclusive
   files in a **worker-local ephemeral tmpfs** at `/scratch`. Mount size is
   2,304 MiB; input and output have separate hard 1,073,741,824 byte maxima. This
   is deliberately RAM-backed scratch, not a claim that disk offload saves RAM.
   Verify the exact tmpfs bound/options before dispatch. Input/output pages,
   child allocations, parent buffers, threads and descendants all remain
   charged to the measured worker 8 GiB cgroup. Read memory.peak and memory.stat;
   report file/shmem values without double-counting shmem inside file.
2. Parent consumes `Request.stream()` asynchronously. Count actual bytes before
   each write and reject a crossing chunk before writing it. Content-Length is
   only an early bound hint. Write each received chunk with one awaited bounded
   file-I/O submission; do not accumulate body bytes or queue writes. Close the
   input file after EOF. Slow receipt, disconnect and deadline use the same
   case-owned cleanup path. Input may never exceed its per-file bound.
3. Spawn exactly one child with the same Python/image/user in the **worker**
   cgroup. It receives only owned private paths, the declared case deadline and
   synthetic control values, never a pickled body. Child performs bounded input
   read, UTF-8 decode, the existing `load_bounded_json` strict parser and existing
   object/model/stream checks, unchanged conservative estimate, and actual
   `AzureAdapter.build_upstream_body`. Retain duplicate/nonfinite/depth/work
   validation and estimate/physical-deployment parity. Release unnecessary raw
   and decoded representations before the next stage; count any overlap in
   cgroup peak. Do not implement an incremental parser or alter estimator rates.
4. Child uses **the actual HTTPX JSON encoder**, through a public
   `httpx.Request(..., json=upstream).content`, then writes the resulting bytes
   to the bounded output file in at most 1 MiB pieces and closes it. This retains
   the full-object encoding allocation as part of the experiment. Confirm exact
   byte parity against current HTTPX for small fixtures first. Do not silently
   change separators, Unicode escaping, ordering or headers to improve results.
   Initial giant probes are restricted to the existing canonical ASCII
   PNG/Base64 fixture. Its supported shape/ASCII alphabet and fixed scalar
   metadata permit a conservative encoded-size preflight before encoding;
   reject a predicted-over-bound output without encoding it. Small Unicode,
   whitespace and structural parity cases are at most 1 MiB and also have a
   conservative expansion bound. A general large arbitrary/Unicode body is
   outside this candidate's approved envelope until separately measured and
   reviewed. Check actual encoded length again before writing; no oversize
   prefix or partially encoded body reaches the mock.
5. Child emits at most 64 KiB of strict numeric/controlled metadata containing
   phase timings, bytes, digests, estimate and rewritten-model evidence, never
   prompts, Base64, body fragments or credentials. Parent reads metadata with an
   actual 64 KiB + 1 bounded pipe read while waiting for the exact child. Reject
   invalid/oversize metadata, unexpected paths or nonzero exit. **Successful
   child exit must be observed before parent starts outbound transport.** Parent
   never receives the giant parsed object or encoding through IPC.
6. Parent streams the owned output file to the same consuming mock using one
   awaited at most 1 MiB read per send, explicit JSON Content-Type and actual
   Content-Length. Send `content=async_iterator`, rather than `json=...`, so no
   second giant encoding occurs. Preserve byte identity; send in chunks with a
   declared length, rather than changing HTTP framing to Transfer-Encoding:
   chunked. The mock consumes to EOF and returns byte count plus streaming
   SHA256; driver/child digests prove received payload identity. Complete the
   response, prove child exit, close handles and unlink only the exact owned
   files/directory before releasing case ownership or returning success.

## Timing and responsiveness instrumentation

| Metric | Measurement boundary |
| --- | --- |
| Parent intake | Request start through last actual byte/EOF; record receipt separately from spool writes |
| Parent input spool | Sum of bounded write waits, bytes and close duration; overlaps receipt and is not added twice |
| Child startup/read | Spawn to child-start metadata; bounded input read duration/bytes |
| Child decode | UTF-8 decode duration, raw release point |
| Child strict parse | Actual strict loader duration including its current byte/depth/work safeguards; decoded-text release point |
| Child estimate/rewrite | Separate unchanged estimator and Azure adapter durations |
| Child encoding/write | Exact HTTPX encoding duration, bounded output write/close duration, encoded bytes/digest |
| Child completion | Spawn-through-proven-exit duration, exit code and termination evidence |
| Parent outbound | Output read waits, first-send through mock EOF/response, digest/count parity |
| Cleanup | Child wait/termination, handle closure, owned unlink and final response duration |
| Resource/loop evidence | Whole-cgroup peak/limit and file/shmem snapshots; bounded parent event-loop heartbeat count/max lag and external readiness samples/failures/max |

Add receipt-EOF boundary timing to existing modes through the benchmark's counted
receive wrapper while retaining the actual common `request_body` call. Label its
post-EOF work as combined finalization/decode/strict parse: the runtime helper
is opaque and must not be monkey-patched or rewritten to claim finer timings.
For the minimal modes, time their explicit benchmark decode and strict parse
separately. For all existing modes, time the actual public HTTPX JSON encoding
before transport and pass the identical encoded bytes as content; prove parity
on small fixtures. This comparison changes only timing visibility and separates
encoding from transport, not parser/provider semantics. Report the instrumented
candidate hash; historical combined timings remain separate evidence.

A parent coroutine samples loop lag at a fixed bounded interval throughout the
case, with at most 10,000 samples and no body data. External readiness remains
an independent process in the driver, continues through all work and cleanup,
and remains authoritative for the 2 second gate. Record successful calls and
failed/time-limited calls. Do not infer parser-versus-encoder stall causality
from aggregate readiness alone; correlate stage intervals and loop lag.

## Deadline, error and cleanup contract

Retain one absolute 120 second benchmark case deadline covering intake, child and
transport, with the existing 240 second host run bound. No queue, retry or provider
traffic is introduced. Parent periodically waits asynchronously for the child
and checks the same deadline/disconnect. A cancellation or any intake/parser/
estimator/encoding/output/mock error retains case ownership and files until
child termination is proven. Send terminate to the exact child, wait at most
2 seconds, then kill that exact child if needed and await exit for at most 5 seconds.
Never signal a PID/name discovered by a broad search. Keep the observer running
while proving cleanup. Log only controlled failure stage, error class, actual
byte counts, child PID/exit/termination and owned-resource identities.

Do not delete spools, release the lane or declare cleanup success while child
state is uncertain. If bounded termination cannot be proven, retain ownership
and the exact private artifacts, return failed-capacity metadata to host control
when possible, and report the retained worker identity. Host may stop only its
exact labeled worker container to prove the whole process tree gone before
removing its scratch; record that forced shutdown separately. Such a case
cannot pass capacity or normal-cleanup acceptance. Container OOM/exit and pipe
failure require role-specific evidence and the same exact-resource lifecycle.

## Verification and stop rules

Before Docker measurements, obtain independent plan approval, explicit source
ownership, meaningful tests, at least 80% benchmark coverage, Ruff/format/Mypy
and independent frozen code review. Tests cover exact small HTTPX bytes and
estimates (model-first/model-last, Unicode, whitespace, nested/tool metadata),
strict malformed input, actual crossing chunks/declared lengths, input/output
bounds and conservative preflight refusal, no provider calls, one active lane,
short/partial writes, child start/nonzero/oversize-metadata failures, slow receipt/
mock, deadline/disconnect/cancel at each phase, terminate/kill escalation,
unproven-exit retention, no IPC body, spool permissions/lifetime and exact
container/network cleanup. Test byte-count **and SHA256 parity** with the mock;
child exit precedes outbound delivery and successful cleanup. Record all phase
and loop instrumentation as benchmark-only behavior.

After review, first run fresh 1 MiB current/minimal instrumentation parity smoke
cases and a process-spool smoke case. Confinement, actual tmpfs limit, successful
child exit, no retained handles/files, pipeline byte/digest parity and readiness
must pass before large probes. Then run the process candidate at 511,999,999 and
536,870,911 content bytes with fresh results and the same shape. Record raw,
Base64 and complete wire/output bytes, tmpfs/cgroup/child lifetime, all timings,
readiness/loop failures and exact cleanup. No paid giant request is authorized.

Required acceptance remains whole-cgroup peak at most 70% of 8 GiB, no OOM or
retained/unproven worker, full consuming-mock success and maximum readiness at
most 2 seconds with zero failures. A supported idle failure is a failed capability
gate, not successful overload handling. Stop this candidate if either size
fails. Native Linux/amd64 validation on the intended resource shape and the full
provider/operation/encoding matrix remain release prerequisites; do not add
Azure infrastructure or reuse emulated helper success as production readiness.
Return measured results and the smallest resulting concrete runtime proposal
for independent review before any application or deployment change.
