# G2 read-only whole-table scan amendment

Status: **Proposed for independent review before implementation.** This amendment
implements only the whole-table emptiness observation required by activity 3 of
[the approved staged G2 plan](activities.md). It grants no production mutation,
provider dispatch, ingress restoration, historical replay or additional allowance.

## Ownership and smallest change

After independent approval and a sole-writer handoff, add one narrow module,
`scripts/quality/production_table_scan.py`, and its unit tests,
`tests/unit/test_production_table_scan.py`. Keep the module limited to the fixed
read-only source below, pure packet/argv/record/receipt predicates, one bounded PTY
collector and a thin observation function called explicitly by the parent
operator. No CLI workflow, allocation, recovery engine, generic command executor,
row initializer, deployment logic or arbitrary remote source is added.

Reuse `table_fenced_acceptance` (`f`) and the existing acceptance/recovery helpers
for shared pacing, owner-only/create-only artifact checks, hashing and the
unchanged independent exit probe. Do not change `f.REMOTE_PROGRAM`,
`f.LOADER_PROGRAM`, `f.collect`, their hashes or their source-binding predicates.
The scan cannot pass through `f.collect`: that collector requires the frozen
loader handshake and G1 program hash. A small direct-command collector is required;
copy only the established PTY natural-closure mechanism. The existing
`production_table_cutover.py` stays pure and unchanged.

The parent retains ownership of the exact G2 packet, approval, table creation,
scoped grants, fencing, secret preparation, writer stop, template changes,
paid cases, restart and restoration. Existing explicit one-use operations govern
those stages. G2 preserves the whole production roster and later uses the unchanged
G1 case transport with reviewed temporary single-candidate pools. This observation
does not call G1 prepare/execute or its strict two-model roster predicate.

## Preconditions and exact binding

Production effects still require completed G1 and exact G2 execution review.
Before invoking this probe, the parent supplies one fresh, persistent, owner-only
G2 run directory and the exact reviewed packet. Its immutable fields include:

- `run_id`, actual packet file hash, `created` and `expires`; no expiry extension.
- Exact subscription/resource group/app/container, revision and replica from
  fresh all-revision/worker discovery. Bind the current boot ID and PID1 start ticks
  from the existing structured snapshot. A replacement invalidates the operation.
- Current immutable image/runtime/dependency provenance and expected production
  UAMI resource/principal/client identities. Verify the current app's identity map
  and resolved `FOUNDRY_AZURE_CLIENT_ID` equal that UAMI client ID.
- The reviewed HTTPS Table endpoint and the two distinct newly created dedicated
  credit/health table names. Bind the actual storage/table resource identities and
  table-scoped grants through parent observations; do not invent identifiers.
- The unchanged `f.source_binding()` in the field `source_binding`, which the
  existing probe verifies, plus a separate `scan_source_binding` for the new module,
  its tests and the embedded scan SHA256. Do not replace or weaken the G1 binding.
  Include the actual helper/loader/probe and dependency hashes in review material.

The parent verifies there is still exactly the expected memory worker and no
deployed writer targeting either new table. The scan runs before Table initialization;
it never compares new table names against old memory-mode table environment fields.
Fresh discovery and packet/source checks occur after pacing and before exec, and
instance continuity is checked again before accepting the receipt.

This is a sequence of two service observations, not an atomic snapshot across
tables. Emptiness is valid at the scan times under the no-writer precondition.
Changed grants, configuration, instance, packet/source, unexpected activity or an
uncontrolled writer invalidate it. Do not infer continued emptiness from an expired
or uncertain scan. The parent explicitly reconciles any role-propagation failure;
the helper never polls or retries a failed scan.

## Fixed remote source and argv

The following source, including its final newline, is the proposed canonical
`SCAN_PROGRAM`. No endpoint, table name, identity or model value is interpolated into
the source. Only the ordered public argv below varies with the exact packet. This is a
verbatim protocol-source record; preserve its bytes rather than reformatting it.

