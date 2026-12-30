"""Fixed read-only G2 scan. The parent owns the no-writer premise and mutations."""

# ruff: noqa: E501 -- Reviewed embedded source bytes must remain unchanged.

from __future__ import annotations

import base64
import contextlib
import errno
import hashlib
import json
import math
import os
import pty
import re
import select
import signal
import subprocess
import time
import uuid
import zlib
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import table_fenced_acceptance as f
import table_production_acceptance as h
import table_production_acceptance_recovery as r

Json = dict[str, Any]
PREFIX = b"FR_TABLE_SCAN:"
MAX_CONSOLE_BYTES = 65536
MAX_RECORD_BYTES = 1024
MAX_ARTIFACT_BYTES = 4096
UUID_LENGTH = 36
NUMERIC_BOUND = 1e12
GENERATION_ITEMS = 3
MAX_ENDPOINT_BYTES = 300
MAX_PAGES = 64
SUCCESS_RECORDS = 4
SCAN_PROGRAM_SHA256 = "aafdd2d5a3ee5ac09f20a57cc1b326f3f73e5a1ff536632fd228b4de0a60df2f"
SCAN_PROGRAM = r"""import os,signal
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
"""


def _hex(value: Any, length: int) -> bool:
    return (
        isinstance(value, str) and re.fullmatch("[0-9a-f]{" + str(length) + "}", value) is not None
    )


