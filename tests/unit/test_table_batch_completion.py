"""Fixed continuation safety checks; provider/ARM activity is mocked."""

from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
import json
import signal
import sys
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.unit.test_table_fenced_acceptance import USAGE, remote_records, snapshot
from tests.unit.test_table_production_acceptance import app, values

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/quality"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location(
    "table_batch_completion", SCRIPTS / "table_batch_completion.py"
)
assert SPEC and SPEC.loader
b = importlib.util.module_from_spec(SPEC)
sys.modules["table_batch_completion"] = b
SPEC.loader.exec_module(b)
REAL_HISTORY = b.history

CASE0_SHA = "c" * 64
ORIGINAL_SHA = "a" * 64


def write(path, value):
    b.h.create(path, value)


@pytest.fixture
def env(monkeypatch, tmp_path):
    original = tmp_path / "original"
    path = tmp_path / "batch"
    original.mkdir(mode=0o700)
    path.mkdir(mode=0o700)
    monkeypatch.setattr(b.f, "STATE_ROOT", tmp_path)
    monkeypatch.setattr(b.f, "source_binding", lambda: {"frozen": "source"})
    now = time.time()
    state = snapshot()
    state.update(server_command_sha256="a" * 64, metrics_sha256="b" * 64)
    config = values()
    config["FOUNDRY_RETRY_ATTEMPTS"] = "0"
    settings = b.h.settings_from(config)
    cases = b.h.cases_for(settings, list(settings.models))
    current_app = app()
    current_app["properties"]["configuration"]["ingress"]["ipSecurityRestrictions"] = b.f.DENY
    current_app["properties"]["template"]["scale"]["minReplicas"] = 1
    old = {
        "schema": "historical",
        "run_id": "3" * 32,
        "created": now - 1000,
        "expires": now - 1,
        "source_binding": b.f.source_binding(),
        "cases": cases,
        "body_hashes": [b.h.digest(b.h.body_for(c["model"], c["stream"])) for c in cases],
        "reserved_usd": sum(c["reserve_usd"] for c in cases),
        "limit_usd": 0.3,
        "historical_unknown_usd": 0.5,
        "instance": state,
        "subscription": "synthetic",
        "resource_group": "rg",
        "app": "test",
        "app_id": "/synthetic/app",
        "immutable": b.f.immutable(current_app),
        "pins": {},
        "runtime_manifest": {"files": {}, "versions": {}},
    }
    write(original / "prepared.json", old)
    for name, operations in b.HISTORICAL_APPROVALS.items():
        write(
            original / name,
            {"approved": True, "packet_sha256": ORIGINAL_SHA, "operations": operations},
        )
    write(original / "execution.lock", {})
    write(original / "case-0-passed.json", {"accepted": True})
    write(
        original / "stopped-case-1-preflight.json",
        {
            "case1_dispatched": False,
            "consumed_case_indices": [0],
            "historical_unknown_usd_retained": 0.5,
            "aggregate_new_limit_usd": 0.3,
            "backoff_until_utc": "2026-11-20T17:17:45.112003+00:00",
        },
    )
    file_hash = b.h.file_hash
    monkeypatch.setattr(
        b.h,
        "file_hash",
        lambda p: (
            ORIGINAL_SHA
            if p == original / "prepared.json"
            else CASE0_SHA
            if p == original / "case-0-passed.json"
            else file_hash(p)
        ),
    )
    plan_path = tmp_path / "plan.local.json"
    write(plan_path, {"synthetic": "plan"})
    policy = {
        "schema": "operator-policy-v1",
        "currency": "USD",
        "limit_usd": 0.3,
        "retained_prior_usd": old["reserved_usd"],
        "historical_unknown_usd": 0.5,
        "predecessor": {
            "directory": str(original),
            "packet_sha256": ORIGINAL_SHA,
            "run_id": old["run_id"],
            "expires": old["expires"],
            "remote_sha256": hashlib.sha256(b.f.REMOTE_PROGRAM.encode()).hexdigest(),
            "loader_sha256": hashlib.sha256(b.f.LOADER_PROGRAM.encode()).hexdigest(),
            "plan_path": str(plan_path),
            "plan_sha256": b.h.file_hash(plan_path),
            "case0_receipt_sha256": CASE0_SHA,
        },
    }
    policy_path = tmp_path / "operator-policy.local.json"
    write(policy_path, policy)
    b._session(None, path, "prepare", policy)
    now = time.time()
    packet = {
        k: copy.deepcopy(v)
        for k, v in old.items()
        if k not in {"schema", "created", "expires", "instance", "run_id"}
    }
    packet.update(
        {
            "schema": "g1-remaining-batch-v1",
            "operator_policy": policy,
            "operator_policy_sha256": b.h.digest(policy),
            "original_directory": str(original),
            "original_sha256": ORIGINAL_SHA,
            "original_run_id": old["run_id"],
            "run_id": "1" * 32,
            "created": now,
            "expires": now + b.WINDOW_SECONDS,
            "not_before": now - 60,
            "pre_retire_snapshot": False,
            "operations": ["batch:1-3", "restart", "retire"],
            "instance": copy.deepcopy(state),
            "supervisor_nonce": "2" * 32,
            "case0_receipt_sha256": CASE0_SHA,
            "history_files": b._history_files(original),
            "batch_source_binding": b.source_binding(policy),
            "allocation": {
                "reserved_usd": old["reserved_usd"],
                "limit_usd": old["limit_usd"],
                "historical_unknown_usd": old["historical_unknown_usd"],
            },
            "prepare_session_sha256": b.hashed(path / "exec-0-consumed.json"),
            "fence": {"synthetic": True},
        }
    )
    packet["argv_manifest"] = b.argv_manifest(packet)
    packet["payload_sha256"] = hashlib.sha256(b.payload(packet)).hexdigest()
    write(path / "prepared.json", packet)
    packet = b.load(path)
    approval = path / "approval.json"
    write(
        approval,
        {
            "verdict": "approved",
            "independent_reviewer": "synthetic-review-session",
            "packet_sha256": packet["packet_sha256"],
            "operations": packet["operations"],
        },
    )
    result = SimpleNamespace(
        path=path,
        original=original,
        packet=packet,
        approval=approval,
        state=state,
        settings=settings,
        policy=policy,
        policy_path=policy_path,
        app=current_app,
        dispatches=[],
        snapshots=[],
        calls=[],
    )

    class Azure:
        def app_command(self, args):
            result.calls.append(args)
            if args[:2] == ["revision", "list"]:
                return [
                    {
                        "name": result.state["revision"],
                        "properties": {
                            "active": True,
                            "template": copy.deepcopy(result.app["properties"]["template"]),
                        },
                    }
                ]
            if args[:2] == ["replica", "list"]:
                return self.writers(allow_none=True)
            assert (original / "restart-consumed.json").exists()
            result.state["process_start_ticks"] = "200"
            result.state["generation"] = ["replica", "replacement", 1]
            result.state["request_counters"] = []
            return {}

        def writers(self, *, allow_none=False):
            if result.app["properties"]["template"]["scale"]["minReplicas"] == 0:
                return []
            return [
                {
                    "revision": result.state["revision"],
                    "name": "replica",
                    "properties": {
                        "containers": [
                            {
                                "ready": True,
                                "started": True,
                                "containerId": result.state["generation"][1],
                                "restartCount": result.state["generation"][2],
                            }
                        ]
                    },
                }
            ]

        def run(self, args):
            result.calls.append(args)
            if args[:3] == ["rest", "--method", "patch"]:
                body = b.read(Path(args[args.index("--body") + 1][1:]))
                assert (original / "retire-consumed.json").exists()
                result.app["properties"]["template"] = body["properties"]["template"]
                return {}
            return copy.deepcopy(result.app)

    result.azure = Azure()
    monkeypatch.setattr(
        b, "_context", lambda *_: (result.azure, copy.deepcopy(result.app), settings)
    )
    monkeypatch.setattr(b, "_fence", lambda *_: {"arm_sha256": "hash", "public": {"status": 403}})
    monkeypatch.setattr(b, "history", lambda *_: (copy.deepcopy(packet["instance"]), CASE0_SHA))
    monkeypatch.setattr(
        b.f,
        "paced_exec",
        lambda fn, *args, packet=None, **kwargs: fn(*args, **kwargs),  # noqa: ARG005
    )
    monkeypatch.setattr(b.h, "local_snapshot", lambda *_: copy.deepcopy(result.state))
    return result


