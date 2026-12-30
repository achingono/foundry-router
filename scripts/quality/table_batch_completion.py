"""Specific one-use continuation of the stopped original G1 remaining slots.

No replay/reconnect/budget reset. The operator is trusted and public DENY stays.
"""

from __future__ import annotations

# ruff: noqa: E501 -- Frozen embedded subprocess programs preserve source bytes.
import argparse
import ast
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
import uuid
import zlib
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote_plus

import httpx
import table_fenced_acceptance as f
import table_production_acceptance as h
import table_production_acceptance_recovery as r
from table_production_acceptance_continue import AllRevisionsAzure

Json = dict[str, Any]
WINDOW_SECONDS = 1800
EXECUTION_SECONDS = 1600
MAX_SESSIONS = 6
COLLECT_SECONDS = 420
SUPERVISOR_SECONDS = 375
RECORD_COUNT = 24
NONCE_COUNT = 8
COUNTER_PARTS = 2
QUIET_SECONDS = 100
PIPE_BYTES = 65536
CONSOLE_BYTES = 524288
PREFIX = b"FR_TABLE_BATCH:"
INDEXES = [1, 2, 3]
SNAPSHOT_NAMES = ["before", "after-1", "after-2", "after-3"]
HISTORICAL_APPROVALS = {
    "approval-fence-calibrate.json": ["fence", "calibrate"],
    "approval-paid-restart-retire.json": [
        "case:0",
        "case:1",
        "case:2",
        "case:3",
        "restart",
        "retire",
    ],
}


def _function(module: Any, name: str, alias: str | None = None) -> str:
    source = Path(module.__file__).read_text()
    node = next(
        n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == name
    )
    text = ast.get_source_segment(source, node)
    assert text is not None
    return text.replace("def " + name + "(", "def " + (alias or name) + "(", 1) + "\n"


_HELPERS = (
    _function(h, "accounts", "ledger_accounts")
    + _function(h, "process_identity")
    + _function(h, "unchanged")
    + _function(h, "verify_debit")
    + _function(h, "response_usage")
    + _function(f, "accounts")
    + _function(f, "configuration_stable")
    + _function(f, "stable")
    + _function(f, "cycle_guard")
    + _function(f, "counter_check")
    + _function(f, "usage_cost")
    + _function(f, "observation", "child_observation")
)

_REMOTE_CORE = r"""
import os,signal
ACTIVE_PID=None
def alarm(*_):
    if ACTIVE_PID is not None:
        try:os.killpg(ACTIVE_PID,signal.SIGKILL)
        except ProcessLookupError:pass
    os._exit(124)
signal.signal(signal.SIGALRM,alarm);signal.alarm(375)
import base64,copy,hashlib,json,math,select,subprocess,sys,time,zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from foundry_router.credit import estimate_response_usage_cost
from datetime import datetime
Json=dict[str,Any]
TOLERANCE=0.000002
INFLIGHT_EPSILON=1e-12
MAX_INPUT=64
MAX_OUTPUT=128
MAX_RECORD_BYTES=65536
RESET_MARGIN_SECONDS=600
def require(ok,message="invalid batch"):
    if not ok:raise ValueError("invalid batch")
def unpack(value,encoded_limit=2048):
    require(isinstance(value,str) and len(value.encode())<=encoded_limit)
    decoder=zlib.decompressobj()
    raw=decoder.decompress(base64.b64decode(value,validate=True),65537)
    require(len(raw)<=65536 and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail)
    return decode(raw)
def decode(raw):
    def pairs(items):
        value={}
        for key,item in items:
            require(key not in value);value[key]=item
        return value
    def constant(_):raise ValueError("invalid batch")
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)
def ticks(pid):
    return Path("/proc/"+str(pid)+"/stat").read_text().rsplit(")",1)[1].split()[19]
def ident():
    return dict(pid=os.getpid(),start=ticks(os.getpid()),
                boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),app_start=ticks(1))
def emit(kind,**data):
    record=dict(kind=kind,nonce=opts["--nonce"],binding=opts["--binding"],**data)
    encoded=json.dumps(record,separators=(",",":"))
    require(len(encoded.encode())<=65536)
    print("FR_TABLE_BATCH:"+encoded,flush=True)
def survivors(nonce):
    result=[]
    for path in Path("/proc").iterdir():
        if path.name.isdigit() and int(path.name)!=os.getpid():
            try:args=(path/"cmdline").read_bytes().split(b"\0")
            except (FileNotFoundError,ProcessLookupError):continue
            if any(a==b"--nonce" and i+1<len(args) and args[i+1]==nonce.encode()
                   for i,a in enumerate(args)):
                result.append(int(path.name))
    return result
def nonce(role):
    return hashlib.sha256((original_sha+":"+opts["--nonce"]+":"+role).encode()).hexdigest()[:32]
def run_process(code,argv,seconds,prefix):
    global ACTIVE_PID
    deadline=time.monotonic()+seconds
    process=subprocess.Popen([sys.executable,"-c",code,*argv],stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT,start_new_session=True)
    ACTIVE_PID=process.pid
    output=bytearray()
    try:
        while time.monotonic()<deadline:
            require(process.stdout is not None)
            if select.select([process.stdout],[],[],0.1)[0]:
                chunk=os.read(process.stdout.fileno(),4096)
                if not chunk:break
                output.extend(chunk);require(len(output)<=65536)
        else:require(False)
        remaining=deadline-time.monotonic();require(remaining>0)
        require(process.wait(timeout=remaining)==0 and time.monotonic()<deadline)
        lines=[]
        for line in output.splitlines(keepends=True):
            if prefix in line:
                require(line.count(prefix)==1 and line.endswith((b"\r",b"\n")))
                lines.append(decode(line.split(prefix,1)[1]))
        return process.pid,lines
    finally:
        try:
            if process.poll() is None:
                try:os.killpg(process.pid,signal.SIGTERM)
                except ProcessLookupError:pass
                try:process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    try:os.killpg(process.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
                    process.wait(timeout=3)
        finally:
            if process.stdout is not None:process.stdout.close()
            ACTIVE_PID=None
def diagnostic(phase):
    n=nonce("snapshot:"+str(phase))
    wrapper="import os,signal;signal.signal(signal.SIGALRM,lambda *_:os._exit(124));signal.alarm(35);exec("+repr(SNAPSHOT_PROGRAM)+")"
    pid,lines=run_process(wrapper,["--nonce",n],35,b"G1_SNAPSHOT:")
    require(len(lines)==1 and survivors(n)==[])
    observed=lines[0]
    for key in ("revision","replica","container","generation"):
        observed[key]=baseline[key]
    require(observed["ready"] is True and observed["boot_id"]==opts["--boot"]
            and observed["process_start_ticks"]==opts["--app-start"])
    accounts(observed);cycle_guard(observed,float(opts["--expires"]))
    require(set(observed)==set(baseline))
    emit("snapshot",phase=phase,snapshot=observed,pid=pid,diagnostic_nonce=n,exited=True)
    return observed
def main():
    global opts,baseline,original_sha
    require(len(sys.argv)%2==1)
    opts=dict(zip(sys.argv[1::2],sys.argv[2::2]))
    require(len(opts)*2==len(sys.argv)-1 and set(opts)=={"--mode","--nonce","--expires","--boot",
            "--app-start","--cases","--baseline-0","--baseline-1","--binding","--original-sha"}
            and opts["--mode"]=="batch")
    expected=hashlib.sha256(json.dumps({k:v for k,v in opts.items() if k!="--binding"},sort_keys=True).encode()).hexdigest()
    require(opts["--binding"]==expected)
    original_sha=opts["--original-sha"]
    require(len(opts["--baseline-0"].encode())<=2048 and len(opts["--baseline-1"].encode())<=2048)
    baseline=unpack(opts["--baseline-0"]+opts["--baseline-1"],4096);cases=unpack(opts["--cases"])
    require([x["index"] for x in cases]==[1,2,3])
    deadline=time.monotonic()+375
    who=ident()
    require(who["boot"]==opts["--boot"] and who["app_start"]==opts["--app-start"]
            and time.time()<float(opts["--expires"]))
    emit("start",**who,utc=time.time())
    before=diagnostic(0);stable(baseline,before)
    require(before["server_command_sha256"]==baseline["server_command_sha256"])
    previous=hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest()
    for item in cases:
        index=item["index"];require(type(index) is int)
        needed=(4-index)*102+8
        require(deadline-time.monotonic()>=needed and time.time()+needed<float(opts["--expires"]))
        child_nonce=nonce("case:"+str(index))
        require(item["child_nonce"]==child_nonce)
        args=["--mode","case","--nonce",child_nonce,"--expires",opts["--expires"],
              "--boot",opts["--boot"],"--app-start",opts["--app-start"],
              "--model",item["case"]["model"],"--stream",str(item["case"]["stream"]).lower()]
        wrapper="import os,signal;signal.signal(signal.SIGALRM,lambda *_:os._exit(124));signal.alarm(10);exec("+repr(REMOTE_PROGRAM)+")"
        pid,raw=run_process(wrapper,args,55,b"FR_TABLE_MAINT:")
        child=[child_observation(json.dumps(v).encode(),child_nonce) for v in raw]
        require([v["kind"] for v in child]==["start","http","terminal","done"])
        start=child[0]
        require(start["pid"]==pid and start["boot"]==opts["--boot"] and start["app_start"]==opts["--app-start"])
        for value in child:emit("child",index=index,record=value)
        require(survivors(child_nonce)==[])
        emit("child_exit",index=index,pid=pid,start=start["start"],child_nonce=child_nonce,exit_code=0,survivors=[])
        after=diagnostic(index)
        configuration_stable(before,after)
        require({k:v["live"]["next_reset_utc"] for k,v in before["admin"]["credit_groups"].items()}=={k:v["live"]["next_reset_utc"] for k,v in after["admin"]["credit_groups"].items()})
        require(process_identity(before)==process_identity(after) and before["server_command_sha256"]==after["server_command_sha256"])
        usage=child[2]["usage"]
        case=item["case"];pricing={case["model"]:SimpleNamespace(**case["pricing"])}
        debit=usage_cost(usage,case["model"],pricing)
        require(debit is not None and debit<=case["reserve_usd"])
        verify_debit(accounts(before),accounts(after),case["group"],debit)
        counter_check(before,after,case)
        entry=dict(index=index,usage=usage,debit_usd=debit,previous_sha256=previous,
                   before_sha256=hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest(),
                   after_sha256=hashlib.sha256(json.dumps(after,sort_keys=True).encode()).hexdigest(),
                   argv_sha256=hashlib.sha256(json.dumps(args,sort_keys=True).encode()).hexdigest())
        emit("accepted",**entry)
        previous=hashlib.sha256(json.dumps(entry,sort_keys=True).encode()).hexdigest()
        before=after
    emit("done",ok=True);signal.alarm(0)
"""

