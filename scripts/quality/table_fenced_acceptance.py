"""Trusted, permanently fenced Table maintenance; every effect is one-use/reviewed.

Run stages separately through the repository virtualenv. No historical runner entrypoint
or ledger is used. The operator is trusted; public-path/hostile-runner guarantees are not
claimed. Raw exec output and credentials are never persisted or printed.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import copy
import errno
import hashlib
import json
import math
import os
import pty
import select
import signal
import subprocess
import termios
import time
import tomllib
import uuid
import zlib
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote_plus

import httpx
import table_production_acceptance as h
import table_production_acceptance_continue as continuation
import table_production_acceptance_recovery as r
from packaging.requirements import Requirement
from table_production_acceptance_continue import AllRevisionsAzure

from foundry_router.credit import estimate_response_usage_cost

Json = dict[str, Any]
API_VERSION = "2025-01-01"
STATE_ROOT = Path.home() / ".local/state/foundry-router/acceptance"
OPERATOR_POLICY_FIELDS = {
    "schema",
    "currency",
    "limit_usd",
    "retained_prior_usd",
    "historical_unknown_usd",
    "predecessor",
}
PREDECESSOR_FIELDS = {
    "directory",
    "packet_sha256",
    "run_id",
    "expires",
    "remote_sha256",
    "loader_sha256",
    "plan_path",
    "plan_sha256",
    "case0_receipt_sha256",
}
PACKET_SECONDS = 3600
EXEC_SPACING_SECONDS = 30
RESET_MARGIN_SECONDS = 600
EXEC_SECONDS = 60
POLL_SECONDS = 180
DRAIN_SECONDS = 100
MAX_COMMAND_BYTES = 2048
LOADER_SECONDS = 10
TRANSFER_SECONDS = 8
FRAME_BYTES = 768
MAX_PAYLOAD_BYTES = 16384
MAX_ENVELOPE_BYTES = 65536
MAX_ARG_BYTES = 2048
MAX_ARGV_ITEMS = 33
NONCE_HEX_LENGTH = 32
MAX_RECORD_BYTES = 65536
INFLIGHT_EPSILON = 1e-12
REMOTE_MAX_INPUT = 64
REMOTE_MAX_OUTPUT = 128
CASE_COUNT = 4
PUBLIC_BODY_BYTES = 4096
IMAGE_PARTS = 2
SHA256_HEX_LENGTH = 64
CLOCK_SKEW_SECONDS = 2
PREFIX = b"FR_TABLE_MAINT:"
DENY = [{"name": "maintenance-deny", "ipAddressRange": "0.0.0.0/0", "action": "Deny"}]
LAST_EXEC_FINISHED: float | None = None

# This fixed program is sent as compressed code, never credentials or arbitrary shell.
# Its imports occur before START; a missing START is uncertainty, not proof no dispatch.
REMOTE_PROGRAM = r"""
import asyncio, hashlib, json, os, signal, sys, time
from pathlib import Path
from importlib.metadata import version
import httpx

opts = dict(zip(sys.argv[1::2], sys.argv[2::2]))
nonce = opts["--nonce"]


def require(ok):
    if not ok:
        raise ValueError("invalid maintenance observation")


def emit(kind, **fields):
    print(
        "FR_TABLE_MAINT:"
        + json.dumps(dict(kind=kind, nonce=nonce, **fields), separators=(",", ":")),
        flush=True,
    )


def ticks(pid):
    return Path("/proc/" + str(pid) + "/stat").read_text().rsplit(")", 1)[1].split()[19]


def ident():
    return dict(
        pid=os.getpid(),
        start=ticks(os.getpid()),
        boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        app_start=ticks(1),
    )


def usage(response):
    require(response.get("status") == "completed")
    u = response.get("usage")
    require(isinstance(u, dict))
    require(
        all(
            type(u.get(k)) is int and u[k] >= 0
            for k in ("input_tokens", "output_tokens", "total_tokens")
        )
    )
    require(
        u["total_tokens"] == u["input_tokens"] + u["output_tokens"]
        and u["input_tokens"] <= 64
        and u["output_tokens"] <= 128
    )
    out = {k: u[k] for k in ("input_tokens", "output_tokens", "total_tokens")}
    if "input_tokens_details" in u:
        cached = (
            u["input_tokens_details"].get("cached_tokens")
            if isinstance(u["input_tokens_details"], dict)
            else None
        )
        require(type(cached) is int and 0 <= cached <= u["input_tokens"])
        out["input_tokens_details"] = {"cached_tokens": cached}
    return out


def probe():
    require(ident()["boot"] == opts["--target-boot"])
    try:
        alive = ticks(int(opts["--target-pid"])) == opts["--target-start"]
    except FileNotFoundError:
        alive = False
    survivors = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit() and int(entry.name) != os.getpid():
            try:
                args = (entry / "cmdline").read_bytes().split(b"\0")
            except (FileNotFoundError, ProcessLookupError):
                continue
            if any(
                a == b"--nonce"
                and i + 1 < len(args)
                and args[i + 1] == opts["--target-nonce"].encode()
                for i, a in enumerate(args)
            ):
                survivors.append(int(entry.name))
    emit("probe", exited=not alive, survivors=survivors)