def records(packet):
    def emit(kind, **fields):
        return dict(
            kind=kind,
            nonce=packet["supervisor_nonce"],
            binding=b.options(packet)["binding"],
            **fields,
        )

    before = copy.deepcopy(packet["instance"])
    out = [
        emit(
            "start",
            pid=99,
            start="999",
            boot=before["boot_id"],
            app_start=before["process_start_ticks"],
            utc=time.time(),
        ),
        emit(
            "snapshot",
            phase=0,
            snapshot=before,
            pid=80,
            diagnostic_nonce=b.child_nonce(packet, "snapshot:0"),
            exited=True,
        ),
    ]
    previous = b.h.digest(before)
    for i in b.INDEXES:
        nonce = b.child_nonce(packet, "case:" + str(i))
        child = [
            {
                "kind": "start",
                "nonce": nonce,
                "pid": 100 + i,
                "start": "123",
                "boot": before["boot_id"],
                "app_start": before["process_start_ticks"],
                "utc": time.time(),
            },
            {"kind": "http", "nonce": nonce, "status": 200},
            {"kind": "terminal", "nonce": nonce, "usage": USAGE},
            {"kind": "done", "nonce": nonce, "ok": True, "clean_eof": True},
        ]
        out.extend(emit("child", index=i, record=x) for x in child)
        out.append(
            emit(
                "child_exit",
                index=i,
                pid=100 + i,
                start="123",
                child_nonce=nonce,
                exit_code=0,
                survivors=[],
            )
        )
        after = copy.deepcopy(before)
        case = packet["cases"][i]
        debit = b.f.usage_cost(
            USAGE, case["model"], {case["model"]: SimpleNamespace(**case["pricing"])}
        )
        account = after["admin"]["credit_groups"][case["group"]]["live"]
        account["debited_usd_total"] += debit
        account["estimated_remaining_usd"] -= debit
        key = f'foundry_router_requests_total{{model="{case["model"]}",backend="{case["backend"]}",status="200"}}'
        counters = dict(line.rsplit(" ", 1) for line in before["request_counters"])
        counters[key] = str(int(counters.get(key, 0)) + 1)
        after["request_counters"] = [k + " " + v for k, v in sorted(counters.items())]
        out.append(
            emit(
                "snapshot",
                phase=i,
                snapshot=after,
                pid=80 + i,
                diagnostic_nonce=b.child_nonce(packet, "snapshot:" + str(i)),
                exited=True,
            )
        )
        accepted = {
            "index": i,
            "usage": USAGE,
            "debit_usd": debit,
            "previous_sha256": previous,
            "before_sha256": b.h.digest(before),
            "after_sha256": b.h.digest(after),
            "argv_sha256": b.h.digest(b.child_argv(packet, i)),
        }
        out.append(emit("accepted", **accepted))
        previous = b.h.digest(accepted)
        before = after
    out.append(emit("done", ok=True))
    return out