```text
import os,signal
signal.signal(signal.SIGALRM,lambda *_:os._exit(124));signal.alarm(45)
import asyncio,hashlib,json,sys,time
nonce="";binding=""
def require(ok):
 if not ok:raise ValueError("invalid scan")
def emit(kind,**v):
 print("FR_TABLE_SCAN:"+json.dumps(dict(kind=kind,nonce=nonce,binding=binding,**v),separators=(",",":")),flush=True)
def ticks(p):
 return open("/proc/%s/stat"%p).read().rsplit(")",1)[1].split()[19]
async def scan():
 from azure.data.tables.aio import TableClient
 from azure.identity.aio import ManagedIdentityCredential
 async with ManagedIdentityCredential(client_id=client,retry_total=0,connection_timeout=5,read_timeout=10,logging_enable=False) as credential:
  for i,t in enumerate((credit,health)):
   pages=0
   async with TableClient(endpoint,table_name=t,credential=credential,retry_total=0,connection_timeout=5,read_timeout=10,logging_enable=False) as table:
    async for page in table.list_entities(results_per_page=1,select=["PartitionKey","RowKey"]).by_page():
     pages+=1;require(pages<=64)
     async for _ in page:
      emit("nonempty",table=i,rows_observed=1);return 4
   emit("empty",table=i,pages=pages,rows_observed=0,empty=True,exhausted=True)
 return 0
try:
 endpoint,credit,health,app,client,boot,app_start,expires,flag,nonce=sys.argv[1:]
 binding=hashlib.sha256(json.dumps(sys.argv[1:],separators=(",",":")).encode()).hexdigest()
 require(flag=="--nonce" and os.environ.get("CONTAINER_APP_NAME")==app and os.environ.get("FOUNDRY_AZURE_CLIENT_ID")==client and os.environ.get("IDENTITY_ENDPOINT") and os.environ.get("IDENTITY_HEADER"))
 identity=dict(pid=os.getpid(),start=ticks(os.getpid()),boot=open("/proc/sys/kernel/random/boot_id").read().strip(),app_start=ticks(1))
 require(identity["boot"]==boot and identity["app_start"]==app_start and time.time()<float(expires))
 emit("start",**identity,utc=time.time())
 code=asyncio.run(asyncio.wait_for(scan(),35))
 if code:sys.exit(code)
 emit("done",ok=True);signal.alarm(0)
except Exception:
 emit("error",code="scan_failed");sys.exit(2)
```

Canonical argv after Python's `-c` code is exactly:

```text
ENDPOINT CREDIT_TABLE HEALTH_TABLE APP CLIENT_ID BOOT_ID PID1_START EXPIRES --nonce NONCE
```

The actual process command line retains the separate `--nonce NONCE` tokens, so
the unchanged G1 independent probe can find a surviving scan process or descendants.

The early 45-second alarm bounds imports, managed identity access, scanning and
cleanup. The asynchronous scan has a separate 35-second absolute deadline.
Both the credential and Table clients receive zero-retry settings, 5-second
connect and 10-second read timeouts and disabled HTTP logging. Requiring the ACA
identity endpoint/header environment and the exact production client ID prevents
a developer or default-credential fallback. Never persist those endpoint/header
values or token material.

For each table, `list_entities` has no filter. The page size is one; every
continuation is traversed, including empty intermediate pages, with a maximum of
64 pages. The first observed entity immediately produces a redacted nonempty
failure and stops. A page cap, timeout, identity mismatch, SDK/auth/close failure,
missing table or incomplete continuation never proves empty. The client and
credential close successfully before DONE. No `create_table`, entity mutation,
`build_stores`, `sync_from_settings`, runtime lifespan or row initialization runs.

A prior local inspection of the installed SDK confirmed
`list_entities(results_per_page=..., select=..., **kwargs)` and asynchronous paging.
The existing adapter's `query_entities` is partition-filtered and is unsuitable
for whole-table proof. Pinned deployed package versions must still be verified
against current provenance before live use.