async def run():
    signal.signal(signal.SIGALRM, lambda *_: os._exit(124))
    signal.alarm(45)
    require(time.time() < float(opts["--expires"]))
    identity = ident()
    emit("start", **identity, utc=time.time())
    mode = opts["--mode"]
    if mode == "manifest":
        import foundry_router

        package = Path(foundry_router.__file__).resolve().parent
        emit(
            "manifest",
            files={
                str(p.relative_to(package)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(package.rglob("*.py"))
            },
            versions={n: version(n) for n in json.loads(opts["--packages"])},
        )
    elif mode == "probe":
        probe()
    else:
        require(identity["boot"] == opts["--boot"] and identity["app_start"] == opts["--app-start"])
        async with (
            asyncio.timeout(40),
            httpx.AsyncClient(
                timeout=httpx.Timeout(10, connect=2),
                trust_env=False,
                follow_redirects=False,
                transport=httpx.AsyncHTTPTransport(retries=0),
            ) as client,
        ):
            if mode == "calibrate":
                response = await client.get("http://127.0.0.1:8000/health/ready")
                require(response.status_code == 200 and response.json().get("ready") is True)
                emit("ready", status=200, ready=True)
            else:
                require(mode == "case" and time.time() < float(opts["--expires"]))
                keys = json.loads(os.environ["FOUNDRY_CLIENT_API_KEYS_JSON"])
                key = next(iter(keys.values())) if isinstance(keys, dict) else keys[0]
                body = dict(
                    model=opts["--model"],
                    input="Reply with one short word.",
                    max_output_tokens=128,
                    stream=opts["--stream"] == "true",
                )
                async with client.stream(
                    "POST",
                    "http://127.0.0.1:8000/openai/v1/responses",
                    headers={"Authorization": "Bearer " + key},
                    json=body,
                ) as response:
                    emit("http", status=response.status_code)
                    require(response.status_code == 200)
                    total = 0
                    buffer = bytearray()
                    terminal = None
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        require(total <= 4194304)
                        buffer.extend(chunk)
                        if body["stream"]:
                            buffer[:] = buffer.replace(b"\r\n", b"\n")
                            while b"\n\n" in buffer:
                                frame, rest = buffer.split(b"\n\n", 1)
                                buffer[:] = rest
                                require(len(frame) <= 65536)
                                data = b"\n".join(
                                    line[5:].lstrip()
                                    for line in frame.splitlines()
                                    if line.startswith(b"data:")
                                )
                                if data and data != b"[DONE]":
                                    event = json.loads(data)
                                    require(
                                        isinstance(event, dict)
                                        and event.get("type")
                                        not in ("error", "response.failed", "response.incomplete")
                                    )
                                    if event.get("type") == "response.completed":
                                        require(terminal is None)
                                        terminal = usage(event["response"])
                                        emit("terminal", usage=terminal)
                                    elif terminal is not None:
                                        require(False)
                            require(len(buffer) <= 65536)
                    if body["stream"]:
                        require(not buffer.strip() and terminal is not None)
                    else:
                        terminal = usage(json.loads(buffer))
                        emit("terminal", usage=terminal)
    emit("done", ok=True, clean_eof=True)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except (ValueError, KeyError, TypeError, OSError, TimeoutError, httpx.HTTPError):
        emit("error", code="remote_failed")
        sys.exit(1)
"""


# The small URL launcher installs its alarm before READY or waiting for stdin.
# The unchanged program resets its 45s alarm: at most 10s loading + 45s execution.
LOADER_PROGRAM = r"""
import os, signal, sys
signal.signal(signal.SIGALRM, lambda *_: os._exit(124))
signal.alarm(10)
import base64, hashlib, json, zlib
nonce, expected = sys.argv[2], sys.argv[4]
print('FR_TABLE_MAINT:' + json.dumps(dict(kind='loader', nonce=nonce,
    source_sha256=expected, ready=True)), flush=True)
def require(ok):
    if not ok: raise ValueError('invalid loader payload')
parts = []
total = 0
while True:
    line = sys.stdin.buffer.readline(771)
    require(line.endswith(b'\n'))
    part = line.rstrip(b'\r\n')
    require(line in (part + b'\n', part + b'\r\n'))
    if part == b'.': break
    require(0 < len(part) <= 768)
    total += len(part)
    require(total <= 16384)
    parts.append(part)
decoder = zlib.decompressobj()
raw = decoder.decompress(base64.b64decode(b''.join(parts), validate=True), 65537)
require(len(raw) <= 65536 and decoder.eof
    and not decoder.unused_data and not decoder.unconsumed_tail)
envelope = json.loads(raw)
require(isinstance(envelope, dict) and set(envelope) == {'program', 'argv'})
program, argv = envelope['program'], envelope['argv']
require(isinstance(program, str) and hashlib.sha256(program.encode()).hexdigest() == expected)
require(isinstance(argv, list) and 3 <= len(argv) <= 33 and len(argv) % 2 == 1
    and all(isinstance(arg, str) and len(arg.encode()) <= 2048 for arg in argv) and argv[0] == '-c')
options = dict(zip(argv[1::2], argv[2::2]))
require(len(options) * 2 == len(argv) - 1 and options.get('--nonce') == nonce)
sys.argv = argv
exec(compile(program, '<fenced-remote>', 'exec'))
"""


def directory(path: Path) -> None:
    h.require(
        path.resolve().is_relative_to(STATE_ROOT.resolve()), "Persistent state directory required"
    )
    r.directory(path)


def operator_amount(number: Any) -> bool:
    if type(number) not in (int, float):
        return False
    try:
        return math.isfinite(number) and number >= 0
    except OverflowError:
        return False


def validate_operator_policy(value: Json) -> Json:
    """Validate private operator inputs without inventing financial defaults."""
    h.require(
        isinstance(value, dict) and set(value) == OPERATOR_POLICY_FIELDS,
        "Exact operator policy fields required",
    )
    h.require(
        value["schema"] == "operator-policy-v1" and value["currency"] == "USD",
        "USD operator policy required",
    )
    for name in ("limit_usd", "retained_prior_usd", "historical_unknown_usd"):
        number = value[name]
        h.require(operator_amount(number), "Invalid operator monetary value")
    h.require(
        value["limit_usd"] > 0 and value["retained_prior_usd"] <= value["limit_usd"],
        "Invalid operator budget",
    )
    predecessor = value["predecessor"]
    h.require(predecessor is None or isinstance(predecessor, dict), "Invalid predecessor policy")
    if predecessor is not None:
        h.require(set(predecessor) == PREDECESSOR_FIELDS, "Exact predecessor fields required")
        for name in (
            "packet_sha256",
            "remote_sha256",
            "loader_sha256",
            "plan_sha256",
            "case0_receipt_sha256",
        ):
            digest = predecessor[name]
            h.require(
                isinstance(digest, str)
                and len(digest) == SHA256_HEX_LENGTH
                and all(c in "0123456789abcdef" for c in digest),
                "Invalid predecessor digest",
            )
        run = predecessor["run_id"]
        h.require(
            isinstance(run, str)
            and len(run) == NONCE_HEX_LENGTH
            and all(c in "0123456789abcdef" for c in run),
            "Invalid predecessor run",
        )
        for name in ("directory", "plan_path"):
            path = predecessor[name]
            h.require(
                isinstance(path, str) and "\x00" not in path and Path(path).is_absolute(),
                "Absolute private predecessor path required",
            )
        expiry = predecessor["expires"]
        h.require(operator_amount(expiry) and expiry > 0, "Invalid predecessor expiry")
    elif value["retained_prior_usd"]:
        raise h.RefusalError("Retained liability requires a bound predecessor")
    return copy.deepcopy(value)


def load_operator_policy(path: Path) -> Json:
    """Read only an owner-private, ignored local input file at preparation."""
    h.require(
        path.is_absolute() and path.name.endswith(".local.json"),
        "Ignored local operator policy required",
    )
    r.private_file(path)
    h.require(path.stat().st_size <= MAX_RECORD_BYTES, "Operator policy capacity exceeded")

    def pairs(items: list[tuple[str, Any]]) -> Json:
        result: Json = {}
        for key, item in items:
            h.require(key not in result, "Duplicate operator policy key")
            result[key] = item
        return result

    def constant(_name: str) -> Any:
        raise h.RefusalError("Nonfinite operator policy constant")

    return validate_operator_policy(
        json.loads(path.read_bytes(), object_pairs_hook=pairs, parse_constant=constant)
    )


def packet_operator_policy(packet: Json) -> Json:
    policy = validate_operator_policy(packet["operator_policy"])
    h.require(packet["operator_policy_sha256"] == h.digest(policy), "Operator policy drift")
    return policy


def policy_predecessor(policy: Json) -> Json:
    """Bind historical liabilities to an exact private predecessor, never discovery."""
    policy = validate_operator_policy(policy)
    expected = policy["predecessor"]
    h.require(isinstance(expected, dict), "Bound predecessor required")
    path = Path(expected["directory"])
    directory(path)
    file = path / "prepared.json"
    old = r.read(file)
    h.require(
        h.file_hash(file) == expected["packet_sha256"]
        and old["run_id"] == expected["run_id"]
        and operator_amount(old["expires"])
        and old["expires"] == expected["expires"],
        "Predecessor identity drift",
    )
    reserve = old["reserved_usd"]
    cases = old["cases"]
    h.require(
        isinstance(cases, list)
        and bool(cases)
        and all(
            isinstance(case, dict) and operator_amount(case.get("reserve_usd")) for case in cases
        ),
        "Invalid predecessor case liabilities",
    )
    h.require(
        operator_amount(reserve)
        and reserve == sum(case["reserve_usd"] for case in cases)
        and reserve == policy["retained_prior_usd"]
        and operator_amount(old["limit_usd"])
        and operator_amount(old["historical_unknown_usd"])
        and old["limit_usd"] == policy["limit_usd"]
        and old["historical_unknown_usd"] == policy["historical_unknown_usd"],
        "Predecessor liabilities drift",
    )
    return old


def paced_exec(function: Any, *args: Any, packet: Json | None = None, **kwargs: Any) -> Any:
    """Space single invocations, including failures; never retry an exec."""
    global LAST_EXEC_FINISHED  # noqa: PLW0603 -- One shared pacing boundary per process.
    due = (
        time.monotonic() if LAST_EXEC_FINISHED is None else LAST_EXEC_FINISHED
    ) + EXEC_SPACING_SECONDS
    while (remaining := due - time.monotonic()) > 0:
        time.sleep(min(remaining, EXEC_SPACING_SECONDS))
    if packet is not None:
        effect_current(packet)
    try:
        return function(*args, **kwargs)
    finally:
        LAST_EXEC_FINISHED = time.monotonic()


def cycle_guard(snapshot: Json, expires: float) -> None:
    groups = snapshot["admin"]["credit_groups"]
    h.require(bool(groups), "Canonical reset boundaries required")
    for group in groups.values():
        reset = group["live"].get("next_reset_utc")
        h.require(isinstance(reset, str), "Canonical reset boundary required")
        assert isinstance(reset, str)
        try:
            boundary = datetime.fromisoformat(reset)
        except ValueError:
            raise h.RefusalError("Malformed canonical reset boundary") from None
        h.require(
            boundary.tzinfo is not None
            and boundary.utcoffset() is not None
            and boundary.timestamp() > expires + RESET_MARGIN_SECONDS,
            "Maintenance packet too close to canonical reset",
        )


def local_snapshot(azure: AllRevisionsAzure, app: Json, packet: Json | None = None) -> Json:
    snapshot = dict(paced_exec(h.local_snapshot, azure, app, packet=packet))
    if packet is not None:
        cycle_guard(snapshot, packet["expires"])
    return snapshot


def source_binding() -> Json:
    files = [Path(__file__), Path(h.__file__), Path(r.__file__)]
    files.append(Path(continuation.__file__))
    files.append(h.ROOT / "pyproject.toml")
    files.extend(sorted((h.ROOT / "src/foundry_router").rglob("*.py")))
    return {str(p.relative_to(h.ROOT)): h.file_hash(p) for p in files}


def runtime_sources() -> Json:
    base = h.ROOT / "src/foundry_router"
    return {str(p.relative_to(base)): h.file_hash(p) for p in sorted(base.rglob("*.py"))}


def requirements() -> list[Requirement]:
    project = tomllib.loads((h.ROOT / "pyproject.toml").read_text())["project"]
    names = project["dependencies"] + [
        name for extra in ("azure", "telemetry") for name in project["optional-dependencies"][extra]
    ]
    return [Requirement(name) for name in names]


def validate_manifest(record: Json) -> None:
    h.require(record["files"] == runtime_sources(), "Deployed runtime/source drift")
    for requirement in requirements():
        name = requirement.name
        h.require(
            name in record["versions"] and record["versions"][name] in requirement.specifier,
            "Deployed dependency does not match requirements",
        )


def observation(line: bytes, nonce: str) -> Json:
    h.require(len(line) <= MAX_RECORD_BYTES, "Remote record capacity exceeded")
    try:
        record = json.loads(line)
    except ValueError:
        raise h.RefusalError("Invalid remote JSON record") from None
    h.require(isinstance(record, dict) and record.get("nonce") == nonce, "Remote nonce mismatch")
    kind = record.get("kind")
    keys = {
        "start": {"pid", "start", "boot", "app_start", "utc"},
        "manifest": {"files", "versions"},
        "ready": {"status", "ready"},
        "probe": {"exited", "survivors"},
        "http": {"status"},
        "terminal": {"usage"},
        "done": {"ok", "clean_eof"},
        "error": {"code"},
        "loader": {"source_sha256", "ready"},
    }
    h.require(
        kind in keys and set(record) == keys[kind] | {"kind", "nonce"}, "Remote schema mismatch"
    )
    if kind == "loader":
        h.require(
            record["ready"] is True
            and record["source_sha256"] == hashlib.sha256(REMOTE_PROGRAM.encode()).hexdigest(),
            "Loader source binding mismatch",
        )
    elif kind == "start":
        h.require(
            type(record["pid"]) is int
            and record["pid"] > 1
            and all(
                isinstance(record[k], str) and record[k] for k in ("start", "boot", "app_start")
            )
            and type(record["utc"]) in (int, float)
            and math.isfinite(record["utc"]),
            "Invalid remote process identity",
        )
    elif kind == "terminal":
        record["usage"] = h.response_usage({"status": "completed", "usage": record["usage"]})
    elif kind in ("ready", "http"):
        h.require(
            type(record["status"]) is int and record["status"] == h.HTTP_OK, "Remote HTTP failed"
        )
        if kind == "ready":
            h.require(record["ready"] is True, "Remote readiness failed")
    elif kind == "probe":
        h.require(
            record["exited"] is True and record["survivors"] == [], "Remote child still present"
        )
    elif kind == "done":
        h.require(
            record["ok"] is True and record["clean_eof"] is True, "Remote completion uncertain"
        )
    elif kind == "error":
        raise h.RefusalError("Remote test unsuccessful; details withheld")
    return dict(record)


def remote_command(options: Json) -> str:
    nonce = options.get("nonce")
    h.require(
        isinstance(nonce, str)
        and len(nonce) == NONCE_HEX_LENGTH
        and all(c in "0123456789abcdef" for c in nonce),
        "Invalid launcher nonce",
    )
    assert isinstance(nonce, str)
    code = (
        "exec(__import__('zlib').decompress(__import__('base64').b64decode('"
        + base64.b64encode(zlib.compress(LOADER_PROGRAM.encode(), level=9)).decode()
        + "')))"
    )
    command = (
        'python -c "'
        + code
        + '" --nonce '
        + nonce
        + " --source-sha256 "
        + hashlib.sha256(REMOTE_PROGRAM.encode()).hexdigest()
    )
    h.require(
        len(command.encode()) < MAX_COMMAND_BYTES
        and len(quote_plus(command).encode()) < MAX_COMMAND_BYTES,
        "Remote command capacity exceeded",
    )
    return command


def remote_payload(options: Json) -> bytes:
    argv = ["-c", *[part for key, value in options.items() for part in ("--" + key, str(value))]]
    h.require(
        len(argv) <= MAX_ARGV_ITEMS and all(len(arg.encode()) <= MAX_ARG_BYTES for arg in argv),
        "Remote argv capacity exceeded",
    )
    raw = json.dumps({"program": REMOTE_PROGRAM, "argv": argv}, separators=(",", ":")).encode()
    h.require(len(raw) <= MAX_ENVELOPE_BYTES, "Remote envelope capacity exceeded")
    encoded = base64.b64encode(zlib.compress(raw, level=9))
    h.require(len(encoded) <= MAX_PAYLOAD_BYTES, "Remote payload capacity exceeded")
    return (
        b"\n".join(encoded[n : n + FRAME_BYTES] for n in range(0, len(encoded), FRAME_BYTES))
        + b"\n.\n"
    )


def collect(  # noqa: PLR0912, PLR0915 -- Explicit bounded PTY state and cleanup.
    arguments: list[str], path: Path, prefix: str, nonce: str, *, stdin_payload: bytes
) -> list[Json]:
    master, slave = pty.openpty()
    try:
        process = subprocess.Popen(
            arguments, stdin=slave, stdout=slave, stderr=slave, start_new_session=True
        )
    except OSError:
        os.close(master)
        raise
    finally:
        os.close(slave)
    payload = bytearray()
    records: list[Json] = []
    total = 0
    end = time.monotonic() + EXEC_SECONDS
    ready = False
    offset = 0
    transfer_end = end
    transfer_started = None
    try:
        os.set_blocking(master, False)
        while time.monotonic() < end:
            pending = ready and offset < len(stdin_payload)
            cbreak = pending and not (termios.tcgetattr(master)[3] & termios.ICANON)
            if pending:
                h.require(time.monotonic() < transfer_end, "Loader transfer deadline exhausted")
            readable, writable, _ = select.select(
                [master], [master] if pending and cbreak else [], [], 0.2
            )
            if readable:
                try:
                    chunk = os.read(master, 65536)
                except BlockingIOError:
                    continue
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                total += len(chunk)
                h.require(total <= h.MAX_BYTES, "Remote console capacity exceeded")
                payload.extend(chunk)
                while b"\n" in payload:
                    line, rest = payload.split(b"\n", 1)
                    payload[:] = rest
                    if PREFIX in line:
                        record = observation(bytes(line.split(PREFIX, 1)[1]).strip(), nonce)
                        h.require(
                            not records or records[-1]["kind"] != "done",
                            "Structured record after terminal completion",
                        )
                        if record["kind"] == "loader":
                            h.require(
                                not ready and not records and offset == 0,
                                "Duplicate or late loader READY",
                            )
                            h.create(path / f"{prefix}-loader.json", record)
                            ready = True
                            transfer_end = min(end, time.monotonic() + TRANSFER_SECONDS)
                            continue
                        h.require(
                            ready and offset == len(stdin_payload),
                            "Runtime record before transfer completion",
                        )
                        h.require(
                            record["kind"] not in {x["kind"] for x in records},
                            "Duplicate remote record",
                        )
                        h.create(path / f"{prefix}-{record['kind']}.json", record)
                        records.append(record)
            if writable:
                h.require(time.monotonic() < transfer_end, "Loader transfer deadline exhausted")
                if transfer_started is None:
                    transfer_started = time.time()
                segment = stdin_payload[offset : offset + FRAME_BYTES]
                try:
                    count = os.write(master, segment)
                except BlockingIOError:
                    continue
                h.require(0 < count <= len(segment), "Loader transfer failed")
                offset += count
                if offset == len(stdin_payload):
                    h.create(
                        path / f"{prefix}-transfer.json",
                        {
                            "nonce": nonce,
                            "source_sha256": hashlib.sha256(REMOTE_PROGRAM.encode()).hexdigest(),
                            "payload_sha256": hashlib.sha256(stdin_payload).hexdigest(),
                            "bytes_sent": offset,
                            "ready_sha256": artifact_hash(path / f"{prefix}-loader.json"),
                            "started": transfer_started,
                            "completed": time.time(),
                        },
                    )
        h.require(
            ready
            and offset == len(stdin_payload)
            and bool(records)
            and records[-1]["kind"] == "done",
            "Remote execution uncertain",
        )
        h.require(PREFIX not in payload, "Incomplete trailing structured record")
        remaining = end - time.monotonic()
        h.require(remaining > 0, "Natural CLI closure deadline exhausted")
        try:
            code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise h.RefusalError("Natural CLI closure uncertain") from None
        h.require(code == 0 and time.monotonic() < end, "Natural CLI exit zero required")
        h.create(
            path / f"{prefix}-cli-closed.json",
            {
                "nonce": nonce,
                "exit_code": 0,
                "natural": True,
                "done_sha256": artifact_hash(path / f"{prefix}-done.json"),
            },
        )
        return records
    finally:
        if process.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=3)
        os.close(master)


def remote_options(packet: Json, nonce: str, mode: str, extra: Json) -> Json:
    target = packet["instance"]
    return {
        "mode": mode,
        "nonce": nonce,
        "expires": packet["expires"],
        "boot": target["boot_id"],
        "app-start": target["process_start_ticks"],
        **extra,
    }


def remote(
    azure: AllRevisionsAzure, packet: Json, path: Path, prefix: str, mode: str, **extra: Any
) -> list[Json]:
    h.require(time.time() < packet["expires"], "Remote operation packet expired")
    nonce = uuid.uuid4().hex
    target = packet["instance"]
    options = remote_options(packet, nonce, mode, extra)
    args = [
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
        remote_command(options),
    ]
    sent = time.time()
    records: list[Json] = paced_exec(
        collect, args, path, prefix, nonce, packet=packet, stdin_payload=remote_payload(options)
    )
    received = time.time()
    expected = {
        "manifest": ["start", "manifest", "done"],
        "calibrate": ["start", "ready", "done"],
        "case": ["start", "http", "terminal", "done"],
        "probe": ["start", "probe", "done"],
    }
    h.require([x["kind"] for x in records] == expected[mode], "Remote phase order mismatch")
    child = records[0]
    h.require(
        child["boot"] == target["boot_id"]
        and child["app_start"] == target["process_start_ticks"]
        and sent - CLOCK_SKEW_SECONDS <= child["utc"] <= received + CLOCK_SKEW_SECONDS,
        "Remote instance or trusted-clock bracket mismatch",
    )
    if mode != "probe":
        remote(
            azure,
            packet,
            path,
            prefix + "-exit",
            "probe",
            **{
                "target-pid": child["pid"],
                "target-start": child["start"],
                "target-boot": child["boot"],
                "target-nonce": child["nonce"],
            },
        )
        h.create(
            path / f"{prefix}-exit-verified.json",
            {
                **run_binding(packet),
                "instance": instance_binding(target),
                "child_sha256": artifact_hash(path / f"{prefix}-start.json"),
                "target": {k: child[k] for k in ("pid", "start", "boot", "nonce")},
                "probe_sha256": {
                    kind: artifact_hash(path / f"{prefix}-exit-{kind}.json")
                    for kind in ("loader", "transfer", "start", "probe", "done", "cli-closed")
                },
                "sent": sent,
                "received": received,
            },
        )
    return records


def run_binding(packet: Json) -> Json:
    return {"packet_sha256": packet.get("packet_sha256"), "run_id": packet["run_id"]}


def instance_binding(target: Json) -> Json:
    return {
        key: target[key]
        for key in ("revision", "replica", "container", "boot_id", "process_start_ticks")
    }


def artifact_hash(path: Path) -> str:
    r.read(path)
    return str(h.file_hash(path))


def observed_records(path: Path, prefix: str, kinds: tuple[str, ...]) -> list[Json]:
    start = r.read(path / f"{prefix}-start.json")
    records = [
        observation(json.dumps(r.read(path / f"{prefix}-{kind}.json")).encode(), start["nonce"])
        for kind in kinds
    ]
    h.require([x["kind"] for x in records] == list(kinds), "Receipt phase order mismatch")
    return records


def transport_receipt(path: Path, packet: Json, prefix: str, options: Json) -> None:
    nonce = options["nonce"]
    loader_path = path / f"{prefix}-loader.json"
    h.require(
        observation(json.dumps(r.read(loader_path)).encode(), nonce)["kind"] == "loader",
        "Loader READY receipt required",
    )
    transfer = r.read(path / f"{prefix}-transfer.json")
    closed = r.read(path / f"{prefix}-cli-closed.json")
    h.require(
        set(closed) == {"nonce", "exit_code", "natural", "done_sha256"}
        and closed["nonce"] == nonce
        and type(closed["exit_code"]) is int
        and closed["exit_code"] == 0
        and closed["natural"] is True
        and closed["done_sha256"] == artifact_hash(path / f"{prefix}-done.json"),
        "Natural CLI closure receipt binding mismatch",
    )
    payload = remote_payload(options)
    h.require(
        set(transfer)
        == {
            "nonce",
            "source_sha256",
            "payload_sha256",
            "bytes_sent",
            "ready_sha256",
            "started",
            "completed",
        }
        and transfer["nonce"] == nonce
        and transfer["source_sha256"] == hashlib.sha256(REMOTE_PROGRAM.encode()).hexdigest()
        and transfer["payload_sha256"] == hashlib.sha256(payload).hexdigest()
        and type(transfer["bytes_sent"]) is int
        and transfer["bytes_sent"] == len(payload)
        and transfer["ready_sha256"] == artifact_hash(loader_path)
        and all(
            type(transfer[k]) in (int, float) and math.isfinite(transfer[k])
            for k in ("started", "completed")
        )
        and packet["created"] <= transfer["started"] < packet["expires"]
        and 0 <= transfer["completed"] - transfer["started"] <= TRANSFER_SECONDS,
        "Loader transfer receipt binding mismatch",
    )


def remote_receipt(
    path: Path, packet: Json, prefix: str, kinds: tuple[str, ...], *, extra: Json | None = None
) -> Json:
    records = observed_records(path, prefix, kinds)
    child = records[0]
    exited = r.read(path / f"{prefix}-exit-verified.json")
    probe = observed_records(path, prefix + "-exit", ("start", "probe", "done"))
    transport_receipt(
        path,
        packet,
        prefix,
        remote_options(
            packet, child["nonce"], "case" if "http" in kinds else "calibrate", extra or {}
        ),
    )
    transport_receipt(
        path,
        packet,
        prefix + "-exit",
        remote_options(
            packet,
            probe[0]["nonce"],
            "probe",
            {
                "target-pid": child["pid"],
                "target-start": child["start"],
                "target-boot": child["boot"],
                "target-nonce": child["nonce"],
            },
        ),
    )
    h.require(
        all(exited.get(k) == v for k, v in run_binding(packet).items())
        and exited.get("instance") == instance_binding(packet["instance"])
        and exited.get("child_sha256") == artifact_hash(path / f"{prefix}-start.json")
        and exited.get("target") == {k: child[k] for k in ("pid", "start", "boot", "nonce")}
        and exited.get("probe_sha256")
        == {
            kind: artifact_hash(path / f"{prefix}-exit-{kind}.json")
            for kind in ("loader", "transfer", "start", "probe", "done", "cli-closed")
        },
        "Independent exit receipt binding mismatch",
    )
    h.require(
        child["boot"] == probe[0]["boot"] == packet["instance"]["boot_id"]
        and child["app_start"] == probe[0]["app_start"] == packet["instance"]["process_start_ticks"]
        and probe[0]["nonce"] != child["nonce"]
        and type(exited.get("sent")) in (int, float)
        and type(exited.get("received")) in (int, float)
        and math.isfinite(exited["sent"])
        and math.isfinite(exited["received"])
        and packet["created"] <= exited["sent"] <= exited["received"]
        and exited["sent"] < packet["expires"]
        and exited["sent"] - CLOCK_SKEW_SECONDS
        <= child["utc"]
        <= exited["received"] + CLOCK_SKEW_SECONDS,
        "Receipt instance or trusted-clock bracket mismatch",
    )
    return {
        "prefix": prefix,
        "files_sha256": {
            kind: artifact_hash(path / f"{prefix}-{kind}.json")
            for kind in ("loader", "transfer", *kinds, "cli-closed", "exit-verified")
        },
    }


def accounts(snapshot: Json) -> Json:
    admin = copy.deepcopy(snapshot["admin"])
    for group in admin["credit_groups"].values():
        live = group["live"]
        h.require(
            live["active_reservations"] == 0
            and abs(live["reserved_inflight_usd"]) <= INFLIGHT_EPSILON,
            "Account not quiet",
        )
        live["reserved_inflight_usd"] = 0
    return h.accounts(admin)


def stable(before: Json, after: Json, *, identity: bool = True) -> None:
    h.require(accounts(before) == accounts(after), "Canonical finance drift")
    configuration_stable(before, after)
    if identity:
        h.require(
            h.process_identity(before) == h.process_identity(after), "Application process changed"
        )
        h.require(before["request_counters"] == after["request_counters"], "Unexplained requests")


def configuration_stable(before: Json, after: Json) -> None:
    for field in ("config", "models", "model_aliases"):
        h.require(before["admin"].get(field) == after["admin"].get(field), "Configuration drift")
    groups_before = {
        k: {f: v for f, v in group.items() if f != "live"}
        for k, group in before["admin"]["credit_groups"].items()
    }
    groups_after = {
        k: {f: v for f, v in group.items() if f != "live"}
        for k, group in after["admin"]["credit_groups"].items()
    }
    h.require(
        groups_before == groups_after
        and before["environment_sha256"] == after["environment_sha256"],
        "Policy/environment drift",
    )


def effect_current(packet: Json) -> None:
    h.require(
        time.time() < packet["expires"] and source_binding() == packet["source_binding"],
        "Effect packet expired or source changed",
    )


def immutable(app: Json) -> Json:
    view = h.projection(app)["properties"]
    config = copy.deepcopy(view["configuration"])
    config["ingress"].pop("ipSecurityRestrictions", None)
    return {"configuration": config, "template": view["template"], "identity": app.get("identity")}


def raw(azure: AllRevisionsAzure, app_id: str) -> Json:
    return dict(
        azure.run(["rest", "--method", "get", "--url", app_id + "?api-version=" + API_VERSION])
    )


def context(packet: Json) -> tuple[AllRevisionsAzure, Json, Any]:
    h.require(packet["source_binding"] == source_binding(), "Executable/helper drift")
    validate_manifest(packet["runtime_manifest"])
    azure = AllRevisionsAzure(
        packet["subscription"], packet["resource_group"], packet["app"], r.Budget()
    )
    app = raw(azure, packet["app_id"])
    h.require(immutable(app) == packet["immutable"], "Immutable application configuration drift")
    values, pins = h.resolve(azure, app)
    h.require(pins == packet["pins"], "Secret version/value drift")
    settings = h.settings_from(values)
    h.validate_modes(app, settings)
    h.require(settings.retry_attempts == 0, "Retry policy drift")
    h.require(
        h.cases_for(settings, list(settings.models)) == packet["cases"], "Model/pricing drift"
    )
    h.require(
        packet["body_hashes"]
        == [h.digest(h.body_for(case["model"], case["stream"])) for case in packet["cases"]],
        "Case body drift",
    )
    return azure, app, settings


async def public_status(origin: str) -> Json:
    async with (
        asyncio.timeout(10),
        httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=5) as client,
        client.stream("GET", origin + "/health/ready") as response,
    ):
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            h.require(len(body) <= PUBLIC_BODY_BYTES, "Public readiness response too large")
        return {"status": response.status_code, "body_sha256": hashlib.sha256(body).hexdigest()}


def denial(azure: AllRevisionsAzure, packet: Json, *, prefix: str | None = None) -> Json:
    before = raw(azure, packet["app_id"])
    h.require(
        before["properties"]["configuration"]["ingress"]["ipSecurityRestrictions"] == DENY,
        "Exact static DENY required",
    )
    first = local_snapshot(azure, before, packet)
    h.require(
        h.process_identity(first) == h.process_identity(packet["instance"]),
        "DENY probe instance changed",
    )
    observations = asyncio.run(
        public_status("https://" + before["properties"]["configuration"]["ingress"]["fqdn"])
    )
    prefix = prefix or "deny-" + uuid.uuid4().hex
    records = remote(azure, packet, packet["directory"], prefix, "calibrate")
    h.require(
        records[1]["ready"] is True and observations["status"] == h.HTTP_DENIED,
        "Public/loopback DENY evidence failed",
    )
    after = raw(azure, packet["app_id"])
    stable(first, local_snapshot(azure, after, packet))
    h.require(
        h.projection(before) == h.projection(after), "Ingress changed across DENY observations"
    )
    return {
        "scope": "trusted-arm-and-endpoints",
        "arm_sha256": h.digest(h.projection(after)),
        "remote": remote_receipt(packet["directory"], packet, prefix, ("start", "ready", "done")),
        **observations,
    }


def patch(azure: AllRevisionsAzure, packet: Json, path: Path, name: str, body: Json) -> None:
    effect_current(packet)
    h.create(path / (name + "-proposal.json"), body)
    h.create(
        path / (name + "-consumed.json"),
        {"packet_sha256": packet["packet_sha256"], "body_sha256": h.digest(body)},
    )
    effect_current(packet)
    azure.run(
        [
            "rest",
            "--method",
            "patch",
            "--url",
            packet["app_id"] + "?api-version=" + API_VERSION,
            "--body",
            "@" + str(path / (name + "-proposal.json")),
        ]
    )


def prepare(args: argparse.Namespace) -> None:
    path = Path(args.directory)
    directory(path)
    h.require(not list(path.iterdir()), "New empty run directory required")
    policy_path = getattr(args, "operator_policy", None)
    h.require(
        isinstance(policy_path, (str, Path)) and bool(policy_path),
        "Private operator policy path required",
    )
    policy = load_operator_policy(Path(policy_path))
    if policy["predecessor"] is not None:
        policy_predecessor(policy)
    azure = AllRevisionsAzure(args.subscription, args.resource_group, args.app, r.Budget())
    app = azure.show()
    app = raw(azure, app["id"])
    values, pins = h.resolve(azure, app)
    h.require(
        all(
            name in pins
            for name in (
                "FOUNDRY_BACKENDS_JSON",
                "FOUNDRY_CLIENT_API_KEYS_JSON",
                "FOUNDRY_ADMIN_API_KEYS_JSON",
            )
        ),
        "Credential-bearing values must be secret references",
    )
    settings = h.settings_from(values)
    h.validate_modes(app, settings)
    h.require(settings.retry_attempts == 0, "Retry0 required")
    cases = h.cases_for(settings, list(settings.models))
    h.require(
        h.PROMPT == "Reply with one short word."
        and h.MAX_OUTPUT == REMOTE_MAX_OUTPUT
        and h.MAX_INPUT == REMOTE_MAX_INPUT,
        "Fixed remote body contract changed",
    )
    reserve = sum(case["reserve_usd"] for case in cases)
    h.require(
        reserve + policy["retained_prior_usd"] <= policy["limit_usd"],
        "New allocation exceeds approved operator limit",
    )
    production = AllRevisionsAzure(
        args.subscription, args.production_resource_group, args.production_app, r.Budget()
    )
    production_values, _ = h.resolve(production, production.show())
    resources = h.dedicated_resources(azure, cases, h.settings_from(production_values))
    snapshot = local_snapshot(azure, app)
    h.verify_environment(snapshot, values)
    image = app["properties"]["template"]["containers"][0]["image"]
    digest = image.rsplit("@sha256:", 1)
    h.require(
        len(digest) == IMAGE_PARTS
        and bool(digest[0])
        and len(digest[1]) == SHA256_HEX_LENGTH
        and all(c in "0123456789abcdef" for c in digest[1]),
        "Immutable image digest required",
    )
    accounts(snapshot)
    created = time.time()
    expires = created + PACKET_SECONDS
    cycle_guard(snapshot, expires)
    packet = {
        "schema": 1,
        "run_id": uuid.uuid4().hex,
        "subscription": args.subscription,
        "resource_group": args.resource_group,
        "app": args.app,
        "app_id": app["id"],
        "created": created,
        "expires": expires,
        "source_binding": source_binding(),
        "remote_sha256": hashlib.sha256(REMOTE_PROGRAM.encode()).hexdigest(),
        "immutable": immutable(app),
        "pins": pins,
        "cases": cases,
        "body_hashes": [h.digest(h.body_for(case["model"], case["stream"])) for case in cases],
        "reserved_usd": reserve,
        "limit_usd": policy["limit_usd"],
        "historical_unknown_usd": policy["historical_unknown_usd"],
        "operator_policy": policy,
        "operator_policy_sha256": h.digest(policy),
        "resources": resources,
        "instance": snapshot,
        "original_ingress": app["properties"]["configuration"]["ingress"],
        "denial_scope": "trusted-arm-and-endpoints",
    }
    packet["directory"] = path
    manifest = remote(
        azure,
        packet,
        path,
        "manifest",
        "manifest",
        packages=json.dumps([x.name for x in requirements()]),
    )[1]
    validate_manifest(manifest)
    packet["runtime_manifest"] = manifest
    packet.pop("directory")
    h.create(path / "prepared.json", packet)


def load(path: Path, approval: Path, operation: str) -> Json:
    directory(path)
    packet = r.read(path / "prepared.json")
    policy = packet_operator_policy(packet)
    if policy["predecessor"] is not None:
        policy_predecessor(policy)
    verdict = r.read(approval)
    h.require(
        verdict.get("approved") is True and verdict.get("packet_sha256") == h.digest(packet),
        "Independent exact packet approval required",
    )
    operations = verdict.get("operations")
    known = {"fence", "calibrate", "restart", "retire"} | {f"case:{n}" for n in range(CASE_COUNT)}
    h.require(
        isinstance(operations, list)
        and all(isinstance(item, str) and item in known for item in operations)
        and len(set(operations)) == len(operations)
        and operation in operations,
        "Explicit operation approval required",
    )
    h.require(
        packet["schema"] == 1
        and packet["created"]
        <= time.time()
        < packet["expires"]
        <= packet["created"] + PACKET_SECONDS + 1,
        "Packet expired or malformed",
    )
    h.require(
        packet["limit_usd"] == policy["limit_usd"]
        and packet["historical_unknown_usd"] == policy["historical_unknown_usd"]
        and len(packet["cases"]) == CASE_COUNT
        and packet["reserved_usd"] == sum(x["reserve_usd"] for x in packet["cases"])
        and packet["reserved_usd"] + policy["retained_prior_usd"] <= policy["limit_usd"],
        "Allocation drift",
    )
    packet["packet_sha256"] = h.digest(packet)
    cycle_guard(packet["instance"], packet["expires"])
    packet["directory"] = path
    return packet


def case_binding(packet: Json, index: int) -> Json:
    body_hash = packet["body_hashes"][index]
    return {
        **run_binding(packet),
        "index": index,
        "body_sha256": body_hash,
        "case_sha256": h.digest(
            {
                "run_id": packet["run_id"],
                "index": index,
                "case": packet["cases"][index],
                "body_sha256": body_hash,
            }
        ),
    }


def calibration_baseline(path: Path, packet: Json) -> tuple[Json, str]:
    consumed = path / "calibration-consumed.json"
    h.require(r.read(consumed) == run_binding(packet), "Calibration consumption binding mismatch")
    receipt = r.read(path / "calibration-passed.json")
    h.require(
        all(receipt.get(k) == v for k, v in run_binding(packet).items())
        and receipt.get("consumed_sha256") == artifact_hash(consumed)
        and receipt.get("before") == packet["instance"]
        and receipt["denial"]["remote"]
        == remote_receipt(path, packet, "calibration", ("start", "ready", "done"))
        and receipt["denial"]["status"] == h.HTTP_DENIED
        and receipt["denial"]["scope"] == packet["denial_scope"],
        "Calibration receipt binding mismatch",
    )
    stable(receipt["before"], receipt["after"])
    return receipt["after"], artifact_hash(path / "calibration-passed.json")


def baseline(path: Path, packet: Json, index: int, pricing: Any) -> tuple[Json, str]:
    previous, receipt_hash = calibration_baseline(path, packet)
    for number in range(index):
        prefix = f"case-{number}"
        consumed_path = path / f"{prefix}-consumed.json"
        case = packet["cases"][number]
        h.require(
            r.read(consumed_path)
            == {
                **case_binding(packet, number),
                "reserve_usd": case["reserve_usd"],
                "previous_sha256": h.digest(previous),
                "previous_receipt_sha256": receipt_hash,
            },
            "Case consumption chain mismatch",
        )
        receipt = r.read(path / f"{prefix}-passed.json")
        records = observed_records(path, prefix, ("start", "http", "terminal", "done"))
        h.require(
            all(receipt.get(k) == v for k, v in case_binding(packet, number).items())
            and receipt.get("consumed_sha256") == artifact_hash(consumed_path)
            and receipt.get("previous_receipt_sha256") == receipt_hash
            and receipt.get("remote")
            == remote_receipt(
                path,
                packet,
                prefix,
                ("start", "http", "terminal", "done"),
                extra={"model": case["model"], "stream": str(case["stream"]).lower()},
            )
            and receipt.get("usage") == records[2]["usage"],
            "Case passed receipt binding mismatch",
        )
        stable(previous, receipt["before"])
        configuration_stable(receipt["before"], receipt["after"])
        h.require(
            h.process_identity(receipt["before"]) == h.process_identity(receipt["after"]),
            "Receipt application identity changed",
        )
        debit = usage_cost(receipt["usage"], case["model"], pricing)
        h.require(
            debit is not None and debit <= case["reserve_usd"] and receipt["debit_usd"] == debit,
            "Receipt settlement estimate mismatch",
        )
        assert debit is not None
        h.verify_debit(
            accounts(receipt["before"]), accounts(receipt["after"]), case["group"], debit
        )
        counter_check(receipt["before"], receipt["after"], case)
        previous, receipt_hash = receipt["after"], artifact_hash(path / f"{prefix}-passed.json")
    h.require(
        not (path / f"case-{index}-consumed.json").exists(), "Slot already consumed; no replay"
    )
    return dict(previous), receipt_hash


def counter_check(before: Json, after: Json, case: Json) -> None:
    def counts(snapshot: Json) -> Json:
        return dict(line.rsplit(" ", 1) for line in snapshot["request_counters"])

    old, new = counts(before), counts(after)

    def escape(value: object) -> str:
        return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

    expected = (
        'foundry_router_requests_total{model="'
        + escape(case["model"])
        + '",backend="'
        + escape(case["backend"])
        + '",status="200"}'
    )
    for key in old.keys() | new.keys() | {expected}:
        h.require(
            float(new.get(key, 0)) - float(old.get(key, 0)) == (1 if key == expected else 0),
            "Unexpected dispatch counters",
        )


def usage_cost(usage: Json, model: str, pricing: Any) -> float | None:
    response = SimpleNamespace(
        body=json.dumps({"usage": usage}).encode(), headers={"content-type": "application/json"}
    )
    return estimate_response_usage_cost(response, model, pricing)


def execute(args: argparse.Namespace) -> None:  # noqa: PLR0915 -- Explicit one-use stages share the reviewed state checks.
    path = Path(args.directory)
    if args.stage == "case":
        h.require(
            type(args.index) is int and 0 <= args.index < CASE_COUNT,
            "Valid next case index required",
        )
    operation = f"case:{args.index}" if args.stage == "case" else args.stage
    packet = load(path, Path(args.approval), operation)
    with r.lock(path / "execution.lock"):
        azure, app, settings = context(packet)
        stage = args.stage
        if stage == "fence":
            h.require(not (path / "fence-consumed.json").exists(), "Fence already consumed")
            ingress = copy.deepcopy(app["properties"]["configuration"]["ingress"])
            h.require(ingress == packet["original_ingress"], "Original ingress drift")
            adoption = ingress.get("ipSecurityRestrictions") == DENY
            if adoption:
                effect_current(packet)
                h.create(
                    path / "fence-consumed.json",
                    {
                        **run_binding(packet),
                        "operation": "adopt-existing-deny",
                        "ingress_sha256": h.digest(ingress),
                    },
                )
            else:
                ingress["ipSecurityRestrictions"] = DENY
                patch(
                    azure,
                    packet,
                    path,
                    "fence",
                    {"properties": {"configuration": {"ingress": ingress}}},
                )
            end = time.monotonic() + POLL_SECONDS
            while (
                raw(azure, packet["app_id"])["properties"]["configuration"]["ingress"][
                    "ipSecurityRestrictions"
                ]
                != DENY
            ):
                h.require(time.monotonic() < end, "Fence convergence unproven")
                time.sleep(1)
            evidence = denial(azure, packet)
            evidence.update(
                {
                    **run_binding(packet),
                    "fence_operation": "adopt-existing-deny" if adoption else "patch-deny",
                    "consumed_sha256": artifact_hash(path / "fence-consumed.json"),
                }
            )
            h.create(path / "fence-passed.json", evidence)
            return
        r.read(path / "fence-passed.json")
        if stage == "calibrate":
            h.create(path / "calibration-consumed.json", run_binding(packet))
            evidence = denial(azure, packet, prefix="calibration")
            after = local_snapshot(azure, app, packet)
            stable(packet["instance"], after)
            h.create(
                path / "calibration-passed.json",
                {
                    **run_binding(packet),
                    "consumed_sha256": artifact_hash(path / "calibration-consumed.json"),
                    "before": packet["instance"],
                    "after": after,
                    "denial": evidence,
                },
            )
            return
        r.read(path / "calibration-passed.json")
        if stage == "case":
            h.require(
                type(args.index) is int and 0 <= args.index < CASE_COUNT,
                "Valid next case index required",
            )
            before, previous_receipt = baseline(path, packet, args.index, settings.pricing)
            stable(before, local_snapshot(azure, app, packet))
            denial(azure, packet)
            case = packet["cases"][args.index]
            effect_current(packet)
            h.create(
                path / f"case-{args.index}-consumed.json",
                {
                    **case_binding(packet, args.index),
                    "reserve_usd": case["reserve_usd"],
                    "previous_sha256": h.digest(before),
                    "previous_receipt_sha256": previous_receipt,
                },
            )
            current = local_snapshot(azure, app, packet)
            stable(before, current)
            records = remote(
                azure,
                packet,
                path,
                f"case-{args.index}",
                "case",
                model=case["model"],
                stream=str(case["stream"]).lower(),
            )
            after = local_snapshot(azure, app, packet)
            context(packet)
            configuration_stable(current, after)
            h.require(
                h.process_identity(current) == h.process_identity(after),
                "Application changed during paid case",
            )
            debit = usage_cost(records[2]["usage"], case["model"], settings.pricing)
            h.require(
                debit is not None and debit <= case["reserve_usd"], "Unbounded settlement estimate"
            )
            assert debit is not None
            h.verify_debit(accounts(current), accounts(after), case["group"], debit)
            counter_check(current, after, case)
            h.create(
                path / f"case-{args.index}-passed.json",
                {
                    **case_binding(packet, args.index),
                    "consumed_sha256": artifact_hash(path / f"case-{args.index}-consumed.json"),
                    "previous_receipt_sha256": previous_receipt,
                    "remote": remote_receipt(
                        path,
                        packet,
                        f"case-{args.index}",
                        ("start", "http", "terminal", "done"),
                        extra={"model": case["model"], "stream": str(case["stream"]).lower()},
                    ),
                    "before": current,
                    "after": after,
                    "usage": records[2]["usage"],
                    "debit_usd": debit,
                },
            )
            return
        final, _ = baseline(path, packet, CASE_COUNT, settings.pricing)
        stable(final, local_snapshot(azure, app, packet), identity=stage != "retire")
        if stage == "restart":
            denial(azure, packet)
            time.sleep(DRAIN_SECONDS)
            stable(final, local_snapshot(azure, app, packet))
            effect_current(packet)
            h.create(path / "restart-consumed.json", {"packet_sha256": packet["packet_sha256"]})
            effect_current(packet)
            azure.app_command(["revision", "restart", "--revision", final["revision"]])
            end = time.monotonic() + POLL_SECONDS
            while time.monotonic() < end:
                workers = azure.writers(allow_none=True)
                containers = (
                    workers[0].get("properties", {}).get("containers", []) if workers else []
                )
                if not (
                    len(containers) == 1
                    and containers[0].get("ready")
                    and containers[0].get("started")
                ):
                    time.sleep(1)
                    continue
                successor = local_snapshot(azure, azure.show(), packet)
                h.require(
                    time.monotonic() < end, "Restart replacement observation exceeded deadline"
                )
                if (
                    h.process_identity(successor) != h.process_identity(final)
                    and successor["generation"] != final["generation"]
                ):
                    stable(final, successor, identity=False)
                    context(packet)
                    packet["instance"] = successor
                    evidence = denial(azure, packet)
                    h.create(path / "restart-passed.json", {"after": successor, "denial": evidence})
                    return
                time.sleep(1)
            raise h.RefusalError("Restart replacement/persistence unproven; no replay")
        h.require(stage == "retire", "Unknown stage")
        restarted = r.read(path / "restart-passed.json")["after"]
        stable(restarted, local_snapshot(azure, app, packet))
        packet["instance"] = restarted
        denial(azure, packet)
        template = copy.deepcopy(app["properties"]["template"])
        template["scale"]["minReplicas"] = 0
        template.pop("revisionSuffix", None)
        patch(azure, packet, path, "retire", {"properties": {"template": template}})
        updated = raw(azure, packet["app_id"])
        h.require(
            updated["properties"]["template"]["scale"]["minReplicas"] == 0
            and updated["properties"]["configuration"]["ingress"]["ipSecurityRestrictions"] == DENY,
            "Retirement configuration unproven",
        )
        actual_template = copy.deepcopy(updated["properties"]["template"])
        actual_template.pop("revisionSuffix", None)
        h.require(
            actual_template == template
            and updated["properties"]["configuration"] == app["properties"]["configuration"],
            "Retirement changed other settings",
        )
        workers = azure.writers(allow_none=True)
        h.require(
            all(
                worker["revision"] == updated["properties"]["latestReadyRevisionName"]
                for worker in workers
            ),
            "Retirement has an old/unapproved worker",
        )
        h.create(
            path / "retire-passed.json",
            {
                "configuration_sha256": h.digest(h.projection(updated)),
                "finance_after_retire": "not_observed",
                "observed_workers": len(workers),
                "retirement_status": "zero_workers"
                if not workers
                else "min0_configured_worker_pending",
                "last_verified_finance": accounts(restarted),
            },
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage", choices=("prepare", "fence", "calibrate", "case", "restart", "retire")
    )
    parser.add_argument("--directory", required=True)
    parser.add_argument("--approval")
    parser.add_argument("--operator-policy")
    parser.add_argument("--index", type=int)
    for flag in (
        "subscription",
        "resource-group",
        "app",
        "production-resource-group",
        "production-app",
    ):
        parser.add_argument("--" + flag)
    args = parser.parse_args()
    try:
        if args.stage == "prepare":
            h.require(bool(args.operator_policy), "Private operator policy path required")
            h.require(
                all(
                    getattr(args, field)
                    for field in (
                        "subscription",
                        "resource_group",
                        "app",
                        "production_resource_group",
                        "production_app",
                    )
                ),
                "Explicit discovery targets required",
            )
            prepare(args)
        else:
            h.require(bool(args.approval), "Exact packet approval path required")
            execute(args)
    except (
        h.RefusalError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        TimeoutError,
        subprocess.SubprocessError,
        httpx.HTTPError,
    ):
        print(
            json.dumps({"status": "stopped_unverified", "stage": args.stage, "details": "withheld"})
        )
        return 1
    print(json.dumps({"status": "stage_passed", "stage": args.stage}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