def persist_batch(env):
    packet, path = env.packet, env.path
    b.verify_slots(packet, path)
    values = records(packet)
    loader = {
        "kind": "loader",
        "nonce": packet["supervisor_nonce"],
        "source_sha256": b.BATCH_SHA,
        "ready": True,
    }
    write(path / "batch-loader.json", loader)
    now = time.time()
    frames = b.payload(packet)
    write(
        path / "batch-transfer.json",
        {
            "nonce": packet["supervisor_nonce"],
            "program_sha256": b.BATCH_SHA,
            "payload_sha256": hashlib.sha256(frames).hexdigest(),
            "bytes_sent": len(frames),
            "ready_sha256": b.hashed(path / "batch-loader.json"),
            "started": now,
            "completed": now,
        },
    )
    for i, v in enumerate(values):
        write(path / f"batch-record-{i}.json", v)
    write(
        path / "batch-cli-closed.json",
        {
            "nonce": packet["supervisor_nonce"],
            "packet_sha256": packet["packet_sha256"],
            "exit_code": 0,
            "natural": True,
            "done_sha256": b.hashed(path / "batch-record-23.json"),
            "started": now,
            "completed": now,
            "records": 24,
        },
    )
    env.state = copy.deepcopy(values[-3]["snapshot"])
    env.dispatches.extend(b.INDEXES)
    return values


def test_exact_envelope_and_original_sources(env):
    packet = env.packet
    b.check(packet, env.path, "apply", env.approval)
    raw = b.payload(packet).replace(b"\n.\n", b"").replace(b"\n", b"")
    envelope = json.loads(zlib.decompress(base64.b64decode(raw)))
    assert envelope["program"] == b.BATCH_PROGRAM
    assert (
        b.f.REMOTE_PROGRAM in envelope["program"] or repr(b.f.REMOTE_PROGRAM) in envelope["program"]
    )
    assert len(envelope["argv"]) == 21
    assert b.child_argv(packet, 1)[-2:] == ["--stream", "true"]
    assert b.child_argv(packet, 2)[-2:] == ["--stream", "false"]
    assert b.command(packet).endswith("--source-sha256 " + b.BATCH_SHA)
    assert len({b.child_nonce(packet, "case:" + str(i)) for i in b.INDEXES}) == 3
    assert b.exec_arguments(packet)[-1] == b.command(packet)