def _uuid(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != UUID_LENGTH:
        return False
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _ticks(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch("[1-9][0-9]{0,19}", value) is not None


def _finite(value: Any) -> bool:
    return type(value) in (int, float) and abs(value) < NUMERIC_BOUND and math.isfinite(value)


def _atom(value: Any, pattern: str, limit: int = 128) -> bool:
    return (
        isinstance(value, str) and len(value) <= limit and re.fullmatch(pattern, value) is not None
    )


def _packet(packet: Json) -> None:
    h.require(
        _hex(packet.get("run_id"), 32) and _hex(packet.get("packet_sha256"), 64),
        "Scan packet/run binding required",
    )
    h.require(
        _finite(packet.get("created"))
        and _finite(packet.get("expires"))
        and 0 < packet["expires"] - packet["created"] <= f.PACKET_SECONDS,
        "Bounded scan packet lifetime required",
    )
    h.require(_uuid(packet.get("subscription")), "Exact subscription UUID required")
    h.require(
        _atom(packet.get("resource_group"), "[A-Za-z0-9._()-]+"), "Exact resource group required"
    )
    h.require(_atom(packet.get("app"), "[a-z][a-z0-9-]*", 63), "Exact app required")
    expected_id = (
        "/subscriptions/"
        + packet["subscription"]
        + "/resourceGroups/"
        + packet["resource_group"]
        + "/providers/Microsoft.App/containerApps/"
        + packet["app"]
    )
    h.require(
        isinstance(packet.get("app_id"), str)
        and packet["app_id"].casefold() == expected_id.casefold(),
        "Exact app resource identity required",
    )
    target: Any = packet.get("instance")
    h.require(isinstance(target, dict), "Exact instance required")
    h.require(
        all(
            _atom(target.get(k), "[A-Za-z0-9._-]+", 128)
            for k in ("revision", "replica", "container")
        )
        and _uuid(target.get("boot_id"))
        and _ticks(target.get("process_start_ticks")),
        "Exact instance/process identity required",
    )
    generation = target.get("generation")
    h.require(
        isinstance(generation, list)
        and len(generation) == GENERATION_ITEMS
        and generation[0] == target["replica"]
        and _atom(generation[1], "[A-Za-z0-9:._/-]+", 256)
        and type(generation[2]) is int
        and generation[2] >= 0,
        "Exact container generation required",
    )
    spec: Any = packet.get("table_scan")
    keys = {
        "endpoint",
        "credit_table",
        "health_table",
        "client_id",
        "uami_resource_id",
        "uami_principal_id",
    }
    h.require(isinstance(spec, dict) and set(spec) == keys, "Exact scan table/UAMI fields required")
    h.require(
        _uuid(spec["client_id"])
        and _uuid(spec["uami_principal_id"])
        and _atom(spec["uami_resource_id"], "/[A-Za-z0-9._()/=-]+", 512)
        and "/providers/microsoft.managedidentity/userassignedidentities/"
        in spec["uami_resource_id"].casefold(),
        "Exact production UAMI required",
    )
    endpoint = spec["endpoint"]
    h.require(
        isinstance(endpoint, str) and len(endpoint) <= MAX_ENDPOINT_BYTES,
        "Bounded Table endpoint required",
    )
    parsed = urlsplit(endpoint)
    h.require(
        parsed.scheme == "https"
        and parsed.hostname is not None
        and parsed.netloc == parsed.hostname
        and _atom(parsed.hostname, "[a-z0-9.-]+", 253)
        and parsed.path in ("", "/")
        and not parsed.query
        and not parsed.fragment
        and endpoint == "https://" + parsed.hostname + parsed.path,
        "Exact HTTPS Table origin required",
    )
    h.require(
        all(
            _atom(spec[k], "[A-Za-z][A-Za-z0-9]{2,62}", 63)
            for k in ("credit_table", "health_table")
        )
        and spec["credit_table"].casefold() != spec["health_table"].casefold(),
        "Two distinct valid table names required",
    )
    h.require(
        isinstance(packet.get("immutable"), dict), "Parent template/configuration binding required"
    )


def scan_source_binding() -> Json:
    """Separate binding; never mutate the frozen G1 binding."""
    h.require(
        hashlib.sha256(SCAN_PROGRAM.encode()).hexdigest() == SCAN_PROGRAM_SHA256,
        "Fixed scan source drift",
    )
    paths = [Path(__file__), h.ROOT / "tests/unit/test_production_table_scan.py"]
    return {
        "program_sha256": SCAN_PROGRAM_SHA256,
        "files": {str(p.relative_to(h.ROOT)): h.file_hash(p) for p in paths},
    }


def _current(packet: Json) -> None:
    _packet(packet)
    h.require(
        isinstance(packet.get("source_binding"), dict)
        and isinstance(packet.get("scan_source_binding"), dict),
        "Both independent source bindings required",
    )
    h.require(packet["created"] <= time.time() < packet["expires"], "Scan packet expired or future")
    f.effect_current(packet)
    h.require(
        packet.get("scan_source_binding") == scan_source_binding(), "Scan source/test binding drift"
    )


def scan_argv(packet: Json, nonce: str) -> list[str]:
    """Pure public argv; operational boundaries separately enforce freshness."""
    _packet(packet)
    h.require(_hex(nonce, 32), "Scan nonce required")
    spec, target = packet["table_scan"], packet["instance"]
    expires = str(packet["expires"])
    h.require(
        re.fullmatch("[0-9]+(?:\\.[0-9]+)?", expires) is not None, "Canonical expiry required"
    )
    return [
        spec["endpoint"],
        spec["credit_table"],
        spec["health_table"],
        packet["app"],
        spec["client_id"],
        target["boot_id"],
        target["process_start_ticks"],
        expires,
        "--nonce",
        nonce,
    ]


def scan_binding(argv: list[str]) -> str:
    return hashlib.sha256(json.dumps(argv, separators=(",", ":")).encode()).hexdigest()


def scan_command(packet: Json, nonce: str) -> str:
    argv = scan_argv(packet, nonce)
    h.require(
        hashlib.sha256(SCAN_PROGRAM.encode()).hexdigest() == SCAN_PROGRAM_SHA256,
        "Fixed scan source drift",
    )
    encoded = base64.b64encode(zlib.compress(SCAN_PROGRAM.encode(), 9)).decode()
    command = (
        "python -c \"import base64,zlib;exec(zlib.decompress(base64.b64decode('"
        + encoded
        + "')))\" "
        + " ".join(argv)
    )
    h.require(
        len(command.encode()) < f.MAX_COMMAND_BYTES
        and len(quote(command, safe="").encode()) < f.MAX_COMMAND_BYTES,
        "Complete scan command exceeds bound",
    )
    return command


def exec_argv(packet: Json, command: str) -> list[str]:
    """Fixed executable and exact target; no arbitrary command support."""
    _packet(packet)
    marker = command.rsplit(" ", 1)[-1]
    h.require(command == scan_command(packet, marker), "Fixed scan command substitution")
    target = packet["instance"]
    return [
        "az",
        "containerapp",
        "exec",
        "--subscription",
        packet["subscription"],
        "-g",
        packet["resource_group"],
        "-n",
        packet["app"],
        "--revision",
        target["revision"],
        "--replica",
        target["replica"],
        "--container",
        target["container"],
        "--command",
        command,
    ]


def _pairs(pairs: list[tuple[str, Any]]) -> Json:
    result: Json = {}
    for key, value in pairs:
        h.require(key not in result, "Duplicate JSON field")
        result[key] = value
    return result


def _constant(_value: str) -> Any:
    raise h.RefusalError("Nonfinite JSON constant")


def _json(raw: bytes, limit: int) -> Json:
    h.require(len(raw) <= limit, "Structured scan capacity exceeded")
    try:
        record = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_constant)
    except (ValueError, UnicodeError):
        raise h.RefusalError("Invalid structured scan JSON") from None
    h.require(isinstance(record, dict), "Structured scan object required")
    return dict(record)


def scan_record(line: bytes, nonce: str, binding: str) -> Json:
    record = _json(line, MAX_RECORD_BYTES)
    keys = {
        "start": {"pid", "start", "boot", "app_start", "utc"},
        "empty": {"table", "pages", "rows_observed", "empty", "exhausted"},
        "nonempty": {"table", "rows_observed"},
        "done": {"ok"},
        "error": {"code"},
    }
    kind = record.get("kind")
    h.require(
        isinstance(kind, str)
        and kind in keys
        and set(record) == keys[kind] | {"kind", "nonce", "binding"}
        and record["nonce"] == nonce
        and record["binding"] == binding,
        "Scan record schema/nonce/argv binding mismatch",
    )
    if kind == "start":
        h.require(
            type(record["pid"]) is int
            and 1 < record["pid"] < 2**31
            and _ticks(record["start"])
            and _ticks(record["app_start"])
            and _uuid(record["boot"])
            and _finite(record["utc"]),
            "Invalid scan process identity",
        )
    elif kind in ("empty", "nonempty"):
        h.require(
            type(record["table"]) is int and record["table"] in (0, 1), "Invalid scan table index"
        )
        h.require(
            type(record["rows_observed"]) is int
            and record["rows_observed"] == (0 if kind == "empty" else 1),
            "Invalid scan row observation",
        )
        if kind == "empty":
            h.require(
                type(record["pages"]) is int
                and 0 <= record["pages"] <= MAX_PAGES
                and record["empty"] is True
                and record["exhausted"] is True,
                "Scan did not exhaust empty table",
            )
    elif kind == "done":
        h.require(record["ok"] is True, "Scan completion unsuccessful")
    else:
        h.require(record["code"] == "scan_failed", "Unredacted scan error")
    return record


def _read(path: Path) -> Json:
    r.private_file(path)
    return _json(path.read_bytes(), MAX_ARTIFACT_BYTES)


def _hash(path: Path) -> str:
    _read(path)
    return str(h.file_hash(path))


def _binding(packet: Json, nonce: str) -> Json:
    command = scan_command(packet, nonce)
    return {
        **f.run_binding(packet),
        "nonce": nonce,
        "argv_sha256": scan_binding(scan_argv(packet, nonce)),
        "command_sha256": hashlib.sha256(command.encode()).hexdigest(),
        "source_sha256": SCAN_PROGRAM_SHA256,
        "instance": f.instance_binding(packet["instance"]),
    }


def _start(record: Json, packet: Json, sent: float, received: float) -> None:
    h.require(
        record["boot"] == packet["instance"]["boot_id"]
        and record["app_start"] == packet["instance"]["process_start_ticks"]
        and sent - f.CLOCK_SKEW_SECONDS <= record["utc"] <= received + f.CLOCK_SKEW_SECONDS,
        "Scan instance/trusted-clock mismatch",
    )


def _chain(records: list[Json], packet: Json, sent: float, received: float) -> None:
    h.require(
        [x["kind"] for x in records] == ["start", "empty", "empty", "done"]
        and [records[1]["table"], records[2]["table"]] == [0, 1],
        "Scan success order incomplete",
    )
    _start(records[0], packet, sent, received)


def _name(record: Json) -> str:
    return (
        "scan-" + ("credit-empty" if record["table"] == 0 else "health-empty")
        if record["kind"] == "empty"
        else "scan-" + record["kind"]
    )


def collect_scan(arguments: list[str], packet: Json, path: Path, nonce: str) -> list[Json]:  # noqa: PLR0912, PLR0915
    """One fixed command; failures preserve only bounded validated records."""
    f.directory(path)
    _current(packet)
    h.require(
        arguments == exec_argv(packet, scan_command(packet, nonce)), "Scan exec target substitution"
    )
    bound = _binding(packet, nonce)
    h.require(_read(path / "scan-invocation.json") == bound, "Scan invocation binding mismatch")
    master, slave = pty.openpty()
    sent, deadline = time.time(), time.monotonic() + f.EXEC_SECONDS
    try:
        process = subprocess.Popen(
            arguments, stdin=slave, stdout=slave, stderr=slave, start_new_session=True
        )
    except OSError:
        os.close(master)
        raise h.RefusalError("Scan CLI launch failed") from None
    finally:
        os.close(slave)
    pending, total = bytearray(), 0
    records: list[Json] = []
    try:
        os.set_blocking(master, False)
        while time.monotonic() < deadline:
            if not select.select([master], [], [], 0.2)[0]:
                continue
            try:
                chunk = os.read(master, 4096)
            except BlockingIOError:
                continue
            except OSError as error:
                h.require(error.errno == errno.EIO, "Scan PTY read failed")
                break
            if not chunk:
                break
            total += len(chunk)
            h.require(total <= MAX_CONSOLE_BYTES, "Scan console capacity exceeded")
            pending.extend(chunk)
            while b"\r" in pending or b"\n" in pending:
                indexes = [i for i in (pending.find(b"\r"), pending.find(b"\n")) if i >= 0]
                index = min(indexes)
                line, rest = bytes(pending[:index]), pending[index + 1 :]
                pending[:] = rest
                if PREFIX not in line:
                    continue
                h.require(line.count(PREFIX) == 1, "Duplicate scan prefix")
                h.require(
                    len(records) < SUCCESS_RECORDS
                    and (not records or records[-1]["kind"] != "done"),
                    "Scan record after completion",
                )
                record = scan_record(line.split(PREFIX, 1)[1], nonce, bound["argv_sha256"])
                if record["kind"] in ("error", "nonempty"):
                    h.create(path / (_name(record) + ".json"), record)
                    raise h.RefusalError("Remote scan unsuccessful; details withheld")
                expected = ["start", "empty", "empty", "done"][len(records)]
                h.require(record["kind"] == expected, "Scan record order mismatch")
                if record["kind"] == "empty":
                    h.require(
                        record["table"] == len(records) - 1, "Duplicate or reordered table scan"
                    )
                if record["kind"] == "start":
                    _start(record, packet, sent, time.time())
                h.create(path / (_name(record) + ".json"), record)
                records.append(record)
            h.require(len(pending) <= MAX_CONSOLE_BYTES, "Scan partial console capacity exceeded")
        else:
            raise h.RefusalError("Scan collector deadline")
        h.require(PREFIX not in pending, "Incomplete trailing scan record")
        remaining = deadline - time.monotonic()
        h.require(remaining > 0, "Scan natural closure deadline")
        try:
            code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise h.RefusalError("Scan natural CLI closure uncertain") from None
        received = time.time()
        h.require(code == 0 and time.monotonic() < deadline, "Scan natural CLI exit zero required")
        _chain(records, packet, sent, received)
        h.create(
            path / "scan-cli-closed.json",
            {
                **bound,
                "exit_code": 0,
                "natural": True,
                "done_sha256": _hash(path / "scan-done.json"),
                "started": sent,
                "completed": received,
            },
        )
        return records
    finally:
        try:
            if process.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=3)
        finally:
            os.close(master)