BATCH_PROGRAM = (
    "from __future__ import annotations\n"
    "REMOTE_PROGRAM="
    + repr(f.REMOTE_PROGRAM)
    + "\nSNAPSHOT_PROGRAM="
    + repr(h.SNAPSHOT_PROGRAM)
    + "\n"
    + _REMOTE_CORE.split("def main():", 1)[0]
    + _HELPERS
    + "\nh=SimpleNamespace(require=require,RefusalError=ValueError,HTTP_OK=200,accounts=ledger_accounts,process_identity=process_identity,response_usage=response_usage)\n"
    + "def main():"
    + _REMOTE_CORE.split("def main():", 1)[1]
    + "\nif __name__=='__main__':\n"
    + "    try:main()\n"
    + "    except Exception:\n"
    + "        try:emit('error',code='batch_failed')\n"
    + "        except Exception:pass\n"
    + "        sys.exit(1)\n"
)
BATCH_SHA = hashlib.sha256(BATCH_PROGRAM.encode()).hexdigest()


def packed(value: Any, *, max_bytes: int | None = None) -> str:
    if max_bytes is None:
        max_bytes = f.MAX_ARG_BYTES
    encoded = base64.b64encode(
        zlib.compress(json.dumps(value, sort_keys=True, separators=(",", ":")).encode(), 9)
    ).decode()
    h.require(len(encoded.encode()) <= max_bytes, "Batch public argv capacity exceeded")
    return encoded


def predecessor(policy: Json) -> Json:
    value = f.validate_operator_policy(policy)["predecessor"]
    h.require(isinstance(value, dict), "Continuation predecessor policy required")
    return value


def original_sha(packet: Json) -> str:
    return str(predecessor(f.packet_operator_policy(packet))["packet_sha256"])


def child_nonce(packet: Json, role: str) -> str:
    return hashlib.sha256(
        (original_sha(packet) + ":" + packet["supervisor_nonce"] + ":" + role).encode()
    ).hexdigest()[:32]


def source_binding(policy: Json) -> Json:
    expected = predecessor(policy)
    h.require(
        hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest() == expected["remote_sha256"],
        "Original child source drift",
    )
    h.require(
        hashlib.sha256(f.LOADER_PROGRAM.encode()).hexdigest() == expected["loader_sha256"],
        "Original loader source drift",
    )
    h.require(
        hashlib.sha256(BATCH_PROGRAM.encode()).hexdigest() == BATCH_SHA,
        "Batch program source drift",
    )
    plan = Path(expected["plan_path"])
    r.private_file(plan)
    h.require(h.file_hash(plan) == expected["plan_sha256"], "Approved batch plan drift")
    return {
        "plan_sha256": expected["plan_sha256"],
        "program_sha256": BATCH_SHA,
        "files": {
            str(p.relative_to(h.ROOT)): h.file_hash(p)
            for p in (Path(__file__), h.ROOT / "tests/unit/test_table_batch_completion.py")
        },
    }


def read(path: Path) -> Json:
    r.private_file(path)
    h.require(path.stat().st_size <= CONSOLE_BYTES, "Batch artifact capacity exceeded")
    return _json(path.read_bytes(), limit=CONSOLE_BYTES)


def hashed(path: Path) -> str:
    read(path)
    return str(h.file_hash(path))


def original(path: Path, policy: Json) -> Json:
    expected = predecessor(policy)
    h.require(path == Path(expected["directory"]), "Exact original directory required")
    result = f.policy_predecessor(policy)
    result["packet_sha256"] = expected["packet_sha256"]
    result["directory"] = path
    h.require(result["source_binding"] == f.source_binding(), "Original source boundary drift")
    return result


def history(path: Path, settings: Any, policy: Json) -> tuple[Json, str]:
    old = original(path, policy)
    expected = predecessor(policy)
    for name, operations in HISTORICAL_APPROVALS.items():
        approval = read(path / name)
        h.require(
            approval.get("approved") is True
            and approval.get("packet_sha256") == expected["packet_sha256"]
            and approval.get("operations") == operations,
            "Original split historical approval drift",
        )
    after, receipt = f.baseline(path, old, 1, settings.pricing)
    return after, receipt


def options(packet: Json) -> Json:
    cases = [
        {
            "index": i,
            "case": packet["cases"][i],
            "child_nonce": child_nonce(packet, "case:" + str(i)),
        }
        for i in INDEXES
    ]
    baseline = packed(packet["instance"], max_bytes=2 * f.MAX_ARG_BYTES)
    result = {
        "mode": "batch",
        "nonce": packet["supervisor_nonce"],
        "expires": str(packet["expires"]),
        "boot": packet["instance"]["boot_id"],
        "app-start": packet["instance"]["process_start_ticks"],
        "cases": packed(cases),
        "baseline-0": baseline[: f.MAX_ARG_BYTES],
        "baseline-1": baseline[f.MAX_ARG_BYTES :],
        "original-sha": original_sha(packet),
    }
    result["binding"] = h.digest({"--" + k: v for k, v in result.items()})
    return result


def payload(packet: Json) -> bytes:
    argv = ["-c"] + [
        str(part) for pair in options(packet).items() for part in ("--" + pair[0], pair[1])
    ]
    raw = json.dumps({"program": BATCH_PROGRAM, "argv": argv}, separators=(",", ":")).encode()
    h.require(
        len(raw) <= f.MAX_ENVELOPE_BYTES
        and len(argv) <= f.MAX_ARGV_ITEMS
        and all(len(v.encode()) <= f.MAX_ARG_BYTES for v in argv),
        "Batch envelope capacity exceeded",
    )
    encoded = base64.b64encode(zlib.compress(raw, 9))
    h.require(len(encoded) <= f.MAX_PAYLOAD_BYTES, "Batch transfer capacity exceeded")
    return (
        b"\n".join(encoded[i : i + f.FRAME_BYTES] for i in range(0, len(encoded), f.FRAME_BYTES))
        + b"\n.\n"
    )