@pytest.mark.parametrize(
    "key,value",
    [
        ("app", "attacker"),
        ("supervisor_nonce", "f" * 32),
        ("expires", float("nan")),
        ("instance", {}),
        ("run_id", "invalid"),
    ],
)
def test_caller_packet_mutation_never_uses_saved_approval(env, key, value):
    changed = copy.deepcopy(env.packet)
    changed[key] = value
    with pytest.raises(b.h.RefusalError):
        b.check(changed, env.path, "apply", env.approval)


@pytest.mark.parametrize(
    "raw", [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b"[]", b"{", b"\xff"]
)
def test_strict_json_and_private_artifacts(env, raw):
    p = env.path / "bad.json"
    p.write_bytes(raw)
    p.chmod(0o600)
    with pytest.raises(b.h.RefusalError):
        b.read(p)
    with pytest.raises(b.h.RefusalError):
        b._json(raw)


def test_artifact_and_envelope_capacity(env, monkeypatch):
    with pytest.raises(b.h.RefusalError):
        b._json(b" " * (b.PIPE_BYTES + 1))
    p = env.path / "bad.json"
    p.write_bytes(b" " * (b.CONSOLE_BYTES + 1))
    p.chmod(0o600)
    with pytest.raises(b.h.RefusalError):
        b.read(p)
    monkeypatch.setattr(b.f, "MAX_ARG_BYTES", 2)
    with pytest.raises(b.h.RefusalError):
        b.packed({"bounded": "public"})


@pytest.mark.parametrize("failure_index", [1, 2, 3])
def test_partial_guard_failure_keeps_every_committed_guard_and_dispatches_nothing(
    env, monkeypatch, failure_index
):
    create = b.h.create

    def fail(path, value):
        if path == env.original / f"case-{failure_index}-consumed.json":
            raise OSError("fsync")
        create(path, value)

    monkeypatch.setattr(b.h, "create", fail)
    with pytest.raises(OSError):
        b.consume_slots(env.packet, env.path)
    assert env.dispatches == []
    assert (env.path / "apply-consumed.json").exists()
    for i in b.INDEXES:
        assert (env.original / f"case-{i}-consumed.json").exists() == (i < failure_index)
    with pytest.raises(b.h.RefusalError):
        b.consume_slots(env.packet, env.path)


def test_all_guards_exist_before_batch_and_old_entrypoint_cannot_advance(env):
    b.consume_slots(env.packet, env.path)
    assert len(b.verify_slots(env.packet, env.path)) == 3
    for i in b.INDEXES:
        guard = b.read(env.original / f"case-{i}-consumed.json")
        assert guard["ownership"] == "remaining-case-batch"
        assert "previous_sha256" not in guard
        assert not (env.original / f"case-{i}-passed.json").exists()
    with pytest.raises(b.h.RefusalError):
        b.consume_slots(env.packet, env.path)


def test_session_order_budget_and_tamper(env):
    for phase in ("batch", "supervisor-probe", "quiet", "replacement"):
        b._session(env.packet, env.path, phase)
    with pytest.raises(b.h.RefusalError):
        b._session(env.packet, env.path, "pre-retire")
    value = b.read(env.path / "exec-2-consumed.json")
    value["phase"] = "prepare"
    (env.path / "exec-2-consumed.json").unlink()
    write(env.path / "exec-2-consumed.json", value)
    with pytest.raises(b.h.RefusalError):
        b.session_ledger(env.path, env.packet)


def test_complete_record_chain_and_settlement(env):
    result = b.validate_records(records(env.packet), env.packet)
    assert (
        sum(v["live"]["debited_usd_total"] for v in result["admin"]["credit_groups"].values()) > 0
    )


@pytest.mark.parametrize(
    "position,field,value",
    [
        (0, "pid", True),
        (0, "app_start", "changed"),
        (1, "phase", True),
        (1, "exited", False),
        (2, "index", 0),
        (6, "survivors", [123]),
        (6, "pid", 111),
        (8, "debit_usd", 0),
        (8, "argv_sha256", "bad"),
        (8, "previous_sha256", "bad"),
        (23, "ok", False),
    ],
)
def test_malformed_or_unbound_records_rejected(env, position, field, value):
    vals = records(env.packet)
    vals[position][field] = value
    with pytest.raises((b.h.RefusalError, KeyError)):
        b.validate_records(vals, env.packet)


@pytest.mark.parametrize("drift", ["server", "counter", "policy", "finance", "reservation", "boot"])
def test_snapshot_drift_never_accepts(env, drift):
    vals = records(env.packet)
    after = vals[7]["snapshot"]
    if drift == "server":
        after["server_command_sha256"] = "changed"
    elif drift == "counter":
        after["request_counters"] = []
    elif drift == "policy":
        after["admin"]["credit_groups"]["one"]["policy"] = "changed"
    elif drift == "finance":
        after["admin"]["credit_groups"]["one"]["live"]["estimated_remaining_usd"] = 0
    elif drift == "reservation":
        after["admin"]["credit_groups"]["one"]["live"]["active_reservations"] = 1
    else:
        after["boot_id"] = "changed"
    with pytest.raises(b.h.RefusalError):
        b.validate_records(vals, env.packet)