Proposed source SHA256:
`aafdd2d5a3ee5ac09f20a57cc1b326f3f73e5a1ff536632fd228b4de0a60df2f`.

Measured locally without execution: source **2,041 bytes**; compressed launcher
**1,442 raw bytes / 1,562 URL-encoded bytes**, excluding public argv. These figures
are not proof that the final packet command fits. The pure command builder must
measure the complete command and require both forms to be strictly below 2,048
bytes. If the concrete packet does not fit, refuse and return for review; never
substitute arbitrary code, silently use the G1 loader, or truncate arguments.

The exact launcher shape is:

```text
python -c "import base64,zlib;exec(zlib.decompress(base64.b64decode('FIXED_BASE64')))" ENDPOINT CREDIT_TABLE HEALTH_TABLE APP CLIENT_ID BOOT_ID PID1_START EXPIRES --nonce NONCE
```

`FIXED_BASE64` is deterministically derived from the one frozen source, using
zlib level 9. The builder emits validated ASCII atoms without shell interpolation.
The local Azure command uses an argv list and `shell=False`:

```text
az containerapp exec --subscription SUBSCRIPTION -g RESOURCE_GROUP -n APP --revision REVISION --replica REPLICA --container CONTAINER --command COMPLETE_FIXED_COMMAND
```

## Pure interfaces and validation

Use these small interfaces rather than another operational framework:

1. `scan_argv(packet, nonce) -> list[str]`: require the fixed packet schema subset,
   actual finite unexpired timestamps, exact identity/table/instance binding and
   exactly ten ordered tokens above. Nonce is 32 lowercase hexadecimal characters;
   client/boot IDs are canonical UUID strings; PID1 start is a positive decimal
   string; expiry is a finite canonical decimal representation of the packet's
   unchanged expiry. Table names follow Azure's 3–63 alphanumeric characters with
   a leading letter and must differ. Endpoint is an exact reviewed HTTPS origin,
   optionally ending in one slash, with no credentials/query/fragment/custom port
   or extra path. All public command tokens are bounded ASCII atoms; reject control
   bytes, whitespace, quotes, backticks, dollar signs and shell metacharacters.
   Target discovery values go only into the local argv list. Validate all lengths
   before command construction; do not accept a caller-supplied source/command.
2. `scan_binding(argv) -> str`: SHA256 of the UTF-8 canonical
   `json.dumps(argv, separators=(",", ":"))`, exactly as the child computes it.
3. `scan_command(packet, nonce) -> str` and `exec_argv(packet, command) -> list[str]`:
   build the exact fixed launcher/target flags and enforce both complete command
   byte limits. Bind source hash, argv hash and command hash in the invocation
   artifact and exact review. Reject mismatches or duplicate/injected options.
4. `scan_record(line, nonce, binding) -> dict`: bounded strict JSON object decoder
   with duplicate-key and nonfinite-number rejection, exact keys and types,
   matching nonce/argv hash and only the schemas below. No coercion of Boolean
   values to integer fields. A line with two prefixes is invalid.
5. `validate_scan_receipt(packet, path) -> dict`: reread all owner-only artifacts,
   validate order, instance/time/command/source bindings and hash linkage, reconstruct
   both scan and independent-probe argv, and return a success observation only
   when every condition below holds.

Every remote record includes exactly `kind`, `nonce` and `binding` plus:

| Kind | Additional exact fields | Validation |
| --- | --- | --- |
| start | pid, start, boot, app_start, utc | PID integer >1; start/app_start positive decimal strings; boot exact packet UUID; app_start exact packet ticks; finite utc inside trusted send/receive bracket ±2 seconds |
| empty | table, pages, rows_observed, empty, exhausted | table strict integer 0 or 1; pages strict integer 0–64; rows_observed strict integer zero; both Boolean flags exactly true |
| nonempty | table, rows_observed | table strict integer 0 or 1; rows_observed strict integer one; always failure |
| done | ok | Exactly true; permitted only after empty table0 and table1 |
| error | code | Exactly scan_failed; always failure, with no raw exception/detail |

