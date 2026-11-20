# Azure large intake planning evidence

| Item | Evidence |
| --- | --- |
| Current source | Repository read-only inspection November 20: common bytearray/copy/decode path, strict loader, route offload selection, estimator bounds, Azure adapters and signed worker ownership |
| Current limits | Global default 2 MiB/ceiling100 MB; parser depth32/work16384; Azure Anthropic4 MiB history and MAI64 KiB prompt are distinct current constraints |
| Prior research | [Research and cited sources](../table-production-autoscaling/azure-payload-research.md) and [review](../table-production-autoscaling/azure-payload-research-review.md), accessed October 30; no fresh external-source verification by this author |
| Current authorization | User selected finishing the production router while deferring the experimental watchdog; parent owns current Table acceptance/migration |
| Planning provider | Disclosed Sol fallback after coordinating Muse402; no retry/new billing action by this author |
| File ownership | Only this new plan folder changed; existing dirty watchdog/other source preserved |
| Benchmark/implementation | None performed. CPU/memory, 1 GiB envelope, admission32/one large lane and readiness thresholds are candidate design values, not measurements |
| Independent review | Pending; author does not approve own plan |
| Deployment | None performed by this author; Table migration, payload deployment and autoscaling remain separate technical gates |

Do not reuse historical coverage or deployed image assertions as evidence for this new feature. Append actual candidate hashes, measurements, observed results and review verdicts after the responsible independent sessions execute them.

## Phase 1 benchmark candidate — November 20

Only `scripts/quality/azure_intake_benchmark.py` and
`tests/unit/test_azure_intake_benchmark.py` were implemented by the designated
single writer. No runtime, dependency or G1 helper changed.

- Focused tests: **33 passed**, benchmark-module coverage **81.69%**.
- Focused Ruff/format and Mypy: passed.
- Frozen script SHA-256: `cd044bd899f5f80350b056097f914214dcaf2c386772086cca3fda80aeb1816c`.
- Frozen test SHA-256: `3fc80fc7cc0a3081548749aa572c0e33297eae08dde1fdf9199ba2891eabca33`.
- Unit cases verify valid exact-size PNG/Base64 generation, real common/strict
  parsing, unchanged conservative estimator, Azure deployment rewrite and HTTPX
  JSON serialization, consuming-mock receipt, no-provider intake failures,
  independent readiness collection, and exact labeled CID/network ownership on
  startup timeout/cleanup failure.
- The harness uses one current-image worker constrained to 4 CPU / 8 GiB,
  cached image only, a fresh internal Docker network, a separate 256 MiB mock,
  streamed host fixture and independent host observer process. All container
  mounts/root filesystems are read-only; only the exact created labeled IDs may
  be removed. Retained resource IDs are reported in numeric-only result metadata.
- Current and minimal-copy modes call existing strict parsing, estimator and
  Azure rewrite helpers; minimal-thread is a comparison candidate. These are
  helper-pipeline measurements, not full routing/credit-reservation or real
  provider-acceptance evidence. Benchmark-only 1 GiB ceiling bypass is explicit.
- Current Azure PricingConfig lacks image token bounds: the benchmark preserves
  conservative Base64-text estimation rather than inventing media rates.
- No Docker benchmark, large fixture, provider traffic, Azure change, or measured
  capacity result occurred before the candidate was frozen for independent
  harness review. Linux/amd64 on the current arm64 Docker host uses emulation;
  performance conclusions must disclose that limitation.

Proposed commands after independent harness review (owner-only output directory
must already exist):

```bash
.venv/bin/python scripts/quality/azure_intake_benchmark.py run --image grimsugar.azurecr.io/foundry-router@sha256:36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4 --mode current --content-bytes 1048576 --model-last --output /private/tmp/foundry-intake-bench-20261120/current-small.json
.venv/bin/python scripts/quality/azure_intake_benchmark.py run --image grimsugar.azurecr.io/foundry-router@sha256:36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4 --mode minimal --content-bytes 1048576 --model-last --output /private/tmp/foundry-intake-bench-20261120/minimal-small.json
```

Only after those bounded smoke runs and reviewed resource confinement pass,
repeat the selected modes using fresh result files with content sizes
511,999,999 and 536,870,911 bytes. Record raw content, Base64 and full JSON sizes,
cgroup peak, concurrent readiness and truthful failed-capacity/OOM results.
A413 or incomplete pipeline is not a capacity pass. No paid giant request is
needed or authorized by these commands.

## Internal-network amendment candidate — November 20