def test_receipt_rereads_real_batch_closure_and_rejects_tail(env):
    b.consume_slots(env.packet, env.path)
    persist_batch(env)
    receipt = b.batch_receipt(env.packet, env.path)
    assert receipt["accepted_indexes"] == [1, 2, 3]
    assert receipt["control_witness"] == "one-natural-outer-cli-closure"
    write(env.path / "batch-record-24.json", {})
    with pytest.raises(b.h.RefusalError):
        b.batch_receipt(env.packet, env.path)


def test_apply_lifecycle_and_truthful_retirement(env, monkeypatch):
    monkeypatch.setattr(b, "collect", lambda *_: persist_batch(env))
    monkeypatch.setattr(
        b.f,
        "remote",
        lambda _a, p, d, prefix, mode, **extra: remote_records(d, p, prefix, mode, extra=extra),
    )
    monkeypatch.setattr(b.r.Budget, "pause", lambda *_: None)
    mono = b.time.monotonic
    # Preserve process deadlines, but report the quiet period as elapsed after the probe.
    elapsed = SimpleNamespace(offset=0)

    def remote(_a, p, d, prefix, mode, **extra):
        out = remote_records(d, p, prefix, mode, extra=extra)
        elapsed.offset = 101
        return out

    monkeypatch.setattr(b.f, "remote", remote)
    monkeypatch.setattr(b.time, "monotonic", lambda: mono() + elapsed.offset)
    receipt = b.apply(env.path, env.approval)
    assert env.dispatches == [1, 2, 3]
    assert receipt["finance_after_retire"] == "not_observed"
    assert receipt["retirement_status"] == "zero_workers"
    assert len(b.session_ledger(env.path, env.packet)) == 5
    assert len([c for c in env.calls if c[:2] == ["revision", "restart"]]) == 1
    assert not any((env.original / f"case-{i}-cli-closed.json").exists() for i in b.INDEXES)
    with pytest.raises(b.h.RefusalError):
        b.apply(env.path, env.approval)


def test_failed_batch_never_probes_restarts_or_retires(env, monkeypatch):
    def fail(*_):
        raise b.h.RefusalError("uncertain")

    monkeypatch.setattr(b, "collect", fail)
    with pytest.raises(b.h.RefusalError):
        b.apply(env.path, env.approval)
    assert len(b.session_ledger(env.path, env.packet)) == 2
    assert all((env.original / f"case-{i}-consumed.json").exists() for i in b.INDEXES)
    assert env.calls == []


def test_source_drift_and_command_nonce_reject(env, monkeypatch):
    monkeypatch.setattr(b, "BATCH_PROGRAM", b.BATCH_PROGRAM + "\n# drift")
    with pytest.raises(b.h.RefusalError):
        b.source_binding(env.policy)
    with pytest.raises(b.h.RefusalError):
        b.command({"supervisor_nonce": "$(bad)"})


def supervisor(monkeypatch):
    monkeypatch.setattr(signal, "alarm", lambda *_: 0)
    scope = {"__name__": "fixture"}
    exec(compile(b.BATCH_PROGRAM, "batch", "exec"), scope)
    return scope


def test_native_child_wait_and_bounded_error_paths(monkeypatch):
    scope = supervisor(monkeypatch)
    pid, result = scope["run_process"]("print('TEST:{\"ok\":true}',flush=True)", [], 2, b"TEST:")
    assert pid > 1 and result == [{"ok": True}]
    with pytest.raises(ValueError):
        scope["run_process"]("raise SystemExit(1)", [], 2, b"TEST:")
    with pytest.raises(ValueError):
        scope["run_process"]('print(\'TEST:{"x":1,"x":2}\')', [], 2, b"TEST:")
    with pytest.raises(ValueError):
        scope["run_process"]("import time;time.sleep(2)", [], 0.1, b"TEST:")
    with pytest.raises(ValueError):
        scope["run_process"]("print('x'*65537)", [], 2, b"TEST:")
    assert scope["ACTIVE_PID"] is None