def _fresh_target(azure: Any, packet: Json) -> None:
    """Bounded parent client's read-only ARM/all-revision discovery."""
    _current(packet)
    app = f.raw(azure, packet["app_id"])
    h.require(
        app.get("id", "").casefold() == packet["app_id"].casefold()
        and f.immutable(app) == packet["immutable"],
        "Scan parent configuration/identity drift",
    )
    spec = packet["table_scan"]
    identities = app.get("identity", {}).get("userAssignedIdentities", {})
    matching = [
        v for k, v in identities.items() if k.casefold() == spec["uami_resource_id"].casefold()
    ]
    h.require(
        len(matching) == 1
        and matching[0].get("clientId") == spec["client_id"]
        and matching[0].get("principalId") == spec["uami_principal_id"],
        "Scan runtime UAMI mismatch",
    )
    writers = azure.writers()
    target = packet["instance"]
    h.require(
        len(writers) == 1
        and writers[0]["revision"] == target["revision"]
        and writers[0]["name"] == target["replica"]
        and h.generation(writers[0]) == target["generation"],
        "Scan current replica/generation mismatch",
    )


def _probe_options(start: Json) -> Json:
    return {
        "target-pid": start["pid"],
        "target-start": start["start"],
        "target-boot": start["boot"],
        "target-nonce": start["nonce"],
    }