Implemented only after the independently approved [network amendment](network-amendment.md)
and [review](network-review.md), under the designated single-writer handoff.

- Frozen script SHA-256: `7a40d12b5ad2b64707c8600360eaf8e5fd981d1a88ba03f1f08f776f862ba342`.
- Frozen test SHA-256: `e880b7eecf8db9a528e23f249cbc6a508a891113e4481caccb39351a22f73d85`.
- Focused benchmark unit tests: **94 passed**, module coverage **87.39%**.
- Focused Ruff, formatting and Mypy with `MYPYPATH=src`: passed.
- Three same-image containers use one owned internal network: worker4CPU/8GiB,
  mock1CPU/256MiB and driver1CPU/512MiB. No ports are published. Each actual
  container's running state, memory/swap/CPU/PID limits, read-only root/mounts,
  dropped capabilities, no-new-privileges, image ID and sole network membership
  are checked before opening the dispatch gate.
- The gate is an empty host-controlled file in a read-only driver mount; its
  dedicated directory is readable by the image's unprivileged user while the
  containing host temporary directory remains owner-only. The driver waits for
  worker/mock liveness, spawns the separate readiness process outside the worker
  cgroup and streams the unchanged synthetic fixture to `worker:8000`.
- Driver wait is bounded by the declared run timeout. Its final JSON line is
  strictly parsed with a64KiB bound and a metric-key allow-list; driver output
  cannot overwrite ownership/control metadata. Capacity requires successful
  pipeline receipt, explicit benchmark ceiling/no-credit-admission markers,
  readiness/memory bounds and complete cleanup. Malformed/sluggish readiness,
  driver failure, OOM and retained resources cannot pass.
- Result evidence preserves requested content/wire sizes and safe role-specific
  status/exit/OOM plus failure stage, including failures before receipt. Cleanup
  inspects exact labels and IDs before removing driver, worker, mock and network.
- No Docker container, fixture, provider request or Azure mutation was run by
  the author for this amended candidate. Independent code review and fresh small
  smoke runs in both current/minimal modes remain mandatory before large probes.
  Any later measurements retain the Linux/amd64 emulation limitation.

The parent separately requested a bounded G1 test-only correction: the strict
reset-margin test now uses an exactly representable whole-second expiry. Its
three599/600/601 boundary cases and the full140-test G1 unit suite passed; G1 test
SHA-256 `6c6a9a236a4b628ab7708a726d68a327c67ebaf49e89653705a1de5ae27609a9`.
No G1 capsule/runtime source changed in that correction, and its test ownership
was immediately released.

## Process measurement candidate — November 20

Implemented after independent approval of
[process measurement amendment](process-measurement-amendment.md), plan SHA-256
`11a56f26b802594b00b9256bede82866fc7f6b910dd4bb0b3031873faad0878a`.
Only the benchmark script/tests and this evidence changed during the handoff.

- Frozen script SHA-256: `ac4cfaf7f37e102e1491c61a8c807e893efed7a9b77b5ccebafb8222a5b63a35`.
- Frozen test SHA-256: `a2156b66409e5f67fece6f113c63beebacad7fd85daa50d8bb5945bfd7be13df`.
- Focused unit tests: **130 passed**, benchmark module coverage **94.40%**.
- Ruff, formatting and Mypy (`MYPYPATH=src`) passed.
- The existing modes now separate receipt/EOF finalization, minimal decode/strict
  parse, estimate/rewrite, actual HTTPX encoding, digest and transport timings.
  Common `request_body` remains the actual runtime helper; its internal combined
  finalization/decode/strict parse is not claimed as a finer measurement.
- The new `process-spool` mode uses one child inside the measured worker cgroup
  with private 0700 directory/0600 input and output files in worker-local bounded
  2,304 MiB tmpfs. Each file has a separate 1 GiB ceiling. Parent chunk writes and
  reads are at most 1 MiB; no parsed body or encoding crosses IPC. The whole
  worker/descendant/tmpfs memory is measured, with cgroup file/shmem/anon snapshots
  reported separately and shmem not added to file again.
- Child runs actual strict parsing, unchanged conservative estimator/Azure
  rewrite and actual public HTTPX JSON encoding. Full-object temporaries remain
  counted. Giant preflight supports only the canonical ASCII PNG/Base64 fixture;
  small Unicode/whitespace/nested parity cases remain at most 1 MiB. This is not
  a general production large-JSON/Unicode serializer or a runtime feature.