def command(packet: Json) -> str:
    n = packet["supervisor_nonce"]
    h.require(
        isinstance(n, str)
        and len(n) == f.NONCE_HEX_LENGTH
        and all(c in "0123456789abcdef" for c in n),
        "Invalid batch launcher nonce",
    )
    encoded = base64.b64encode(zlib.compress(f.LOADER_PROGRAM.encode(), 9)).decode()
    code = "exec(__import__('zlib').decompress(__import__('base64').b64decode('" + encoded + "')))"
    result = 'python -c "' + code + '" --nonce ' + n + " --source-sha256 " + BATCH_SHA
    h.require(
        len(result.encode()) < f.MAX_COMMAND_BYTES
        and len(quote_plus(result).encode()) < f.MAX_COMMAND_BYTES,
        "Batch launcher capacity exceeded",
    )
    return str(result)


def check(
    packet: Json, path: Path, operation: str | None = None, approval: Path | None = None
) -> None:
    f.directory(path)
    h.require(
        read(path / "prepared.json")
        == {k: v for k, v in packet.items() if k not in {"packet_sha256", "directory"}}
        and packet["packet_sha256"] == hashed(path / "prepared.json")
        and packet["directory"] == path,
        "Caller packet differs from saved approved packet",
    )
    h.require(
        packet["schema"] == "g1-remaining-batch-v1"
        and packet["original_sha256"] == original_sha(packet),
        "Batch continuation schema/original mismatch",
    )
    h.require(
        all(
            type(packet[k]) in (int, float) and math.isfinite(packet[k])
            for k in ("created", "expires", "not_before")
        )
        and type(packet["pre_retire_snapshot"]) is bool
        and packet["operations"] == ["batch:1-3", "restart", "retire"],
        "Continuation types/operations drift",
    )
    for key in ("run_id", "supervisor_nonce"):
        value = packet[key]
        h.require(
            isinstance(value, str)
            and len(value) == f.NONCE_HEX_LENGTH
            and all(c in "0123456789abcdef" for c in value),
            "Continuation ID/nonce malformed",
        )
    h.require(packet["not_before"] <= packet["created"], "Continuation predates known backoff")
    h.require(
        packet["expires"] - packet["created"] == WINDOW_SECONDS
        and packet["created"] <= time.time() < packet["expires"],
        "Explicit continuation window expired",
    )
    h.require(
        packet["source_binding"] == f.source_binding()
        and packet["batch_source_binding"] == source_binding(f.packet_operator_policy(packet)),
        "Batch source binding drift",
    )
    old = original(Path(packet["original_directory"]), f.packet_operator_policy(packet))
    changed = {
        "schema",
        "created",
        "expires",
        "instance",
        "run_id",
        "directory",
        "packet_sha256",
        "operator_policy",
        "operator_policy_sha256",
    }
    h.require(
        all(packet.get(k) == v for k, v in old.items() if k not in changed)
        and packet["original_run_id"] == old["run_id"],
        "Original target/slots/configuration changed",
    )
    h.require(packet["run_id"] != old["run_id"], "Original authorization reused")
    h.require(
        packet["argv_manifest"] == argv_manifest(packet)
        and packet["payload_sha256"] == hashlib.sha256(payload(packet)).hexdigest(),
        "Exact batch argv/payload drift",
    )
    session_ledger(path, packet)
    h.require(
        packet["allocation"]
        == {
            "reserved_usd": sum(x["reserve_usd"] for x in packet["cases"]),
            "limit_usd": f.packet_operator_policy(packet)["limit_usd"],
            "historical_unknown_usd": f.packet_operator_policy(packet)["historical_unknown_usd"],
        },
        "Batch allocation reset or drift",
    )
    h.require(
        len(
            set(
                [packet["supervisor_nonce"]]
                + [
                    child_nonce(packet, x)
                    for x in [
                        "case:1",
                        "case:2",
                        "case:3",
                        "snapshot:0",
                        "snapshot:1",
                        "snapshot:2",
                        "snapshot:3",
                    ]
                ]
            )
        )
        == NONCE_COUNT,
        "Process nonce collision",
    )
    f.cycle_guard(packet["instance"], packet["expires"])
    if operation is not None:
        assert approval is not None
        value = read(approval)
        h.require(
            value.get("verdict") == "approved"
            and isinstance(value.get("independent_reviewer"), str)
            and bool(value["independent_reviewer"].strip())
            and value.get("packet_sha256") == hashed(path / "prepared.json")
            and value.get("operations") == ["batch:1-3", "restart", "retire"],
            "Exact continuation approval required",
        )


# Remaining host collector/lifecycle functions are defined below.


def _json(raw: bytes, *, limit: int = PIPE_BYTES) -> Json:
    h.require(len(raw) <= limit, "Batch record capacity exceeded")

    def pairs(items: list[tuple[str, Any]]) -> Json:
        value: Json = {}
        for key, item in items:
            h.require(key not in value, "Duplicate batch JSON key")
            value[key] = item
        return value

    def constant(_name: str) -> Any:
        raise h.RefusalError("Nonfinite batch JSON constant")

    try:
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except (ValueError, UnicodeError):
        raise h.RefusalError("Invalid bounded batch JSON") from None
    h.require(isinstance(value, dict), "Batch record object required")
    return dict(value)


def observation(raw: bytes, packet: Json) -> Json:
    value = _json(raw)
    keys = {
        "start": {"pid", "start", "boot", "app_start", "utc"},
        "snapshot": {"phase", "snapshot", "pid", "diagnostic_nonce", "exited"},
        "child": {"index", "record"},
        "child_exit": {"index", "pid", "start", "child_nonce", "exit_code", "survivors"},
        "accepted": {
            "index",
            "usage",
            "debit_usd",
            "before_sha256",
            "after_sha256",
            "previous_sha256",
            "argv_sha256",
        },
        "done": {"ok"},
        "error": {"code"},
    }
    kind = value.get("kind")
    h.require(
        isinstance(kind, str)
        and kind in keys
        and set(value) == keys[kind] | {"kind", "nonce", "binding"},
        "Batch record schema mismatch",
    )
    h.require(
        value["nonce"] == packet["supervisor_nonce"]
        and value["binding"] == options(packet)["binding"],
        "Batch record nonce/manifest mismatch",
    )
    if kind == "start":
        h.require(
            type(value["pid"]) is int
            and value["pid"] > 1
            and isinstance(value["start"], str)
            and value["start"].isdigit()
            and type(value["utc"]) in (int, float)
            and math.isfinite(value["utc"])
            and value["boot"] == packet["instance"]["boot_id"]
            and value["app_start"] == packet["instance"]["process_start_ticks"],
            "Batch supervisor identity mismatch",
        )
    elif kind == "snapshot":
        phase = value["phase"]
        h.require(
            type(phase) is int
            and 0 <= phase <= INDEXES[-1]
            and value["diagnostic_nonce"] == child_nonce(packet, "snapshot:" + str(phase))
            and type(value["pid"]) is int
            and value["pid"] > 1
            and value["exited"] is True
            and isinstance(value["snapshot"], dict),
            "Batch diagnostic identity mismatch",
        )
        f.accounts(value["snapshot"])
        h.require(
            set(value["snapshot"]) == set(packet["instance"])
            and value["snapshot"]["ready"] is True,
            "Batch diagnostic schema/readiness drift",
        )
        f.cycle_guard(value["snapshot"], packet["expires"])
    elif kind in ("child", "child_exit", "accepted"):
        index = value["index"]
        h.require(type(index) is int and index in INDEXES, "Batch original index mismatch")
        expected_nonce = child_nonce(packet, "case:" + str(index))
        if kind == "child":
            h.require(isinstance(value["record"], dict), "Child record required")
            h.require(
                f.observation(json.dumps(value["record"]).encode(), expected_nonce)
                == value["record"],
                "Child usage not canonical/redacted",
            )
        elif kind == "child_exit":
            h.require(
                type(value["pid"]) is int
                and value["pid"] > 1
                and isinstance(value["start"], str)
                and value["start"].isdigit()
                and value["child_nonce"] == expected_nonce
                and type(value["exit_code"]) is int
                and value["exit_code"] == 0
                and value["survivors"] == [],
                "Trusted child wait/nonce proof missing",
            )
        else:
            h.require(
                h.response_usage({"status": "completed", "usage": value["usage"]})
                == value["usage"],
                "Accepted usage not canonical/redacted",
            )
            h.require(
                type(value["debit_usd"]) in (int, float)
                and math.isfinite(value["debit_usd"])
                and value["debit_usd"] >= 0,
                "Bounded estimated debit required",
            )
    elif kind == "done":
        h.require(value["ok"] is True, "Batch completion unsuccessful")
    else:
        h.require(value["code"] == "batch_failed", "Unredacted batch error")
    return value