def collector_fixture(env, monkeypatch, mode="pass"):
    vals = records(env.packet)
    loader = {
        "kind": "loader",
        "nonce": env.packet["supervisor_nonce"],
        "source_sha256": b.BATCH_SHA,
        "ready": True,
    }
    if mode == "loader":
        loader["source_sha256"] = "changed"
    if mode == "order":
        vals[2], vals[3] = vals[3], vals[2]
    source = "import sys,tty,json,time\ntty.setcbreak(0)\n"
    if mode == "timeout":
        source += "time.sleep(2)\n"
    source += "print('FR_TABLE_MAINT:'+" + repr(json.dumps(loader)) + ",flush=True)\n"
    if mode == "duplicate":
        source += "print('FR_TABLE_MAINT:'+" + repr(json.dumps(loader)) + ",flush=True)\n"
    source += "while sys.stdin.buffer.readline().strip()!=b'.':pass\n"
    source += "vals=json.loads(" + repr(json.dumps(vals)) + ")\n"
    source += "for item in vals:print('FR_TABLE_BATCH:'+json.dumps(item),flush=True)\n"
    if mode == "partial":
        source += "sys.stdout.write('FR_TABLE_BATCH:{');sys.stdout.flush()\n"
    if mode == "nonzero":
        source += "raise SystemExit(1)\n"
    monkeypatch.setattr(b, "exec_arguments", lambda _: [sys.executable, "-c", source])
    monkeypatch.setattr(b, "COLLECT_SECONDS", 0.15 if mode == "timeout" else 3)


def test_native_pty_batch_transfer_and_one_actual_closure(env, monkeypatch):
    collector_fixture(env, monkeypatch)
    vals = b.collect(env.packet, env.path)
    assert len(vals) == b.RECORD_COUNT
    assert b.read(env.path / "batch-cli-closed.json")["natural"] is True
    assert not any((env.original / f"case-{i}-cli-closed.json").exists() for i in b.INDEXES)


@pytest.mark.parametrize("mode", ["loader", "duplicate", "order", "partial", "nonzero", "timeout"])
def test_native_pty_transport_failures_never_get_closure(env, monkeypatch, mode):
    collector_fixture(env, monkeypatch, mode)
    with pytest.raises(b.h.RefusalError):
        b.collect(env.packet, env.path)
    assert not (env.path / "batch-cli-closed.json").exists()


def test_collector_launch_failure_closes_pty(env, monkeypatch):
    def fail(*_, **__):
        raise OSError("launch")

    monkeypatch.setattr(b.subprocess, "Popen", fail)
    with pytest.raises(b.h.RefusalError):
        b.collect(env.packet, env.path)


def test_fresh_prepare_keeps_original_window_and_allocation(env, monkeypatch):
    target = env.path.parent / "fresh"
    target.mkdir(mode=0o700)
    monkeypatch.setattr(b.h, "resolve", lambda *_: ({}, {}))
    monkeypatch.setattr(b.h, "verify_environment", lambda *_: None)
    fresh = b.prepare(env.original, target, operator_policy=env.policy_path)
    assert fresh["expires"] - fresh["created"] == b.WINDOW_SECONDS
    assert b.read(env.original / "prepared.json")["expires"] == env.policy["predecessor"]["expires"]
    assert fresh["cases"] == env.packet["cases"]
    assert fresh["allocation"] == env.packet["allocation"]
    assert len(b.session_ledger(target, fresh)) == 1
    with pytest.raises(b.h.RefusalError):
        b.prepare(env.original, target, operator_policy=env.policy_path)


def test_raw_fence_checks_deny_and_public403(env, monkeypatch):
    # Recover the real function while retaining only mocked ARM/public calls.
    scope = {}
    exec(b._function(b, "_fence"), b.__dict__, scope)
    fence = scope["_fence"]

    async def public(_):
        return {"status": 403, "body_sha256": "hash"}

    monkeypatch.setattr(b.f, "public_status", public)
    assert fence(env.azure, env.packet)["public"]["status"] == 403
    env.app["properties"]["configuration"]["ingress"]["ipSecurityRestrictions"] = []
    with pytest.raises(b.h.RefusalError):
        fence(env.azure, env.packet)


def test_shared_context_enforces_body_and_source_pins(env, monkeypatch):
    scope = {}
    exec(b._function(b, "_context"), b.__dict__, scope)
    context = scope["_context"]
    monkeypatch.setattr(b, "AllRevisionsAzure", lambda *_: env.azure)
    monkeypatch.setattr(b.f, "validate_manifest", lambda *_: None)
    config = values()
    config["FOUNDRY_RETRY_ATTEMPTS"] = "0"
    monkeypatch.setattr(b.h, "resolve", lambda *_: (config, {}))
    monkeypatch.setattr(b.h, "validate_modes", lambda *_: None)
    packet = copy.deepcopy(env.packet)
    assert context(packet, b.r.Budget())[0] is env.azure
    packet["pins"] = {"changed": True}
    with pytest.raises(b.h.RefusalError):
        context(packet, b.r.Budget())