The only success order is `start, empty(table=0), empty(table=1), done`.
Missing/extra/duplicate/out-of-order records, a record after DONE, table substitution,
false emptiness, malformed/truncated/unterminated JSON and any unknown field/kind
refuse. A source preflight failure can emit an unmatched empty nonce/binding;
that is diagnostic failure, never an acceptable receipt.

## Bounded PTY collection and separate exit proof

The parent invokes `observe_empty_tables(azure, packet, path)` explicitly once for
the reviewed scan invocation. The function creates a create-only invocation
artifact containing packet/run/source/argv/command/instance binding and a fresh
nonce before exec. Existing artifacts refuse reuse. This is read-only observation
bookkeeping, not a provider slot or a new financial allocation.

Use `f.paced_exec(...)` for the scan with the unchanged G1 source-bound packet,
and use its same shared pacing state for the subsequent `f.remote` probe: at least
30 seconds before the first invocation and after the previous invocation finishes,
including failure. Validate the additional scan-source binding and fresh target
inside the paced callback before launching. Do not create a second pacing state or
bypass `f.effect_current`. The 60-second collector deadline begins at launch and
includes full output drain and natural CLI wait.

The new collector has no stdin loader or transfer handshake. It follows the existing
native-tested PTY lifecycle: open master/slave; launch the exact argv with a new local
process session; close the slave on every path; bounded nonblocking reads/select;
drain through EOF/EIO; wait for natural exit zero strictly inside the deadline.
Keep total console bytes at most 64 KiB and structured record bytes at most 1 KiB.
Buffer unstructured console only in bounded memory; never print or save it.

Incrementally process only CR/LF-terminated lines. Treat repeated CR/LF as blank
framing so CRCRLF split across chunks works. A partial final structured line is
uncertain. Strictly validate each complete record and persist only its redacted
canonical object through the existing owner-only/create-only helper. Persist
START as soon as validated so a failed collection can later be reconciled against
the exact child; no error path creates success. Natural zero closure plus all four
success records is required for `scan-cli-closed.json`, which binds nonce, packet/run,
command/source/argv hashes, actual DONE file hash and trusted local clock bracket.

On collector failure, stop; preserve all observed bounded records and invocation
identity. Terminate/kill only the owned local process group if still running, with
3-second TERM wait and 3-second KILL wait. Forced cleanup is a failure and never
substitutes for natural CLI closure or remote disappearance. There is no automatic
retry, restart, grant adjustment or new scan. A process without START remains
uncertain. The parent may perform a separately reviewed read-only reconciliation.

After successful collection, invoke the unchanged probe exactly as follows:

```python
records = f.remote(
    azure,
    packet,
    path,
    "scan-exit",
    "probe",
    **{
        "target-pid": start["pid"],
        "target-start": start["start"],
        "target-boot": start["boot"],
        "target-nonce": start["nonce"],
    },
)
```

This mode does not invoke the G1 two-model predicate. It receives the unchanged
packet fields required by `f.remote`, including the exact current instance,
expiry and original G1 source binding. The frozen probe verifies original
PID/start identity and scans the same instance's process command lines for
`--nonce NONCE` survivors. Require its separate nonce, unchanged boot/PID1 ticks,
trusted time bracket, `exited=True`, `survivors=[]`, loader/transfer bindings and
natural CLI exit zero. Reconstruct options through `f.remote_options` and validate
existing probe transport receipts through `f.transport_receipt`; never create
synthetic probe records or alter the frozen program.

Create `scan-exit-verified.json` only after checking the exact original START
file hash, target PID/start/boot/nonce, all probe record/transport/closure hashes
and packet/run/instance linkage. `validate_scan_receipt` rereads those artifacts
before returning a proof that both iterators exhausted without a row.

Artifacts remain in the fresh reviewed G2 persistent run directory:

```text
scan-invocation.json
scan-start.json
scan-credit-empty.json
scan-health-empty.json
scan-done.json
scan-cli-closed.json
scan-exit-{loader,transfer,start,probe,done,cli-closed}.json
scan-exit-verified.json
```

Failure may additionally retain a bounded `scan-error.json` or
`scan-nonempty.json`; no entity keys/content, tokens, credential headers, full
environment, SDK/CLI output or exceptions are persisted. Only table indexes,
page/count flags, fixed hashes and minimal process/time identity appear.

## Tests, verification and review

Add focused tests for the pure builder and validators, the exact embedded source
with mocked credential/Table SDK/proc identity, and the local collector/probe linkage.
No live Azure, managed-identity, operator-credential or provider request runs in tests.

- Argv and command binding: exact flags/order/source, endpoint/table/client/app/
  boot/ticks/expiry/nonce drift, duplicate/injected options, ASCII/length limits,
  actual named nonce token and both complete raw/URL-encoded 2 KiB bounds. Keep
  full production pools/aliases in packet fixtures and prove no two-model filtering.
- Remote scan: unfiltered `list_entities`/selected keys/page size1; empty first page
  followed by a nonempty page fails; multiple empty continuation pages succeed only
  after exhaustion; nonempty first/second table; 64-page boundary and page65 refusal;
  missing table/auth/SDK/close failure; timeouts; exact ACA/client/boot/PID1 binding;
  zero retries and disabled logging; early alarm; all context managers close.
  Spy on SDK construction and disallow every initialization/write method.
- Record grammar: exact keys/types/order, duplicate JSON keys, nonfinite values,
  Boolean integer substitutions, bad nonce/hash, malformed/truncated/no terminator,
  duplicate prefixes, duplicate table result and post-DONE record; never retain
  entity keys or raw errors in persisted/output artifacts.
- Collector: CR, LF, CRLF, CRCRLF across chunks; EOF/EIO; late output after DONE;
  missing START/DONE; bounded output/record overflow/deadline; natural nonzero/hanging
  CLI; owned TERM/KILL cleanup; launch failure closes descriptors; create failure
  preserves uncertainty; failed invocations update shared pacing with no replay.
- Probe/receipt chain: use frozen `f.remote` probe with exact target argv; boot/PID1
  replacement, original child/survivor presence, wrong probe nonce, missing/changed
  loader/transfer/closure/DONE/hash/file/packet/run/command/source bindings and
  stale target all refuse. Prove missing START or uncertain closure never yields
  an empty-table proof.
- A native local POSIX PTY subprocess emits fixed synthetic records with natural
  zero exit; exercise terminal CRCRLF and failure closure. Remote Linux `/proc`
  behavior is covered with controlled fixtures unless a separate approved native
  runtime check is available; do not label fixture success as Azure proof.

Run focused tests, dependent capsule/helper/cutover tests, coverage at least80%
for the new implemented module, Ruff/format/Mypy, documentation links and final
diff/secret/claim checks. The coordinator runs full applicable verification,
Sonar and any applicable Docker build. Freeze source/test/program/helper hashes
and obtain independent contextual code review before exact-packet execution review.
Then prepare a fresh source-bound invocation; no failed/historical packet replay.

## Reviewer questions and remaining gates

Review whether exact UAMI/instance/table binding and scoped parent observations
actually establish the no-writer premise; whether unfiltered exhaustion and
timeouts/page caps fail closed; whether fixed command bytes and token validation
exclude code/target substitution; whether natural CLI closure and the unchanged
same-instance probe are both necessary and adequately linked; and whether tests
preserve source pins, budget, whole-roster preservation and parent one-use gates.

This plan closes no live gate. The current aggregate testing ceiling remains the
remaining portion of the newly authorized USD0.10 across phases, with the historical
unknown USD1 retained separately. The read-only scan creates no provider debit and
does not release liabilities. G2 mutation/case/restart/restoration and subsequent
payload/autoscaling gates remain the parent's separate approved work.