def record_order() -> list[tuple[str, int | None]]:
    expected: list[tuple[str, int | None]] = [("start", None), ("snapshot", 0)]
    for index in INDEXES:
        expected += [("child", index)] * 4 + [
            ("child_exit", index),
            ("snapshot", index),
            ("accepted", index),
        ]
    return [*expected, ("done", None)]


def record_position(value: Json, position: int) -> None:
    expected = record_order()
    h.require(position < len(expected), "Unexpected batch record tail")
    kind, number = expected[position]
    h.require(
        value["kind"] == kind
        and (number is None or value.get("index", value.get("phase")) == number),
        "Batch record order mismatch",
    )
    if kind == "child":
        h.require(
            value["record"]["kind"] == ["start", "http", "terminal", "done"][(position - 2) % 7],
            "Child record order mismatch",
        )


def validate_records(values: list[Json], packet: Json) -> Json:
    h.require(len(values) == RECORD_COUNT, "Batch incomplete record chain")
    for position, value in enumerate(values):
        observation(json.dumps(value).encode(), packet)
        record_position(value, position)
    before = values[1]["snapshot"]
    snapshot_stable(packet["instance"], before)
    previous = h.digest(before)
    for position, index in enumerate(INDEXES):
        offset = 2 + position * 7
        child = [values[offset + n]["record"] for n in range(4)]
        h.require(
            [v["kind"] for v in child] == ["start", "http", "terminal", "done"],
            "Child incomplete protocol",
        )
        exited, after, accepted = (
            values[offset + 4],
            values[offset + 5]["snapshot"],
            values[offset + 6],
        )
        h.require(
            exited["pid"] == child[0]["pid"]
            and exited["start"] == child[0]["start"]
            and child[0]["boot"] == packet["instance"]["boot_id"]
            and child[0]["app_start"] == packet["instance"]["process_start_ticks"],
            "Child process binding drift",
        )
        f.configuration_stable(before, after)
        reset_stable(before, after)
        h.require(
            h.process_identity(before) == h.process_identity(after)
            and before["server_command_sha256"] == after["server_command_sha256"],
            "Application changed in batch",
        )
        case = packet["cases"][index]
        debit = f.usage_cost(
            child[2]["usage"], case["model"], {case["model"]: SimpleNamespace(**case["pricing"])}
        )
        h.require(
            debit is not None
            and 0 <= debit <= case["reserve_usd"]
            and accepted["usage"] == child[2]["usage"]
            and accepted["debit_usd"] == debit,
            "Batch settlement estimate mismatch",
        )
        assert debit is not None
        h.verify_debit(f.accounts(before), f.accounts(after), case["group"], debit)
        f.counter_check(before, after, case)
        h.require(
            accepted["before_sha256"] == h.digest(before)
            and accepted["after_sha256"] == h.digest(after)
            and accepted["previous_sha256"] == previous
            and accepted["argv_sha256"] == h.digest(child_argv(packet, index)),
            "Accepted-case predecessor/argv mismatch",
        )
        previous = h.digest(
            {k: v for k, v in accepted.items() if k not in {"kind", "nonce", "binding"}}
        )
        before = after
    return dict(before)


def exec_arguments(packet: Json) -> list[str]:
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
        command(packet),
    ]