def _exit_binding(packet: Json, path: Path, start: Json) -> Json:
    return {
        **f.run_binding(packet),
        "instance": f.instance_binding(packet["instance"]),
        "child_sha256": _hash(path / "scan-start.json"),
        "scan_cli_closed_sha256": _hash(path / "scan-cli-closed.json"),
        "target": {key: start[key] for key in ("pid", "start", "boot", "nonce")},
        "probe_sha256": {
            kind: _hash(path / ("scan-exit-" + kind + ".json"))
            for kind in ("loader", "transfer", "start", "probe", "done", "cli-closed")
        },
    }


def validate_scan_receipt(packet: Json, path: Path) -> Json:
    """Reread source/command/instance/closure and independent-exit linkage."""
    f.directory(path)
    _current(packet)
    h.require(
        not any((path / name).exists() for name in ("scan-error.json", "scan-nonempty.json")),
        "Failed scan evidence blocks emptiness proof",
    )
    invocation = _read(path / "scan-invocation.json")
    nonce = invocation["nonce"]
    h.require(_hex(nonce, 32), "Scan invocation nonce missing")
    h.require(invocation == _binding(packet, nonce), "Scan invocation/source binding drift")
    records = [
        scan_record(json.dumps(_read(path / name)).encode(), nonce, invocation["argv_sha256"])
        for name in (
            "scan-start.json",
            "scan-credit-empty.json",
            "scan-health-empty.json",
            "scan-done.json",
        )
    ]
    closed = _read(path / "scan-cli-closed.json")
    expected_keys = set(invocation) | {
        "exit_code",
        "natural",
        "done_sha256",
        "started",
        "completed",
    }
    h.require(
        set(closed) == expected_keys and all(closed[k] == v for k, v in invocation.items()),
        "Scan closure binding drift",
    )
    h.require(
        type(closed["exit_code"]) is int
        and closed["exit_code"] == 0
        and closed["natural"] is True
        and closed["done_sha256"] == _hash(path / "scan-done.json")
        and _finite(closed["started"])
        and _finite(closed["completed"])
        and packet["created"] <= closed["started"] <= closed["completed"] < packet["expires"]
        and closed["completed"] - closed["started"] <= f.EXEC_SECONDS,
        "Scan natural closure/clock proof missing",
    )
    _chain(records, packet, closed["started"], closed["completed"])
    exited = _read(path / "scan-exit-verified.json")
    expected_exit = _exit_binding(packet, path, records[0])
    h.require(
        set(exited) == set(expected_exit) | {"sent", "received"}
        and all(exited[k] == v for k, v in expected_exit.items()),
        "Scan independent exit hash linkage drift",
    )
    probe = f.observed_records(path, "scan-exit", ("start", "probe", "done"))
    h.require(
        probe[0]["nonce"] != nonce
        and probe[0]["boot"] == records[0]["boot"]
        and probe[0]["app_start"] == records[0]["app_start"]
        and _finite(exited["sent"])
        and _finite(exited["received"])
        and closed["completed"] <= exited["sent"] <= exited["received"] < packet["expires"]
        and exited["sent"] - f.CLOCK_SKEW_SECONDS
        <= probe[0]["utc"]
        <= exited["received"] + f.CLOCK_SKEW_SECONDS,
        "Scan independent probe instance/clock drift",
    )
    f.transport_receipt(
        path,
        packet,
        "scan-exit",
        f.remote_options(packet, probe[0]["nonce"], "probe", _probe_options(records[0])),
    )
    return {"empty": True, "exhausted": True, "rows_observed": 0, **expected_exit}


def observe_empty_tables(azure: Any, packet: Json, path: Path) -> Json:
    """Explicit read-only observation, with no retry or mutation."""
    f.directory(path)
    _current(packet)
    nonce = uuid.uuid4().hex
    h.create(path / "scan-invocation.json", _binding(packet, nonce))

    def observe() -> list[Json]:
        _fresh_target(azure, packet)
        return collect_scan(exec_argv(packet, scan_command(packet, nonce)), packet, path, nonce)

    records = f.paced_exec(observe, packet=packet)
    sent = time.time()
    f.remote(azure, packet, path, "scan-exit", "probe", **_probe_options(records[0]))
    received = time.time()
    _fresh_target(azure, packet)
    h.create(
        path / "scan-exit-verified.json",
        {
            **_exit_binding(packet, path, records[0]),
            "sent": sent,
            "received": received,
        },
    )
    return validate_scan_receipt(packet, path)