def test_history_validates_unchanged_original_reservations(env, monkeypatch):
    historical = REAL_HISTORY
    monkeypatch.setattr(b.f, "baseline", lambda *_: (env.state, CASE0_SHA))
    assert historical(env.original, env.settings, env.policy)[1] == CASE0_SHA
    with pytest.raises(b.h.RefusalError):
        b.original(env.path, env.policy)


@pytest.mark.parametrize("fault", [None, "server", "counter", "debit", "survivor", "nonce"])
def test_supervisor_runs_sequential_fixed_children_stopping_on_first_failure(
    env, monkeypatch, fault
):
    scope = supervisor(monkeypatch)
    vals = records(env.packet)
    observed = [copy.deepcopy(vals[p]["snapshot"]) for p in (1, 7, 14, 21)]
    if fault == "server":
        observed[1]["server_command_sha256"] = "changed"
    if fault == "counter":
        observed[1]["request_counters"] = []
    if fault == "debit":
        observed[1]["admin"]["credit_groups"]["one"]["live"]["estimated_remaining_usd"] = 0
    paid = []
    diagnostic_calls = []

    def diagnostic(phase):
        diagnostic_calls.append(phase)
        return observed[phase]

    def run(code, argv, _seconds, _prefix):
        assert repr(b.f.REMOTE_PROGRAM) in code
        index = len(paid) + 1
        assert argv == b.child_argv(env.packet, index)
        paid.append(index)
        raw = [v["record"] for v in vals[2 + (index - 1) * 7 : 6 + (index - 1) * 7]]
        return 100 + index, raw

    scope.update(
        diagnostic=diagnostic,
        run_process=run,
        survivors=lambda _: [123] if fault == "survivor" else [],
        ident=lambda: {
            "pid": 99,
            "start": "999",
            "boot": env.state["boot_id"],
            "app_start": env.state["process_start_ticks"],
        },
        emit=lambda *_args, **_kwargs: None,
    )
    opts = b.options(env.packet)
    if fault == "nonce":
        cases = json.loads(zlib.decompress(base64.b64decode(opts["cases"])))
        cases[0]["child_nonce"] = "f" * 32
        opts["cases"] = b.packed(cases)
        opts["binding"] = b.h.digest({"--" + k: v for k, v in opts.items() if k != "binding"})
    monkeypatch.setattr(
        sys, "argv", ["-c"] + [v for k, item in opts.items() for v in ("--" + k, item)]
    )
    if fault:
        with pytest.raises(ValueError):
            scope["main"]()
        assert paid == ([] if fault == "nonce" else [1])
    else:
        scope["main"]()
        assert paid == [1, 2, 3] and diagnostic_calls == [0, 1, 2, 3]


@pytest.mark.parametrize("status", [0, 1])
def test_main_redacted_status_only(env, monkeypatch, capsys, status):
    monkeypatch.setattr(
        sys,
        "argv",
        ["batch", "apply", "--directory", str(env.path), "--approval", str(env.approval)],
    )
    if status:

        def fail(*_):
            raise b.h.RefusalError("sensitive detail")

        monkeypatch.setattr(b, "apply", fail)
    else:
        monkeypatch.setattr(b, "apply", lambda *_: {"retirement_status": "zero_workers"})
    assert b.main() == status
    output = capsys.readouterr().out
    assert "sensitive detail" not in output
    assert json.loads(output)["status"] in {
        "batch_stopped_unverified",
        "batch_restart_passed_retirement_observed",
    }


def test_ambiguous_fsync_after_commit_retains_guard_and_no_dispatch(env, monkeypatch):
    create = b.h.create

    def fail(path, value):
        create(path, value)
        if path == env.original / "case-2-consumed.json":
            raise OSError("directory fsync")

    monkeypatch.setattr(b.h, "create", fail)
    with pytest.raises(OSError):
        b.apply(env.path, env.approval)
    assert b.read(env.path / "batch-failure.json")["consumed_original_indexes"] == [1, 2]
    assert env.dispatches == []
    assert not (env.original / "case-3-consumed.json").exists()


def test_retirement_reports_known_pending_worker_without_new_finance(env):
    before = copy.deepcopy(env.app)
    after = copy.deepcopy(before)
    after["properties"]["template"]["scale"]["minReplicas"] = 0
    workers = b.retired_workers(env.azure, before, after, env.state)
    assert len(workers) == 1
    assert workers[0]["revision"] == env.state["revision"]