def collect(packet: Json, path: Path) -> list[Json]:  # noqa: PLR0912, PLR0915
    """Fixed batch transport only. Natural closure and records are distinct."""
    frames = payload(packet)
    master, slave = pty.openpty()
    try:
        process = subprocess.Popen(
            exec_arguments(packet), stdin=slave, stdout=slave, stderr=slave, start_new_session=True
        )
    except OSError:
        os.close(master)
        raise h.RefusalError("Batch CLI launch failed") from None
    finally:
        os.close(slave)
    end = time.monotonic() + COLLECT_SECONDS
    pending, total, offset = bytearray(), 0, 0
    records: list[Json] = []
    ready = False
    transfer_end = end
    transfer_start: float | None = None
    sent = time.time()
    try:
        os.set_blocking(master, False)
        while time.monotonic() < end:
            sending = ready and offset < len(frames)
            cbreak = sending and not (termios.tcgetattr(master)[3] & termios.ICANON)
            if sending:
                h.require(time.monotonic() < transfer_end, "Batch stdin deadline")
            readable, writable, _ = select.select([master], [master] if cbreak else [], [], 0.2)
            if readable:
                try:
                    chunk = os.read(master, 4096)
                except BlockingIOError:
                    continue
                except OSError as error:
                    h.require(error.errno == errno.EIO, "Batch PTY read failed")
                    break
                if not chunk:
                    break
                total += len(chunk)
                h.require(total <= CONSOLE_BYTES, "Batch console capacity exceeded")
                pending.extend(chunk)
                while b"\r" in pending or b"\n" in pending:
                    index = min(i for i in (pending.find(b"\r"), pending.find(b"\n")) if i >= 0)
                    line, rest = bytes(pending[:index]), pending[index + 1 :]
                    pending[:] = rest
                    if f.PREFIX in line:
                        h.require(
                            not ready and not records and offset == 0 and line.count(f.PREFIX) == 1,
                            "Duplicate/late loader",
                        )
                        loader = _json(line.split(f.PREFIX, 1)[1])
                        h.require(
                            loader
                            == {
                                "kind": "loader",
                                "nonce": packet["supervisor_nonce"],
                                "source_sha256": BATCH_SHA,
                                "ready": True,
                            },
                            "Batch loader binding mismatch",
                        )
                        h.create(path / "batch-loader.json", loader)
                        ready = True
                        transfer_end = min(end, time.monotonic() + f.TRANSFER_SECONDS)
                    elif PREFIX in line:
                        h.require(
                            ready
                            and offset == len(frames)
                            and line.count(PREFIX) == 1
                            and (not records or records[-1]["kind"] != "done"),
                            "Batch record before transfer/after done",
                        )
                        value = observation(line.split(PREFIX, 1)[1], packet)
                        record_position(value, len(records))
                        h.create(path / ("batch-record-" + str(len(records)) + ".json"), value)
                        records.append(value)
                        h.require(value["kind"] != "error", "Supervisor failed; details withheld")
            if writable:
                h.require(time.monotonic() < transfer_end, "Batch stdin transfer exhausted")
                if transfer_start is None:
                    transfer_start = time.time()
                try:
                    count = os.write(master, frames[offset : offset + f.FRAME_BYTES])
                except BlockingIOError:
                    continue
                h.require(
                    0 < count <= min(f.FRAME_BYTES, len(frames) - offset),
                    "Batch stdin write failed",
                )
                offset += count
                if offset == len(frames):
                    h.create(
                        path / "batch-transfer.json",
                        {
                            "nonce": packet["supervisor_nonce"],
                            "program_sha256": BATCH_SHA,
                            "payload_sha256": hashlib.sha256(frames).hexdigest(),
                            "bytes_sent": offset,
                            "ready_sha256": hashed(path / "batch-loader.json"),
                            "started": transfer_start,
                            "completed": time.time(),
                        },
                    )
        else:
            raise h.RefusalError("Batch collector deadline")
        h.require(
            ready and offset == len(frames) and PREFIX not in pending and f.PREFIX not in pending,
            "Batch transport incomplete",
        )
        remaining = end - time.monotonic()
        h.require(remaining > 0, "Batch natural closure deadline")
        try:
            code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            raise h.RefusalError("Batch natural CLI closure uncertain") from None
        h.require(code == 0 and time.monotonic() < end, "Batch natural CLI exit zero required")
        validate_records(records, packet)
        h.create(
            path / "batch-cli-closed.json",
            {
                "nonce": packet["supervisor_nonce"],
                "packet_sha256": packet["packet_sha256"],
                "exit_code": 0,
                "natural": True,
                "done_sha256": hashed(path / ("batch-record-" + str(len(records) - 1) + ".json")),
                "started": sent,
                "completed": time.time(),
                "records": len(records),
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


def _history_files(path: Path) -> Json:
    approvals = {name: hashed(path / name) for name in HISTORICAL_APPROVALS}
    return approvals | {
        p.name: hashed(p)
        for p in sorted(path.iterdir())
        if p.suffix == ".json"
        and (
            p.name.startswith(("case-0-", "calibration-"))
            or p.name
            in {
                "prepared.json",
                "fence-consumed.json",
                "fence-passed.json",
                "stopped-case-1-preflight.json",
            }
        )
    }


def _session(packet: Json | None, path: Path, phase: str, policy: Json | None = None) -> None:
    f.directory(path)
    policy = (
        f.packet_operator_policy(packet)
        if packet is not None
        else f.validate_operator_policy(policy)
    )
    used = session_ledger(path, packet, policy)
    phases = ["prepare", "batch", "supervisor-probe", "quiet", "replacement", "pre-retire"]
    h.require(
        len(used) < MAX_SESSIONS
        and phase == phases[len(used)]
        and (phase != "pre-retire" or (packet is not None and packet["pre_retire_snapshot"])),
        "Control session budget exhausted/drift",
    )
    h.create(
        path / ("exec-" + str(len(used)) + "-consumed.json"),
        {
            "phase": phase,
            "original_sha256": predecessor(policy)["packet_sha256"],
            "continuation_sha256": packet["packet_sha256"] if packet else None,
            "source_binding": source_binding(policy),
            "created": time.time(),
            "previous_sha256": hashed(path / ("exec-" + str(len(used) - 1) + "-consumed.json"))
            if used
            else None,
        },
    )


def _context(packet: Json, budget: Any) -> tuple[Any, Json, Any]:
    h.require(packet["source_binding"] == f.source_binding(), "Frozen runtime/helper drift")
    f.validate_manifest(packet["runtime_manifest"])
    azure = AllRevisionsAzure(
        packet["subscription"], packet["resource_group"], packet["app"], budget
    )
    app = f.raw(azure, packet["app_id"])
    h.require(f.immutable(app) == packet["immutable"], "Immutable app configuration drift")
    values, pins = h.resolve(azure, app)
    h.require(pins == packet["pins"], "Pinned secret/environment drift")
    settings = h.settings_from(values)
    h.validate_modes(app, settings)
    h.require(
        settings.retry_attempts == 0
        and h.cases_for(settings, list(settings.models)) == packet["cases"],
        "Fixed model/pricing/retry drift",
    )
    h.require(
        packet["body_hashes"]
        == [h.digest(h.body_for(c["model"], c["stream"])) for c in packet["cases"]],
        "Original case body drift",
    )
    return azure, app, settings


def _fence(azure: Any, packet: Json) -> Json:
    app = f.raw(azure, packet["app_id"])
    h.require(
        app["properties"]["configuration"]["ingress"]["ipSecurityRestrictions"] == f.DENY,
        "Exact DENY required",
    )
    public = asyncio.run(
        f.public_status("https://" + app["properties"]["configuration"]["ingress"]["fqdn"])
    )
    h.require(public["status"] == h.HTTP_DENIED, "Public fence not corroborated")
    return {"arm_sha256": h.digest(h.projection(app)), "public": public}


def _snapshot(  # noqa: PLR0913, PLR0917 -- Fixed shared-budget snapshot boundary.
    azure: Any,
    app: Json,
    packet: Json | None,
    path: Path,
    phase: str,
    budget: Any,
    policy: Json | None = None,
) -> Json:
    _session(packet, path, phase, policy)
    if budget.active_call:
        return dict(f.paced_exec(h.local_snapshot, azure, app, packet=packet))
    return dict(budget.call(f.paced_exec, h.local_snapshot, azure, app, packet=packet, limit=98))


def prepare(
    original_dir: Path, path: Path, *, operator_policy: Path, pre_retire_snapshot: bool = False
) -> Json:
    f.directory(path)
    policy = f.load_operator_policy(operator_policy)
    old = original(original_dir, policy)
    h.require(
        not (path / "prepared.json").exists() and not list(path.glob("exec-*-consumed.json")),
        "Fresh unconsumed preparation required",
    )
    stopped = read(original_dir / "stopped-case-1-preflight.json")
    h.require(
        stopped["case1_dispatched"] is False
        and stopped["consumed_case_indices"] == [0]
        and stopped["historical_unknown_usd_retained"] == policy["historical_unknown_usd"]
        and stopped["aggregate_new_limit_usd"] == policy["limit_usd"],
        "Stopped history/allocation mismatch",
    )
    backoff = datetime.fromisoformat(stopped["backoff_until_utc"])
    h.require(
        backoff.tzinfo is not None and time.time() >= backoff.timestamp(),
        "Known exec backoff remains active",
    )
    budget = r.Budget()
    azure, app, settings = budget.call(_context, old, budget, limit=128)
    before, receipt = history(original_dir, settings, policy)
    fence = budget.call(_fence, azure, old, limit=88)
    current = _snapshot(azure, app, None, path, "prepare", budget, policy)
    snapshot_stable(before, current)
    h.verify_environment(current, h.resolve(azure, app)[0])
    created = time.time()
    packet = {
        k: copy.deepcopy(v)
        for k, v in old.items()
        if k
        not in {
            "directory",
            "packet_sha256",
            "created",
            "expires",
            "instance",
            "schema",
            "operator_policy",
            "operator_policy_sha256",
        }
    }
    packet.update(
        {
            "schema": "g1-remaining-batch-v1",
            "original_directory": str(original_dir),
            "original_sha256": predecessor(policy)["packet_sha256"],
            "operator_policy": policy,
            "operator_policy_sha256": h.digest(policy),
            "original_run_id": old["run_id"],
            "run_id": uuid.uuid4().hex,
            "created": created,
            "expires": created + WINDOW_SECONDS,
            "not_before": backoff.timestamp(),
            "instance": current,
            "supervisor_nonce": uuid.uuid4().hex,
            "case0_receipt_sha256": receipt,
            "history_files": _history_files(original_dir),
            "batch_source_binding": source_binding(policy),
            "allocation": {
                "reserved_usd": old["reserved_usd"],
                "limit_usd": old["limit_usd"],
                "historical_unknown_usd": old["historical_unknown_usd"],
            },
            "prepare_session_sha256": hashed(path / "exec-0-consumed.json"),
            "fence": fence,
            "pre_retire_snapshot": pre_retire_snapshot,
            "operations": ["batch:1-3", "restart", "retire"],
        }
    )
    f.cycle_guard(current, packet["expires"])
    packet["argv_manifest"] = argv_manifest(packet)
    command(packet)
    frames = payload(packet)
    packet["payload_sha256"] = hashlib.sha256(frames).hexdigest()
    h.create(path / "prepared.json", packet)
    packet["packet_sha256"] = hashed(path / "prepared.json")
    packet["directory"] = path
    return packet


def child_argv(packet: Json, index: int) -> list[str]:
    case = packet["cases"][index]
    return [
        "--mode",
        "case",
        "--nonce",
        child_nonce(packet, "case:" + str(index)),
        "--expires",
        str(packet["expires"]),
        "--boot",
        packet["instance"]["boot_id"],
        "--app-start",
        packet["instance"]["process_start_ticks"],
        "--model",
        case["model"],
        "--stream",
        str(case["stream"]).lower(),
    ]


def reset_stable(before: Json, after: Json) -> None:
    h.require(
        {k: v["live"]["next_reset_utc"] for k, v in before["admin"]["credit_groups"].items()}
        == {k: v["live"]["next_reset_utc"] for k, v in after["admin"]["credit_groups"].items()},
        "Canonical reset boundary drift",
    )


def snapshot_stable(before: Json, after: Json, *, identity: bool = True) -> None:
    f.stable(before, after, identity=identity)
    reset_stable(before, after)
    if identity:
        h.require(
            before["request_counters"] == after["request_counters"],
            "Same-lifetime request counters drift",
        )
    else:
        h.require(
            h.process_identity(before) != h.process_identity(after)
            and before["generation"] != after["generation"],
            "Counter reset requires proven replacement",
        )
        zero_counters(after)
    h.require(
        before["server_command_sha256"] == after["server_command_sha256"]
        and after["ready"] is True,
        "Server command/counters/readiness drift",
    )


def zero_counters(snapshot: Json) -> None:
    counters = snapshot["request_counters"]
    h.require(isinstance(counters, list), "Current-lifetime counter list required")
    for line in counters:
        h.require(
            isinstance(line, str) and line.startswith("foundry_router_requests_total{"),
            "Malformed current-lifetime counter",
        )
        parts = line.rsplit(" ", 1)
        h.require(
            len(parts) == COUNTER_PARTS and float(parts[1]) == 0,
            "Replacement already served an unexplained request",
        )


def load(path: Path) -> Json:
    packet = read(path / "prepared.json")
    packet["packet_sha256"] = hashed(path / "prepared.json")
    packet["directory"] = path
    return packet


def _history_check(packet: Json) -> None:
    path = Path(packet["original_directory"])
    h.require(_history_files(path) == packet["history_files"], "Immutable original history drift")
    h.require(
        packet["history_files"]["case-0-passed.json"]
        == packet["case0_receipt_sha256"]
        == predecessor(f.packet_operator_policy(packet))["case0_receipt_sha256"],
        "Exact accepted case0 required",
    )
    # Old standard receipts are never synthesized for the batch-owned slots.
    for index in INDEXES:
        h.require(
            not any(
                (path / ("case-" + str(index) + "-" + suffix + ".json")).exists()
                for suffix in ("passed", "loader", "transfer", "cli-closed", "exit-verified")
            ),
            "Unexpected original remaining-slot receipts",
        )


def session_ledger(path: Path, packet: Json | None, policy: Json | None = None) -> list[Json]:
    policy = (
        f.packet_operator_policy(packet)
        if packet is not None
        else f.validate_operator_policy(policy)
    )
    names = sorted(path.glob("exec-*-consumed.json"))
    h.require(
        len(names) <= MAX_SESSIONS
        and [p.name for p in names]
        == ["exec-" + str(i) + "-consumed.json" for i in range(len(names))],
        "Control session sequence drift",
    )
    phases = ["prepare", "batch", "supervisor-probe", "quiet", "replacement", "pre-retire"]
    result: list[Json] = []
    previous = None
    for index, name in enumerate(names):
        value = read(name)
        h.require(
            set(value)
            == {
                "phase",
                "original_sha256",
                "continuation_sha256",
                "source_binding",
                "created",
                "previous_sha256",
            }
            and value["phase"] == phases[index]
            and value["original_sha256"] == predecessor(policy)["packet_sha256"]
            and value["source_binding"] == source_binding(policy)
            and value["previous_sha256"] == previous
            and type(value["created"]) in (int, float)
            and math.isfinite(value["created"]),
            "Immutable control session ledger drift",
        )
        expected = packet["packet_sha256"] if packet and index else None
        h.require(value["continuation_sha256"] == expected, "Control session continuation drift")
        if index and packet:
            h.require(
                packet["created"] <= value["created"] < packet["expires"],
                "Control session outside approved window",
            )
        previous = hashed(name)
        result.append(value)
    if packet:
        h.require(
            bool(result)
            and hashed(names[0]) == packet["prepare_session_sha256"]
            and result[0]["created"] <= packet["created"],
            "Preparation session hash/time drift",
        )
    return result


def consume_slots(packet: Json, path: Path) -> None:
    original_path = Path(packet["original_directory"])
    old = original(original_path, f.packet_operator_policy(packet))
    h.require(
        not (path / "apply-consumed.json").exists(), "Batch invocation already consumed; no replay"
    )
    for index in INDEXES:
        h.require(
            not (original_path / ("case-" + str(index) + "-consumed.json")).exists(),
            "Original slot already consumed; no replay",
        )
    guard = {
        **f.run_binding(packet),
        "original_sha256": original_sha(packet),
        "original_run_id": old["run_id"],
        "ownership": "remaining-case-batch",
        "supervisor_nonce": packet["supervisor_nonce"],
        "case0_receipt_sha256": packet["case0_receipt_sha256"],
        "payload_sha256": packet["payload_sha256"],
    }
    h.create(path / "apply-consumed.json", guard)
    invocation = hashed(path / "apply-consumed.json")
    for index in INDEXES:
        h.create(
            original_path / ("case-" + str(index) + "-consumed.json"),
            {
                **f.case_binding(old, index),
                "reserve_usd": old["cases"][index]["reserve_usd"],
                "ownership": "remaining-case-batch",
                "continuation_sha256": packet["packet_sha256"],
                "invocation_sha256": invocation,
                "supervisor_nonce": packet["supervisor_nonce"],
                "case0_receipt_sha256": packet["case0_receipt_sha256"],
            },
        )
    verify_slots(packet, path)


def verify_slots(packet: Json, path: Path) -> Json:
    original_path = Path(packet["original_directory"])
    old = original(original_path, f.packet_operator_policy(packet))
    guard = read(path / "apply-consumed.json")
    h.require(
        guard
        == {
            **f.run_binding(packet),
            "original_sha256": original_sha(packet),
            "original_run_id": old["run_id"],
            "ownership": "remaining-case-batch",
            "supervisor_nonce": packet["supervisor_nonce"],
            "case0_receipt_sha256": packet["case0_receipt_sha256"],
            "payload_sha256": packet["payload_sha256"],
        },
        "Batch invocation guard drift",
    )
    invocation = hashed(path / "apply-consumed.json")
    result = {}
    for index in INDEXES:
        name = "case-" + str(index) + "-consumed.json"
        h.require(
            read(original_path / name)
            == {
                **f.case_binding(old, index),
                "reserve_usd": old["cases"][index]["reserve_usd"],
                "ownership": "remaining-case-batch",
                "continuation_sha256": packet["packet_sha256"],
                "invocation_sha256": invocation,
                "supervisor_nonce": packet["supervisor_nonce"],
                "case0_receipt_sha256": packet["case0_receipt_sha256"],
            },
            "Original batch-owned slot guard drift",
        )
        result[name] = hashed(original_path / name)
    return result


def batch_receipt(packet: Json, path: Path) -> Json:
    records = [read(path / ("batch-record-" + str(i) + ".json")) for i in range(RECORD_COUNT)]
    h.require(
        len(list(path.glob("batch-record-*.json"))) == RECORD_COUNT, "Unexpected batch record tail"
    )
    final = validate_records(records, packet)
    loader = read(path / "batch-loader.json")
    h.require(
        loader
        == {
            "kind": "loader",
            "nonce": packet["supervisor_nonce"],
            "source_sha256": BATCH_SHA,
            "ready": True,
        },
        "Batch loader receipt mismatch",
    )
    transfer = read(path / "batch-transfer.json")
    frames = payload(packet)
    h.require(
        set(transfer)
        == {
            "nonce",
            "program_sha256",
            "payload_sha256",
            "bytes_sent",
            "ready_sha256",
            "started",
            "completed",
        }
        and transfer["nonce"] == packet["supervisor_nonce"]
        and transfer["program_sha256"] == BATCH_SHA
        and transfer["payload_sha256"]
        == packet["payload_sha256"]
        == hashlib.sha256(frames).hexdigest()
        and transfer["bytes_sent"] == len(frames)
        and transfer["ready_sha256"] == hashed(path / "batch-loader.json"),
        "Batch transfer receipt mismatch",
    )
    closed = read(path / "batch-cli-closed.json")
    h.require(
        set(closed)
        == {
            "nonce",
            "packet_sha256",
            "exit_code",
            "natural",
            "done_sha256",
            "started",
            "completed",
            "records",
        }
        and closed["nonce"] == packet["supervisor_nonce"]
        and closed["packet_sha256"] == packet["packet_sha256"]
        and type(closed["exit_code"]) is int
        and closed["exit_code"] == 0
        and closed["natural"] is True
        and closed["records"] == RECORD_COUNT
        and closed["done_sha256"] == hashed(path / "batch-record-23.json"),
        "Actual outer CLI closure missing/drift",
    )
    times = [closed["started"], transfer["started"], transfer["completed"], closed["completed"]]
    h.require(
        all(type(t) in (int, float) and math.isfinite(t) for t in times)
        and packet["created"] <= times[0] <= times[1] <= times[2] <= times[3] < packet["expires"]
        and times[2] - times[1] <= f.TRANSFER_SECONDS
        and times[3] - times[0] <= COLLECT_SECONDS
        and times[0] - f.CLOCK_SKEW_SECONDS <= records[0]["utc"] <= times[3] + f.CLOCK_SKEW_SECONDS,
        "Batch transport clock/deadline mismatch",
    )
    return {
        **f.run_binding(packet),
        "original_sha256": original_sha(packet),
        "case0_receipt_sha256": packet["case0_receipt_sha256"],
        "slot_guards": verify_slots(packet, path),
        "final": final,
        "artifacts": {
            p.name: hashed(p)
            for p in sorted(path.glob("batch-*.json"))
            if p.name != "batch-passed.json"
        },
        "accepted_indexes": INDEXES,
        "child_exit_witness": "trusted-supervisor-waitpid-and-nonce",
        "control_witness": "one-natural-outer-cli-closure",
    }


def verify_probe(packet: Json, path: Path) -> Json:
    start = read(path / "batch-record-0.json")
    records = f.observed_records(path, "supervisor-exit", ("start", "probe", "done"))
    h.require(
        records[0]["nonce"] != start["nonce"]
        and records[0]["boot"] == start["boot"]
        and records[0]["app_start"] == start["app_start"],
        "Independent supervisor probe identity drift",
    )
    extra = {
        "target-pid": start["pid"],
        "target-start": start["start"],
        "target-boot": start["boot"],
        "target-nonce": start["nonce"],
    }
    f.transport_receipt(
        path,
        packet,
        "supervisor-exit",
        f.remote_options(packet, records[0]["nonce"], "probe", extra),
    )
    return {
        "scope": "independent-supervisor-exit",
        "target": extra,
        "batch_start_sha256": hashed(path / "batch-record-0.json"),
        "artifacts": {
            "supervisor-exit-" + k + ".json": hashed(path / ("supervisor-exit-" + k + ".json"))
            for k in ("loader", "transfer", "start", "probe", "done", "cli-closed")
        },
    }


def _effect(packet: Json, path: Path, approval: Path) -> None:
    check(packet, path, "apply", approval)
    _history_check(packet)
    verify_slots(packet, path)
    session_ledger(path, packet)
    h.require(
        time.time() + r.CLEANUP_SECONDS < packet["expires"], "Continuation effect window exhausted"
    )


def restart(  # noqa: PLR0913, PLR0917 -- Fixed one-use lifecycle boundary.
    azure: Any, packet: Json, path: Path, approval: Path, final: Json, budget: Any
) -> Json:
    _effect(packet, path, approval)
    budget.call(_context, packet, budget, limit=128)
    fence = budget.call(_fence, azure, packet, limit=88)
    original_path = Path(packet["original_directory"])
    guard = {
        **f.run_binding(packet),
        "ownership": "remaining-case-batch",
        "final_batch_sha256": hashed(path / "batch-passed.json"),
        "quiet_sha256": hashed(path / "quiet-passed.json"),
    }
    h.create(original_path / "restart-consumed.json", guard)
    _effect(packet, path, approval)

    def replace() -> Json:
        azure.app_command(["revision", "restart", "--revision", final["revision"]])
        end = time.monotonic() + 180
        while time.monotonic() < end:
            workers = azure.writers(allow_none=True)
            containers = workers[0].get("properties", {}).get("containers", []) if workers else []
            if (
                len(workers) == 1
                and len(containers) == 1
                and containers[0].get("ready") is True
                and containers[0].get("started") is True
            ):
                generation = h.generation(workers[0])
                if (
                    generation[:2] != final["generation"][:2]
                    or generation[2] > final["generation"][2]
                ):
                    current_app = f.raw(azure, packet["app_id"])
                    successor = _snapshot(azure, current_app, packet, path, "replacement", budget)
                    h.require(
                        time.monotonic() < end
                        and successor["generation"] == generation
                        and successor["revision"] == final["revision"]
                        and h.process_identity(successor) != h.process_identity(final),
                        "Actual replacement process/generation missing",
                    )
                    snapshot_stable(final, successor, identity=False)
                    return successor
            time.sleep(1)
        raise h.RefusalError("ARM replacement deadline; no snapshot retry")

    successor = budget.call(replace, limit=248)
    budget.call(_context, packet, budget, limit=128)
    fence_after = budget.call(_fence, azure, packet, limit=88)
    receipt = {
        **f.run_binding(packet),
        "original_restart_guard_sha256": hashed(original_path / "restart-consumed.json"),
        "before": final,
        "after": successor,
        "fence_before": fence,
        "fence_after": fence_after,
        "finance": f.accounts(successor),
        "scope": "batch-continuation-actual-restart-persistence",
    }
    h.create(path / "restart-passed.json", receipt)
    return dict(successor)


def retire(  # noqa: PLR0913, PLR0917 -- Fixed one-use lifecycle boundary.
    azure: Any, packet: Json, path: Path, approval: Path, successor: Json, budget: Any
) -> Json:
    _effect(packet, path, approval)
    _azure, app, _settings = budget.call(_context, packet, budget, limit=128)
    budget.call(_fence, azure, packet, limit=88)
    if packet["pre_retire_snapshot"]:
        snapshot_stable(successor, _snapshot(azure, app, packet, path, "pre-retire", budget))
    original_path = Path(packet["original_directory"])
    h.create(
        original_path / "retire-consumed.json",
        {
            **f.run_binding(packet),
            "ownership": "remaining-case-batch",
            "restart_sha256": hashed(path / "restart-passed.json"),
        },
    )
    _effect(packet, path, approval)

    def stop() -> Json:
        template = copy.deepcopy(app["properties"]["template"])
        template["scale"]["minReplicas"] = 0
        template.pop("revisionSuffix", None)
        f.patch(azure, packet, path, "retire", {"properties": {"template": template}})
        updated = f.raw(azure, packet["app_id"])
        actual = copy.deepcopy(updated["properties"]["template"])
        actual.pop("revisionSuffix", None)
        h.require(
            actual == template
            and updated["properties"]["configuration"] == app["properties"]["configuration"]
            and updated.get("identity") == app.get("identity"),
            "Retirement configuration changed unexpected fields",
        )
        fence = _fence(azure, packet)
        workers = retired_workers(azure, app, updated, successor)
        return {
            **f.run_binding(packet),
            "restart_sha256": hashed(path / "restart-passed.json"),
            "original_retire_guard_sha256": hashed(original_path / "retire-consumed.json"),
            "configuration_sha256": h.digest(h.projection(updated)),
            "fence": fence,
            "observed_workers": len(workers),
            "retirement_status": "zero_workers"
            if not workers
            else "min0_configured_worker_pending",
            "finance_after_retire": "not_observed",
            "last_verified_finance": f.accounts(successor),
        }

    receipt = budget.call(stop, limit=180)
    h.create(path / "retire-passed.json", receipt)
    return dict(receipt)


def retired_workers(azure: Any, before: Json, after: Json, successor: Json) -> list[Json]:
    """Enumerate every revision, including a known prior worker still draining."""
    revisions = azure.app_command(["revision", "list", "--all"])
    h.require(
        all(type(v["properties"].get("active")) is bool for v in revisions)
        and sum(v["properties"]["active"] for v in revisions) <= 1,
        "Retirement revision activity ambiguous",
    )
    allowed = {successor["revision"], after["properties"]["latestReadyRevisionName"]}
    workers: list[Json] = []
    for revision in revisions:
        replicas = azure.app_command(["replica", "list", "--revision", revision["name"]])
        if replicas:
            h.require(
                revision["name"] in allowed and len(replicas) == 1, "Unapproved retirement worker"
            )
            expected = (
                before["properties"]["template"]
                if revision["name"] == successor["revision"]
                else after["properties"]["template"]
            )
            actual = copy.deepcopy(revision["properties"]["template"])
            expected = copy.deepcopy(expected)
            actual.pop("revisionSuffix", None)
            expected.pop("revisionSuffix", None)
            h.require(actual == expected, "Retirement worker template drift")
            workers.extend({"revision": revision["name"], **replica} for replica in replicas)
    return workers


def apply(path: Path, approval: Path) -> Json:
    packet = load(path)
    check(packet, path, "apply", approval)
    original_path = Path(packet["original_directory"])
    with r.lock(original_path / "execution.lock", existing=True):
        h.require(
            time.time() + EXECUTION_SECONDS <= packet["expires"],
            "At least 1600 approved seconds required at admission",
        )
        budget = r.Budget()
        budget.end = time.monotonic() + EXECUTION_SECONDS
        budget.active_end = budget.end
        azure, _app, settings = budget.call(_context, packet, budget, limit=128)
        before, case0 = history(original_path, settings, f.packet_operator_policy(packet))
        h.require(case0 == packet["case0_receipt_sha256"], "Case0 receipt drift")
        snapshot_stable(before, packet["instance"])
        _history_check(packet)
        budget.call(_fence, azure, packet, limit=88)
        h.require(
            len(session_ledger(path, packet)) == 1
            and not (original_path / "restart-consumed.json").exists()
            and not (original_path / "retire-consumed.json").exists(),
            "Continuation already advanced/consumed",
        )
        h.require(
            time.time() + EXECUTION_SECONDS <= packet["expires"],
            "At least 1600 seconds required after current admission checks",
        )
        try:
            consume_slots(packet, path)
            _effect(packet, path, approval)
            _session(packet, path, "batch")
            budget.call(f.paced_exec, collect, packet, path, packet=packet, limit=458)
            closure_received = time.monotonic()
            receipt = batch_receipt(packet, path)
            h.create(path / "batch-passed.json", receipt)
            _effect(packet, path, approval)
            _session(packet, path, "supervisor-probe")
            start = read(path / "batch-record-0.json")
            budget.call(
                f.remote,
                azure,
                packet,
                path,
                "supervisor-exit",
                "probe",
                limit=128,
                **{
                    "target-pid": start["pid"],
                    "target-start": start["start"],
                    "target-boot": start["boot"],
                    "target-nonce": start["nonce"],
                },
            )
            h.create(path / "supervisor-exit-verified.json", verify_probe(packet, path))
            budget.call(_context, packet, budget, limit=128)
            budget.call(_fence, azure, packet, limit=88)
            _effect(packet, path, approval)
            remaining_quiet = max(0.0, 100 - (time.monotonic() - closure_received))
            if remaining_quiet:
                budget.pause(remaining_quiet)
            _azure, current_app, _settings = budget.call(_context, packet, budget, limit=128)
            current = _snapshot(azure, current_app, packet, path, "quiet", budget)
            snapshot_stable(receipt["final"], current)
            h.create(
                path / "quiet-passed.json",
                {
                    **f.run_binding(packet),
                    "after": current,
                    "batch_sha256": hashed(path / "batch-passed.json"),
                    "supervisor_exit_sha256": hashed(path / "supervisor-exit-verified.json"),
                    "quiet_seconds": time.monotonic() - closure_received,
                },
            )
            successor = restart(azure, packet, path, approval, current, budget)
            retire(azure, packet, path, approval, successor, budget)
            return completion_receipt(packet, path)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            TimeoutError,
            subprocess.SubprocessError,
            httpx.HTTPError,
        ):
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                h.create(
                    path / "batch-failure.json",
                    {
                        **f.run_binding(packet),
                        "status": "stopped-unverified-no-replay",
                        "consumed_original_indexes": [
                            i
                            for i in INDEXES
                            if (original_path / ("case-" + str(i) + "-consumed.json")).exists()
                        ],
                        "reserved_usd_retained": packet["allocation"]["reserved_usd"],
                        "historical_unknown_usd_retained": packet["allocation"][
                            "historical_unknown_usd"
                        ],
                        "exec_attempts_consumed": len(list(path.glob("exec-*-consumed.json"))),
                    },
                )
            raise


def argv_manifest(packet: Json) -> Json:
    return {
        "supervisor_options": options(packet),
        "command_sha256": h.digest(command(packet)),
        "children": {str(i): child_argv(packet, i) for i in INDEXES},
        "diagnostics": {
            str(i): ["--nonce", child_nonce(packet, "snapshot:" + str(i))] for i in range(4)
        },
    }


def completion_receipt(packet: Json, path: Path) -> Json:
    """Pure reread of completed witnesses; this does not grant new effects."""
    _history_check(packet)
    h.require(
        read(path / "batch-passed.json") == batch_receipt(packet, path),
        "Accepted batch receipt drift",
    )
    h.require(
        read(path / "supervisor-exit-verified.json") == verify_probe(packet, path),
        "Supervisor exit receipt drift",
    )
    batch = read(path / "batch-passed.json")
    quiet = read(path / "quiet-passed.json")
    h.require(
        quiet["batch_sha256"] == hashed(path / "batch-passed.json")
        and quiet["supervisor_exit_sha256"] == hashed(path / "supervisor-exit-verified.json")
        and type(quiet["quiet_seconds"]) in (int, float)
        and math.isfinite(quiet["quiet_seconds"])
        and quiet["quiet_seconds"] >= QUIET_SECONDS,
        "Quiet chain drift",
    )
    snapshot_stable(batch["final"], quiet["after"])
    restarted = read(path / "restart-passed.json")
    h.require(
        all(restarted.get(k) == v for k, v in f.run_binding(packet).items())
        and restarted["before"] == quiet["after"]
        and restarted["scope"] == "batch-continuation-actual-restart-persistence",
        "Restart chain drift",
    )
    before, after = restarted["before"], restarted["after"]
    h.require(
        h.process_identity(before) != h.process_identity(after)
        and before["generation"] != after["generation"]
        and before["revision"] == after["revision"],
        "Replacement evidence drift",
    )
    snapshot_stable(before, after, identity=False)
    original_path = Path(packet["original_directory"])
    restart_guard = read(original_path / "restart-consumed.json")
    h.require(
        restart_guard
        == {
            **f.run_binding(packet),
            "ownership": "remaining-case-batch",
            "final_batch_sha256": hashed(path / "batch-passed.json"),
            "quiet_sha256": hashed(path / "quiet-passed.json"),
        }
        and restarted["original_restart_guard_sha256"]
        == hashed(original_path / "restart-consumed.json")
        and restarted["finance"] == f.accounts(after),
        "Restart guard/finance drift",
    )
    result = read(path / "retire-passed.json")
    h.require(
        all(result.get(k) == v for k, v in f.run_binding(packet).items())
        and result["restart_sha256"] == hashed(path / "restart-passed.json")
        and result["original_retire_guard_sha256"] == hashed(original_path / "retire-consumed.json")
        and read(original_path / "retire-consumed.json")
        == {
            **f.run_binding(packet),
            "ownership": "remaining-case-batch",
            "restart_sha256": hashed(path / "restart-passed.json"),
        }
        and result["last_verified_finance"] == f.accounts(after)
        and result["finance_after_retire"] == "not_observed"
        and type(result["observed_workers"]) is int
        and result["observed_workers"] >= 0
        and result["retirement_status"]
        == (
            "zero_workers" if result["observed_workers"] == 0 else "min0_configured_worker_pending"
        ),
        "Retirement chain/last observation drift",
    )
    h.require(
        len(session_ledger(path, packet)) == (6 if packet["pre_retire_snapshot"] else 5),
        "Completed control session count drift",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "apply"))
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--operator-policy", type=Path)
    parser.add_argument("--pre-retire-snapshot", action="store_true")
    args = parser.parse_args()
    try:
        if args.stage == "prepare":
            h.require(args.operator_policy is not None, "Private operator policy path required")
            policy = f.load_operator_policy(args.operator_policy)
            original_directory = Path(predecessor(policy)["directory"])
            with r.lock(original_directory / "execution.lock", existing=True):
                packet = prepare(
                    original_directory,
                    args.directory,
                    operator_policy=args.operator_policy,
                    pre_retire_snapshot=args.pre_retire_snapshot,
                )
            print(
                json.dumps(
                    {
                        "status": "batch_prepared_not_approved",
                        "packet_sha256": packet["packet_sha256"],
                    }
                )
            )
        else:
            h.require(args.approval is not None, "Independent exact packet approval required")
            receipt = apply(args.directory, args.approval)
            print(
                json.dumps(
                    {
                        "status": "batch_restart_passed_retirement_observed",
                        "retirement_status": receipt["retirement_status"],
                    }
                )
            )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        TimeoutError,
        subprocess.SubprocessError,
        httpx.HTTPError,
    ):
        print(
            json.dumps(
                {
                    "status": "batch_stopped_unverified",
                    "liabilities_retained": True,
                }
            )
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