- Parent consumes bounded strict allow-listed child metadata concurrently with
  child wait, suppresses raw stderr, proves child exit before output delivery,
  and checks exact mock byte-count/SHA256 parity. Child start/read/decode/parse/
  estimate/rewrite/preflight/encoding/write, parent spool/read/transport/cleanup,
  child lifetime/RSS and bounded parent loop lag are recorded. External readiness
  remains the independent driver observer and its 5 second failures are censored
  observations, not a claim that stalls ended at 5 seconds.
- Cancellation waits for actual outstanding file-I/O completion, then proves
  child exit using bounded terminate/kill waits before owned cleanup. Unknown
  termination retains spools and cannot pass cleanup/capacity. Host stops only
  the exact labeled worker and verifies stopped state before scratch removal
  when child state remains unknown; that forced shutdown remains failed capacity.
- Tests include actual small host child processes and a full ASGI/respx process
  route, exact HTTPX bytes/estimates/digests, input crossing chunks, strict errors,
  preflight-before-encoding refusal, short writes, metadata bounds, repeated
  cancellation while I/O remains active, child termination/unknown-state
  retention, preserved nonzero-child stages, outbound disconnect and partial
  creation cleanup. They perform no provider calls.
- Author ran no Docker container/probe, giant fixture, provider request or Azure
  mutation. Independent code review and fresh instrumented current/minimal and
  process small Docker smoke cases remain mandatory before large probes. Current
  host tests use macOS Python 3.14; target image's Linux/amd64 Python/runtime and
  tmpfs confinement require those independent probes. Emulated helper success
  cannot establish native ACA or production readiness.

Source/test ownership was frozen and released for the parent's separately
approved G1 correction. No G1/runtime/dependency source was changed by this
candidate author.

## Native Unicode measurement extension candidate — November 20

Implemented only the independently approved measurement increment and
[native-host amendment](native-host-amendment.md), amendment SHA-256
`48a56ddd29c55bd6bb65f352684aa6939ac1832fc9b2e8d8af8e03d4b6f46b4d`.

- Frozen benchmark SHA-256: `dd3e4a6334e554709a4fb2b7353891c3dd5d1b5fffdadf96be3c8f11f4079bc4`.
- Frozen tests SHA-256: `2c62abae8ff354bc25d8522aacae3053bd14731f6d2ff8f236e46c7824c5cf8b`.
- Focused tests: **155 passed**, benchmark coverage **94.66%**; Ruff/format and
  Mypy with `MYPYPATH=src` passed.
- Fixture options preserve default `image`, add `image-unicode` and
  `image-unicode-escaped` with fixed ordinary 8 KiB instructions/bounded metadata,
  and `text-unicode` containing exact declared UTF-8 text bytes with one late
  emoji (at most 8 MiB). Generated literal/escaped image forms parse identically;
  model-first/last and exact streamed wire-size checks remain.
- The fixture-only preflight accepts those explicit fixed metadata/text forms,
  counts their actual pinned HTTPX JSON encoding and refuses other large text or
  arbitrary metadata. Current strict parser and real HTTPX encoder are unchanged.
  No general serializer, AST, runtime feature, dependency or worktree code changed.
- Explicit `--worker-memory-gib` accepts only 6 or 8, preserving default 8.
  Container inspection checks the selected actual memory and disabled-swap ceiling.
  Receipts separately record `target_memory_bytes` (8 GiB),
  `enforced_memory_bytes` (selected 6/8 GiB), and observed `cgroup_limit_bytes`.
  Peak acceptance still uses 70% of the 8 GiB target, and also requires actual
  cgroup/enforced-limit identity, no OOM, original readiness/child/cleanup gates.
  Requested/inspected/reported mismatches cannot pass; source never labels 6 GiB
  enforcement as 8 GiB. The fixture/default memory paths remain compatible.
- Tests include real small Unicode-image and 8 MiB late-emoji host helper cases,
  strict parse/estimate/HTTPX byte+digest parity, narrowed preflight refusals,
  actual-versus-target memory checks, memory/swap mismatch before dispatch and
  unsupported memory options before Docker. These are local unit measurements,
  not native Linux performance/capacity evidence.
- No Docker/native/cloud/provider execution occurred in this authoring increment.
  Walnut shared-host headroom/pressure, exact cached image/transfer/coordinator
  socket/mount permissions and reviewed execution packet remain parent gates.
  Success under an actual 6 GiB native ceiling would be conservative evidence
  against the intended 8 GiB target, not dedicated CPU or deployed ACA evidence.

Source/test ownership was immediately frozen/released for the urgent separately
owned G1 increment. Original G1/helper/pyproject/runtime and isolated runtime
worktree files were not edited by this author.