def test_expired_or_late_admission_makes_no_consumption(env):
    packet = copy.deepcopy(env.packet)
    packet.pop("directory")
    packet.pop("packet_sha256")
    packet["created"] -= 300
    packet["expires"] -= 300
    packet["argv_manifest"] = b.argv_manifest(packet)
    packet["payload_sha256"] = hashlib.sha256(b.payload(packet)).hexdigest()
    (env.path / "prepared.json").unlink()
    write(env.path / "prepared.json", packet)
    packet = b.load(env.path)
    (env.approval).unlink()
    write(
        env.approval,
        {
            "verdict": "approved",
            "independent_reviewer": "synthetic-review",
            "packet_sha256": packet["packet_sha256"],
            "operations": packet["operations"],
        },
    )
    with pytest.raises(b.h.RefusalError):
        b.apply(env.path, env.approval)
    assert not (env.path / "apply-consumed.json").exists()


def test_two_fixed_baseline_fragments_reconstruct_complete_large_baseline(env):
    packet = copy.deepcopy(env.packet)
    packet["instance"]["environment_sha256"] = {
        "FOUNDRY_" + str(i): hashlib.sha256(str(i).encode()).hexdigest() for i in range(35)
    }
    opts = b.options(packet)
    assert {k for k in opts if k.startswith("baseline")} == {"baseline-0", "baseline-1"}
    assert len(opts["baseline-0"].encode()) == b.f.MAX_ARG_BYTES
    assert 0 < len(opts["baseline-1"].encode()) <= b.f.MAX_ARG_BYTES
    decoded = json.loads(zlib.decompress(base64.b64decode(opts["baseline-0"] + opts["baseline-1"])))
    assert decoded == packet["instance"]
    assert len(b.payload(packet)) <= b.f.MAX_PAYLOAD_BYTES + 100


@pytest.mark.parametrize(
    "counters", [[], ['foundry_router_requests_total{model="one",backend="one",status="200"} 0.0']]
)
def test_proven_replacement_resets_process_metrics_and_preserves_table_finance(env, counters):
    before = b.validate_records(records(env.packet), env.packet)
    after = copy.deepcopy(before)
    after["generation"] = ["replica", "replacement", 1]
    after["process_start_ticks"] = "200"
    after["request_counters"] = counters
    b.snapshot_stable(before, after, identity=False)
    assert b.f.accounts(before) == b.f.accounts(after)
    with pytest.raises(b.h.RefusalError):
        b.snapshot_stable(before, after)
    after["request_counters"] = [
        'foundry_router_requests_total{model="one",backend="one",status="200"} 1'
    ]
    with pytest.raises(b.h.RefusalError):
        b.snapshot_stable(before, after, identity=False)


def test_split_historical_approvals_are_both_validated_and_hash_bound(env, monkeypatch):
    baseline_calls = []

    def baseline(*_):
        baseline_calls.append(True)
        return env.state, CASE0_SHA

    monkeypatch.setattr(b.f, "baseline", baseline)
    assert REAL_HISTORY(env.original, env.settings, env.policy)[1] == CASE0_SHA
    assert baseline_calls == [True]
    manifest = b._history_files(env.original)
    for name in b.HISTORICAL_APPROVALS:
        assert manifest[name] == b.hashed(env.original / name)
        assert env.packet["history_files"][name] == manifest[name]
    assert "approval.json" not in manifest
    assert not (env.original / "approval.json").exists()


@pytest.mark.parametrize("name", list(b.HISTORICAL_APPROVALS))
@pytest.mark.parametrize(
    "fault", ["wrong-file", "wrong-hash", "wrong-ops", "swapped", "not-approved"]
)
def test_split_historical_approval_faults_stop_before_baseline(env, monkeypatch, name, fault):
    path = env.original / name
    approval = b.read(path)
    path.unlink()
    if fault == "wrong-file":
        write(env.original / "approval.json", approval)
    else:
        if fault == "wrong-hash":
            approval["packet_sha256"] = "f" * 64
        elif fault == "wrong-ops":
            approval["operations"] = approval["operations"] + [approval["operations"][0]]
        elif fault == "swapped":
            approval["operations"] = b.HISTORICAL_APPROVALS[
                next(k for k in b.HISTORICAL_APPROVALS if k != name)
            ]
        else:
            approval["approved"] = False
        write(path, approval)
    baseline_calls = []
    monkeypatch.setattr(b.f, "baseline", lambda *_: baseline_calls.append(True))
    with pytest.raises(b.h.RefusalError):
        REAL_HISTORY(env.original, env.settings, env.policy)
    assert baseline_calls == []
    if fault == "wrong-file":
        with pytest.raises(b.h.RefusalError):
            b._history_files(env.original)
    else:
        with pytest.raises(b.h.RefusalError):
            b._history_check(env.packet)
