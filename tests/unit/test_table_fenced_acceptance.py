"""Trusted maintenance invariants; no Azure/provider access or historic replay."""

from __future__ import annotations

import argparse
import asyncio
import copy
import importlib.util
import io
import json
import signal
import sys
import zlib
from datetime import UTC
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from packaging.requirements import Requirement

from tests.unit.test_table_production_acceptance import app, values

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/quality"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location(
    "table_fenced_acceptance", SCRIPTS / "table_fenced_acceptance.py"
)
assert SPEC and SPEC.loader
f = importlib.util.module_from_spec(SPEC)
sys.modules["table_fenced_acceptance"] = f
SPEC.loader.exec_module(f)


def synthetic_policy():
    return {
        "schema": "operator-policy-v1",
        "currency": "USD",
        "limit_usd": 0.3,
        "retained_prior_usd": 0.0,
        "historical_unknown_usd": 0.5,
        "predecessor": None,
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("limit_usd", 0),
        ("limit_usd", True),
        ("retained_prior_usd", -1),
        ("historical_unknown_usd", float("inf")),
        ("limit_usd", 10**1000),
        ("currency", "CAD"),
        ("schema", "unknown"),
    ],
)
def test_operator_policy_rejects_invalid_financial_contract(field, value):
    policy = synthetic_policy()
    policy[field] = value
    with pytest.raises(f.h.RefusalError):
        f.validate_operator_policy(policy)


def test_retained_liability_requires_predecessor():
    policy = synthetic_policy()
    policy["retained_prior_usd"] = 0.01
    with pytest.raises(f.h.RefusalError):
        f.validate_operator_policy(policy)


@pytest.mark.parametrize("raw", [b'{"schema":1,"schema":2}', b'{"limit_usd":NaN}'])
def test_local_policy_rejects_duplicate_and_nonfinite_json(tmp_path, raw):
    path = tmp_path / "operator-policy.local.json"
    path.write_bytes(raw)
    path.chmod(0o600)
    tmp_path.chmod(0o700)
    with pytest.raises(f.h.RefusalError):
        f.load_operator_policy(path)


def test_local_policy_must_be_private_and_ignored(tmp_path):
    path = tmp_path / "operator-policy.json"
    path.write_text(json.dumps(synthetic_policy()))
    path.chmod(0o600)
    tmp_path.chmod(0o700)
    with pytest.raises(f.h.RefusalError):
        f.load_operator_policy(path)
    path = path.rename(tmp_path / "operator-policy.local.json")
    path.chmod(0o644)
    with pytest.raises(f.h.RefusalError):
        f.load_operator_policy(path)


def test_frozen_policy_digest_cannot_be_reinterpreted():
    policy = synthetic_policy()
    packet = {"operator_policy": policy, "operator_policy_sha256": f.h.digest(policy)}
    assert f.packet_operator_policy(packet) == policy
    packet["operator_policy"]["limit_usd"] += 1
    with pytest.raises(f.h.RefusalError):
        f.packet_operator_policy(packet)


def test_missing_policy_stops_before_external_work(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "STATE_ROOT", tmp_path)
    path = tmp_path / "run"
    path.mkdir(mode=0o700)
    calls = []
    monkeypatch.setattr(f, "AllRevisionsAzure", lambda *_: calls.append(True))
    with pytest.raises(f.h.RefusalError, match="policy path required"):
        f.prepare(argparse.Namespace(directory=str(path)))
    assert not calls


USAGE = {
    "input_tokens": 8,
    "output_tokens": 2,
    "total_tokens": 10,
    "input_tokens_details": {"cached_tokens": 4},
}


def immediate_exec(function, *args, packet=None, **kwargs):
    if packet is not None:
        f.effect_current(packet)
    return function(*args, **kwargs)


def remote_records(path, packet, prefix, mode, *, nonce=None, extra=None):  # noqa: PLR0913 -- Complete mocked transport boundary.
    nonce = nonce or f.uuid.uuid4().hex
    start = {
        "kind": "start",
        "nonce": nonce,
        "pid": 100,
        "start": "ticks",
        "boot": packet["instance"]["boot_id"],
        "app_start": packet["instance"]["process_start_ticks"],
        "utc": f.time.time(),
    }
    fields = {
        "calibrate": [{"kind": "ready", "status": 200, "ready": True}],
        "case": [{"kind": "http", "status": 200}, {"kind": "terminal", "usage": USAGE}],
        "manifest": [
            {"kind": "manifest", "files": {"source.py": "hash"}, "versions": {"example": "1.0"}}
        ],
        "probe": [{"kind": "probe", "exited": True, "survivors": []}],
    }
    records = [
        start,
        *[{"nonce": nonce, **item} for item in fields[mode]],
        {"kind": "done", "nonce": nonce, "ok": True, "clean_eof": True},
    ]
    loader = {
        "kind": "loader",
        "nonce": nonce,
        "ready": True,
        "source_sha256": f.hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest(),
    }
    f.h.create(path / f"{prefix}-loader.json", loader)
    payload = f.remote_payload(f.remote_options(packet, nonce, mode, extra or {}))
    f.h.create(
        path / f"{prefix}-transfer.json",
        {
            "nonce": nonce,
            "source_sha256": loader["source_sha256"],
            "payload_sha256": f.hashlib.sha256(payload).hexdigest(),
            "bytes_sent": len(payload),
            "ready_sha256": f.artifact_hash(path / f"{prefix}-loader.json"),
            "started": f.time.time(),
            "completed": f.time.time(),
        },
    )
    for record in records:
        f.h.create(path / f"{prefix}-{record['kind']}.json", record)
    f.h.create(
        path / f"{prefix}-cli-closed.json",
        {
            "nonce": nonce,
            "exit_code": 0,
            "natural": True,
            "done_sha256": f.artifact_hash(path / f"{prefix}-done.json"),
        },
    )
    return records


def persisted_remote(path, packet, prefix, mode, extra=None):
    records = remote_records(path, packet, prefix, mode, extra=extra)
    child = records[0]
    remote_records(
        path,
        packet,
        prefix + "-exit",
        "probe",
        extra={
            "target-pid": child["pid"],
            "target-start": child["start"],
            "target-boot": child["boot"],
            "target-nonce": child["nonce"],
        },
    )
    f.h.create(
        path / f"{prefix}-exit-verified.json",
        {
            **f.run_binding(packet),
            "instance": f.instance_binding(packet["instance"]),
            "child_sha256": f.artifact_hash(path / f"{prefix}-start.json"),
            "target": {key: child[key] for key in ("pid", "start", "boot", "nonce")},
            "probe_sha256": {
                kind: f.artifact_hash(path / f"{prefix}-exit-{kind}.json")
                for kind in ("loader", "transfer", "start", "probe", "done", "cli-closed")
            },
            "sent": child["utc"],
            "received": f.time.time(),
        },
    )
    return records


def snapshot():
    return {
        "revision": "old",
        "replica": "replica",
        "container": "router",
        "generation": ["replica", "container", 0],
        "boot_id": "boot",
        "process_start_ticks": "100",
        "ready": True,
        "environment_sha256": {"config": "hash"},
        "request_counters": [],
        "admin": {
            "config": {"retry_attempts": 0},
            "models": {"one": {}, "two": {}},
            "model_aliases": {},
            "credit_groups": {
                name: {
                    "policy": "same",
                    "live": {
                        "estimated_remaining_usd": 100.0,
                        "current_cycle_start_utc": "2026-11-01T00:00:00+00:00",
                        "next_reset_utc": "2099-01-01T00:00:00+00:00",
                        "debited_usd_total": 0.0,
                        "recovered_debit_usd_total": 0.0,
                        "active_reservations": 0,
                        "reserved_inflight_usd": 0.0,
                    },
                }
                for name in ("one", "two")
            },
        },
    }


@pytest.fixture
def capsule(monkeypatch, tmp_path):
    path = tmp_path / "run"
    path.mkdir(mode=0o700)
    monkeypatch.setattr(f, "STATE_ROOT", tmp_path)
    config = values()
    config["FOUNDRY_RETRY_ATTEMPTS"] = "0"
    current = app()
    current["properties"]["template"]["scale"]["minReplicas"] = 1
    state = SimpleNamespace(
        path=path,
        app=current,
        snapshot=snapshot(),
        calls=[],
        remotes=[],
        settings=f.h.settings_from(config),
    )
    pins = {
        name: {"reference": "synthetic-version-pinned", "sha256": "fixed"}
        for name in (
            "FOUNDRY_BACKENDS_JSON",
            "FOUNDRY_CLIENT_API_KEYS_JSON",
            "FOUNDRY_ADMIN_API_KEYS_JSON",
        )
    }

    class Azure:
        def __init__(self, *_args):
            pass

        def show(self):
            return copy.deepcopy(state.app)

        def run(self, args):
            state.calls.append(args)
            if args[1:3] == ["--method", "patch"]:
                body_file = Path(args[args.index("--body") + 1][1:])
                assert body_file.with_name(
                    body_file.name.replace("-proposal", "-consumed")
                ).exists()
                body = json.loads(body_file.read_text())["properties"]
                if "configuration" in body:
                    state.app["properties"]["configuration"]["ingress"] = body["configuration"][
                        "ingress"
                    ]
                else:
                    state.app["properties"]["template"] = body["template"]
                return {}
            return copy.deepcopy(state.app)

        def writers(self, *, allow_none=False):
            assert allow_none
            return (
                []
                if state.app["properties"]["template"]["scale"]["minReplicas"] == 0
                else [
                    {
                        "revision": state.app["properties"]["latestReadyRevisionName"],
                        "properties": {"containers": [{"ready": True, "started": True}]},
                    }
                ]
            )

        def app_command(self, args):
            assert args[:2] == ["revision", "restart"]
            assert (path / "restart-consumed.json").exists()
            state.calls.append(args)
            state.snapshot["process_start_ticks"] = "200"
            state.snapshot["generation"] = ["replica", "replacement", 1]
            state.snapshot["request_counters"] = []
            return {}

    def remote(_azure, _packet, _target_path, prefix, mode, **extra):
        state.remotes.append(mode)
        if mode == "case":
            assert (path / (prefix + "-consumed.json")).exists()
            model = extra["model"]
            debit = f.usage_cost(USAGE, model, state.settings.pricing)
            live = state.snapshot["admin"]["credit_groups"][model]["live"]
            live["estimated_remaining_usd"] -= debit
            live["debited_usd_total"] += debit
            key = f'foundry_router_requests_total{{model="{model}",backend="{model}",status="200"}}'
            counts = dict(line.rsplit(" ", 1) for line in state.snapshot["request_counters"])
            counts[key] = str(int(counts.get(key, 0)) + 1)
            state.snapshot["request_counters"] = [k + " " + v for k, v in sorted(counts.items())]
        return persisted_remote(_target_path, _packet, prefix, mode, extra)

    async def public(_origin):
        return {"status": 403, "body_sha256": "hash"}

    monkeypatch.setattr(f, "AllRevisionsAzure", Azure)
    monkeypatch.setattr(f.h, "resolve", lambda *_: (config, pins))
    monkeypatch.setattr(f.h, "verify_environment", lambda *_: None)
    monkeypatch.setattr(f.h, "dedicated_resources", lambda *_: {"dedicated": "resource"})
    monkeypatch.setattr(f.h, "local_snapshot", lambda *_: copy.deepcopy(state.snapshot))
    monkeypatch.setattr(f, "paced_exec", immediate_exec)
    monkeypatch.setattr(f, "source_binding", lambda: {"source": "fixed"})
    monkeypatch.setattr(f, "runtime_sources", lambda: {"source.py": "hash"})
    monkeypatch.setattr(f, "requirements", lambda: [Requirement("example>=1")])
    monkeypatch.setattr(f, "remote", remote)
    monkeypatch.setattr(f, "public_status", public)
    monkeypatch.setattr(f.time, "sleep", lambda *_: None)
    policy_path = tmp_path / "operator-policy.local.json"
    f.h.create(policy_path, synthetic_policy())
    args = argparse.Namespace(
        operator_policy=str(policy_path),
        directory=str(path),
        subscription="synthetic",
        resource_group="test-rg",
        app="test",
        production_resource_group="prod-rg",
        production_app="prod",
    )
    f.prepare(args)
    packet = f.r.read(path / "prepared.json")
    approval = path / "approval.json"
    f.h.create(
        approval,
        {
            "approved": True,
            "packet_sha256": f.h.digest(packet),
            "operations": [
                "fence",
                "calibrate",
                "restart",
                "retire",
                *[f"case:{n}" for n in range(4)],
            ],
        },
    )
    state.args = argparse.Namespace(
        directory=str(path), approval=str(approval), index=None, stage="fence"
    )
    return state


def stage(state, name, index=None):
    state.args.stage, state.args.index = name, index
    f.execute(state.args)


def test_pacing_waits_before_first_and_from_actual_finish(monkeypatch):
    clock = SimpleNamespace(now=100.0)
    starts, waits = [], []
    monkeypatch.setattr(f, "LAST_EXEC_FINISHED", None)
    monkeypatch.setattr(f.time, "monotonic", lambda: clock.now)

    def sleep(seconds):
        waits.append(seconds)
        clock.now += seconds

    def invoke():
        starts.append(clock.now)
        clock.now += 7
        return "result"

    monkeypatch.setattr(f.time, "sleep", sleep)
    assert f.paced_exec(invoke) == "result"
    assert f.paced_exec(invoke) == "result"
    assert starts == [130, 167]
    assert waits == [30, 30]
    assert f.LAST_EXEC_FINISHED == 174


def test_failed_exec_is_not_replayed_and_still_starts_backoff(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    starts = []
    monkeypatch.setattr(f, "LAST_EXEC_FINISHED", None)
    monkeypatch.setattr(f.time, "monotonic", lambda: clock.now)

    def sleep(seconds):
        clock.now += seconds

    def fail():
        starts.append(clock.now)
        clock.now += 4
        raise f.h.RefusalError("429; no retry")

    monkeypatch.setattr(f.time, "sleep", sleep)
    with pytest.raises(f.h.RefusalError):
        f.paced_exec(fail)
    assert starts == [30]
    assert f.LAST_EXEC_FINISHED == 34
    assert f.paced_exec(lambda: clock.now) == 64


def test_expiry_after_pacing_wait_prevents_dispatch(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    calls = []
    monkeypatch.setattr(f, "LAST_EXEC_FINISHED", None)
    monkeypatch.setattr(f.time, "monotonic", lambda: clock.now)
    monkeypatch.setattr(f.time, "time", lambda: clock.now)
    monkeypatch.setattr(f, "source_binding", lambda: {"fixed": "source"})

    def sleep(seconds):
        clock.now += seconds

    monkeypatch.setattr(f.time, "sleep", sleep)
    with pytest.raises(f.h.RefusalError, match="Effect packet expired"):
        f.paced_exec(
            lambda: calls.append("dispatch"),
            packet={"expires": 29, "source_binding": {"fixed": "source"}},
        )
    assert calls == []


@pytest.mark.parametrize("offset", [599, 600, 601])
def test_next_reset_must_strictly_exceed_expiry_plus_ten_minutes(offset):
    snap = snapshot()
    expires = int(f.time.time()) + f.PACKET_SECONDS
    snap["admin"]["credit_groups"]["one"]["live"]["next_reset_utc"] = f.datetime.fromtimestamp(
        expires + offset, UTC
    ).isoformat()
    if offset <= 600:
        with pytest.raises(f.h.RefusalError, match="canonical reset"):
            f.cycle_guard(snap, expires)
    else:
        f.cycle_guard(snap, expires)


@pytest.mark.parametrize("reset", [None, "bad", "2099-01-01T00:00:00"])
def test_missing_malformed_or_naive_reset_refused(reset):
    snap = snapshot()
    snap["admin"]["credit_groups"]["one"]["live"]["next_reset_utc"] = reset
    with pytest.raises(f.h.RefusalError):
        f.cycle_guard(snap, f.time.time() + f.PACKET_SECONDS)


def test_one_hour_packet_and_near_reset_load_guard(capsule):
    path = capsule.path / "prepared.json"
    packet = f.r.read(path)
    assert packet["expires"] - packet["created"] == 3600
    packet["instance"]["admin"]["credit_groups"]["two"]["live"]["next_reset_utc"] = (
        f.datetime.fromtimestamp(packet["expires"], UTC).isoformat()
    )
    path.write_text(json.dumps(packet))
    approval = f.r.read(capsule.path / "approval.json")
    approval["packet_sha256"] = f.h.digest(packet)
    (capsule.path / "approval.json").write_text(json.dumps(approval))
    before = list(capsule.calls)
    with pytest.raises(f.h.RefusalError, match="canonical reset"):
        stage(capsule, "fence")
    assert capsule.calls == before


def adopt_packet(capsule):
    capsule.app["properties"]["configuration"]["ingress"]["ipSecurityRestrictions"] = copy.deepcopy(
        f.DENY
    )
    path = capsule.path / "prepared.json"
    packet = f.r.read(path)
    packet["original_ingress"] = copy.deepcopy(
        capsule.app["properties"]["configuration"]["ingress"]
    )
    path.write_text(json.dumps(packet))
    approval = f.r.read(capsule.path / "approval.json")
    approval["packet_sha256"] = f.h.digest(packet)
    (capsule.path / "approval.json").write_text(json.dumps(approval))


def test_exact_existing_deny_is_consumed_and_verified_without_patch(capsule):
    adopt_packet(capsule)
    stage(capsule, "fence")
    assert f.r.read(capsule.path / "fence-consumed.json")["operation"] == "adopt-existing-deny"
    assert f.r.read(capsule.path / "fence-passed.json")["fence_operation"] == "adopt-existing-deny"
    assert not any(call[1:3] == ["--method", "patch"] for call in capsule.calls)
    assert not (capsule.path / "fence-proposal.json").exists()
    with pytest.raises(f.h.RefusalError, match="already consumed"):
        stage(capsule, "fence")


def test_failed_existing_deny_verification_preserves_consumption(capsule, monkeypatch):
    adopt_packet(capsule)

    def fail(*_args, **_kwargs):
        raise f.h.RefusalError("unverified DENY")

    monkeypatch.setattr(f, "denial", fail)
    with pytest.raises(f.h.RefusalError):
        stage(capsule, "fence")
    assert (capsule.path / "fence-consumed.json").exists()
    assert not (capsule.path / "fence-passed.json").exists()
    with pytest.raises(f.h.RefusalError, match="already consumed"):
        stage(capsule, "fence")
    assert not any(call[1:3] == ["--method", "patch"] for call in capsule.calls)


def test_restart_snapshot_failure_is_not_retried(capsule, monkeypatch):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    for index in range(4):
        stage(capsule, "case", index)
    previous = f.h.local_snapshot
    failures = []

    def snapshot_once(*args):
        if (capsule.path / "restart-consumed.json").exists():
            failures.append("429")
            raise f.h.RefusalError("429; no retry")
        return previous(*args)

    monkeypatch.setattr(f.h, "local_snapshot", snapshot_once)
    with pytest.raises(f.h.RefusalError, match="429"):
        stage(capsule, "restart")
    assert failures == ["429"]
    assert (capsule.path / "restart-consumed.json").exists()
    assert not (capsule.path / "restart-passed.json").exists()
    assert sum(call[:2] == ["revision", "restart"] for call in capsule.calls) == 1


def test_snapshot_and_collector_share_one_pacing_boundary(monkeypatch, tmp_path):
    calls = []
    packet = {
        "instance": snapshot(),
        "expires": f.time.time() + 100,
        "source_binding": f.source_binding(),
        "subscription": "s",
        "resource_group": "r",
        "app": "a",
    }

    def paced(function, *args, packet=None, **kwargs):
        if packet is not None:
            f.effect_current(packet)
        calls.append(function)
        return function(*args, **kwargs)

    def snapshot_exec(*_args):
        return snapshot()

    def stopped_collector(*_args, **_kwargs):
        raise f.h.RefusalError("unknown remote result")

    monkeypatch.setattr(f, "paced_exec", paced)
    monkeypatch.setattr(f.h, "local_snapshot", snapshot_exec)
    monkeypatch.setattr(f, "collect", stopped_collector)
    f.local_snapshot(None, {}, packet)
    with pytest.raises(f.h.RefusalError):
        f.remote(None, packet, tmp_path, "one", "calibrate")
    assert calls == [snapshot_exec, stopped_collector]


def test_entire_one_use_lifecycle_without_replay(capsule):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    for index in range(4):
        stage(capsule, "case", index)
    stage(capsule, "restart")
    stage(capsule, "retire")
    assert capsule.remotes.count("case") == 4
    assert capsule.app["properties"]["configuration"]["ingress"]["ipSecurityRestrictions"] == f.DENY
    assert capsule.app["properties"]["template"]["scale"]["minReplicas"] == 0
    assert f.r.read(capsule.path / "retire-passed.json")["finance_after_retire"] == "not_observed"
    with pytest.raises(f.h.RefusalError):
        stage(capsule, "case", 0)
    with pytest.raises((FileExistsError, f.h.RefusalError)):
        stage(capsule, "restart")
    assert all("allow" not in json.dumps(call).lower() for call in capsule.calls)


def test_paid_failure_consumes_slot_and_blocks_next(capsule, monkeypatch):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    original = f.remote

    def fail(*args, **kwargs):
        if args[4] == "case":
            raise f.h.RefusalError("unknown remote result")
        return original(*args, **kwargs)

    monkeypatch.setattr(f, "remote", fail)
    with pytest.raises(f.h.RefusalError):
        stage(capsule, "case", 0)
    assert (capsule.path / "case-0-consumed.json").exists()
    for index in (0, 1):
        with pytest.raises((f.h.RefusalError, FileNotFoundError)):
            stage(capsule, "case", index)


def test_failed_durable_consume_never_executes(capsule, monkeypatch):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    original = f.h.create

    def fail(path, data):
        if path.name == "case-0-consumed.json":
            raise OSError("fsync failed")
        return original(path, data)

    monkeypatch.setattr(f.h, "create", fail)
    with pytest.raises(OSError):
        stage(capsule, "case", 0)
    assert "case" not in capsule.remotes


@pytest.mark.parametrize("name,index", [("case", 0), ("restart", None), ("retire", None)])
def test_partial_approval_never_reaches_context_or_effects(capsule, monkeypatch, name, index):
    before = list(capsule.calls)
    verdict = f.r.read(capsule.path / "approval.json")
    verdict["operations"] = ["fence", "calibrate"]
    (capsule.path / "approval.json").write_text(json.dumps(verdict))

    def forbidden_context(_packet):
        pytest.fail("Unapproved operation reached Azure context")

    monkeypatch.setattr(f, "context", forbidden_context)
    with pytest.raises(f.h.RefusalError, match="Explicit operation approval"):
        stage(capsule, name, index)
    assert capsule.calls == before
    assert capsule.remotes == ["manifest"]


@pytest.mark.parametrize("operations", [None, {}, [], ["fence", "fence"], ["unknown"], [1]])
def test_missing_ambiguous_or_unknown_operation_approval_rejected(capsule, operations):
    before = list(capsule.calls)
    verdict = f.r.read(capsule.path / "approval.json")
    verdict["operations"] = operations
    (capsule.path / "approval.json").write_text(json.dumps(verdict))
    with pytest.raises(f.h.RefusalError, match="Explicit operation approval"):
        stage(capsule, "fence")
    assert capsule.calls == before


def test_exact_packet_approval_names_each_paid_case(capsule):
    verdict = f.r.read(capsule.path / "approval.json")
    verdict["operations"] = ["fence", "calibrate", "case:0"]
    (capsule.path / "approval.json").write_text(json.dumps(verdict))
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    stage(capsule, "case", 0)
    with pytest.raises(f.h.RefusalError, match="Explicit operation approval"):
        stage(capsule, "case", 1)
    assert capsule.remotes.count("case") == 1


@pytest.mark.parametrize(
    "artifact",
    [
        "calibration-consumed",
        "calibration-loader",
        "calibration-transfer",
        "calibration-start",
        "calibration-ready",
        "calibration-done",
        "calibration-exit-probe",
        "calibration-exit-loader",
        "calibration-exit-transfer",
        "calibration-exit-verified",
        "calibration-cli-closed",
        "calibration-exit-cli-closed",
    ],
)
def test_calibration_requires_consumption_observations_and_independent_exit(capsule, artifact):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    (capsule.path / f"{artifact}.json").unlink()
    before = list(capsule.remotes)
    with pytest.raises((FileNotFoundError, f.h.RefusalError)):
        stage(capsule, "case", 0)
    assert capsule.remotes == before
    assert not (capsule.path / "case-0-consumed.json").exists()


@pytest.mark.parametrize("artifact", ["calibration-consumed", "calibration-passed"])
def test_copied_calibration_packet_receipt_cannot_start_first_case(capsule, artifact):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    path = capsule.path / f"{artifact}.json"
    record = f.r.read(path)
    record["packet_sha256"] = "copied-from-another-packet"
    path.write_text(json.dumps(record))
    with pytest.raises(f.h.RefusalError):
        stage(capsule, "case", 0)
    assert "case" not in capsule.remotes


@pytest.mark.parametrize(
    "artifact",
    [
        "consumed",
        "loader",
        "transfer",
        "start",
        "http",
        "terminal",
        "done",
        "exit-probe",
        "exit-loader",
        "exit-transfer",
        "exit-verified",
        "cli-closed",
        "exit-cli-closed",
    ],
)
def test_prior_case_requires_complete_receipt_chain(capsule, artifact):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    stage(capsule, "case", 0)
    (capsule.path / f"case-0-{artifact}.json").unlink()
    before = list(capsule.remotes)
    with pytest.raises((FileNotFoundError, f.h.RefusalError)):
        stage(capsule, "case", 1)
    assert capsule.remotes == before
    assert not (capsule.path / "case-1-consumed.json").exists()


@pytest.mark.parametrize(
    "field",
    [
        "packet_sha256",
        "index",
        "case_sha256",
        "body_sha256",
        "consumed_sha256",
        "previous_receipt_sha256",
        "usage",
        "debit_usd",
        "before",
        "after",
    ],
)
def test_prior_passed_receipt_revalidates_identity_continuity_and_finance(capsule, field):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    stage(capsule, "case", 0)
    path = capsule.path / "case-0-passed.json"
    record = f.r.read(path)
    if field == "usage":
        record[field] = {**USAGE, "output_tokens": 3, "total_tokens": 11}
    elif field == "debit_usd":
        record[field] = 1
    elif field in ("before", "after"):
        record[field]["request_counters"] = ["unexpected 1"]
    else:
        record[field] = "altered"
    path.write_text(json.dumps(record))
    with pytest.raises(f.h.RefusalError):
        stage(capsule, "case", 1)
    assert capsule.remotes.count("case") == 1


def test_restart_revalidates_every_case_exit_before_effect(capsule):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    for index in range(4):
        stage(capsule, "case", index)
    (capsule.path / "case-0-exit-verified.json").unlink()
    with pytest.raises(f.h.RefusalError):
        stage(capsule, "restart")
    assert not (capsule.path / "restart-consumed.json").exists()
    assert not any(call[:2] == ["revision", "restart"] for call in capsule.calls)


@pytest.mark.parametrize("artifact", ["case-0-transfer", "case-0-exit-transfer"])
def test_changed_transport_payload_or_argv_cannot_advance_chain(capsule, artifact):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    stage(capsule, "case", 0)
    path = capsule.path / f"{artifact}.json"
    transfer = f.r.read(path)
    transfer["payload_sha256"] = "different-argv-or-program"
    path.write_text(json.dumps(transfer))
    with pytest.raises(f.h.RefusalError, match="Loader transfer receipt binding"):
        stage(capsule, "case", 1)
    assert capsule.remotes.count("case") == 1


@pytest.mark.parametrize("artifact", ["case-0-cli-closed", "case-0-exit-cli-closed"])
@pytest.mark.parametrize(
    "field,value",
    [("nonce", "different"), ("exit_code", 1), ("natural", False), ("done_sha256", "copied")],
)
def test_wrong_or_forced_cli_closure_cannot_advance_receipt_chain(capsule, artifact, field, value):
    stage(capsule, "fence")
    stage(capsule, "calibrate")
    stage(capsule, "case", 0)
    path = capsule.path / f"{artifact}.json"
    closed = f.r.read(path)
    closed[field] = value
    path.write_text(json.dumps(closed))
    with pytest.raises(f.h.RefusalError, match="CLI closure receipt"):
        stage(capsule, "case", 1)
    assert capsule.remotes.count("case") == 1


@pytest.mark.parametrize(
    "change", ["source", "config", "secret", "body", "expiry", "approval", "budget"]
)
def test_bound_packet_and_current_configuration_drift_stops(capsule, monkeypatch, change):
    if change == "source":
        monkeypatch.setattr(f, "source_binding", lambda: {"source": "changed"})
    elif change == "config":
        capsule.app["properties"]["template"]["scale"]["maxReplicas"] = 2
    elif change == "secret":
        monkeypatch.setattr(f.h, "resolve", lambda *_: (values(), {}))
    else:
        packet = f.r.read(capsule.path / "prepared.json")
        if change == "body":
            packet["body_hashes"] = []
        elif change == "expiry":
            packet["expires"] = 0
        elif change == "budget":
            packet["limit_usd"] = 1
        (capsule.path / "prepared.json").write_text(json.dumps(packet))
        if change != "approval":
            (capsule.path / "approval.json").write_text(
                json.dumps(
                    {"approved": True, "packet_sha256": f.h.digest(packet), "operations": ["fence"]}
                )
            )
        else:
            (capsule.path / "approval.json").write_text("{}")
    with pytest.raises(f.h.RefusalError):
        stage(capsule, "fence")
    assert not (capsule.path / "fence-consumed.json").exists()


@pytest.mark.parametrize(
    "field", ["remaining", "reserve", "cycle", "request", "identity", "policy", "config"]
)
def test_canonical_state_or_unexplained_activity_rejected(field):
    before, after = snapshot(), snapshot()
    group = after["admin"]["credit_groups"]["one"]
    if field == "remaining":
        group["live"]["estimated_remaining_usd"] -= 1
    elif field == "reserve":
        group["live"]["active_reservations"] = 1
    elif field == "cycle":
        group["live"]["current_cycle_start_utc"] = "changed"
    elif field == "request":
        after["request_counters"] = ["unexpected 1"]
    elif field == "identity":
        after["process_start_ticks"] = "different"
    elif field == "policy":
        group["policy"] = "changed"
    else:
        after["environment_sha256"] = {}
    with pytest.raises(f.h.RefusalError):
        f.stable(before, after)


def test_tiny_observational_inflight_does_not_refund():
    snap = snapshot()
    live = snap["admin"]["credit_groups"]["one"]["live"]
    live["reserved_inflight_usd"] = 2e-15
    f.accounts(snap)
    assert live["reserved_inflight_usd"] == 2e-15


@pytest.mark.parametrize(
    "record",
    [
        {"kind": "error", "code": "remote_failed"},
        {"kind": "ready", "status": 200, "ready": False},
        {"kind": "http", "status": 429},
        {"kind": "probe", "exited": False, "survivors": []},
        {"kind": "probe", "exited": True, "survivors": [100]},
        {"kind": "done", "ok": True, "clean_eof": False},
        {"kind": "start", "pid": 1, "start": "1", "boot": "b", "app_start": "2", "utc": 1.0},
        {"kind": "unknown"},
        {"kind": "http", "status": 200, "secret": "must reject"},
    ],
)
def test_remote_refusals_and_strict_schemas(record):
    with pytest.raises(f.h.RefusalError):
        f.observation(json.dumps({"nonce": "n", **record}).encode(), "n")


@pytest.mark.parametrize(
    "kind,fields",
    [
        ("start", {"pid": 100, "start": "1", "boot": "b", "app_start": "2", "utc": 1.0}),
        ("terminal", {"usage": USAGE}),
        ("ready", {"status": 200, "ready": True}),
        ("probe", {"exited": True, "survivors": []}),
        ("done", {"ok": True, "clean_eof": True}),
    ],
)
def test_valid_remote_observations(kind, fields):
    assert (
        f.observation(json.dumps({"nonce": "n", "kind": kind, **fields}).encode(), "n")["kind"]
        == kind
    )


@pytest.mark.parametrize("payload", [b"invalid", b"[]", b'{"nonce":"wrong"}', b"x" * 65537])
def test_invalid_remote_transport_never_becomes_a_receipt(payload):
    with pytest.raises(f.h.RefusalError):
        f.observation(payload, "n")


def test_manifest_sources_and_dependency_constraints(monkeypatch):
    assert f.source_binding()
    assert f.runtime_sources()
    assert f.requirements()
    monkeypatch.setattr(f, "runtime_sources", lambda: {"a": "hash"})
    monkeypatch.setattr(f, "requirements", lambda: [Requirement("example>=2")])
    with pytest.raises(f.h.RefusalError):
        f.validate_manifest({"files": {}, "versions": {}})
    with pytest.raises(f.h.RefusalError):
        f.validate_manifest({"files": {"a": "hash"}, "versions": {"example": "1"}})
    f.validate_manifest({"files": {"a": "hash"}, "versions": {"example": "2"}})


def test_command_is_fixed_quoted_and_bounded():
    nonce = "a" * 32
    command = f.remote_command(
        {"mode": "case", "nonce": nonce, "model": "literal `no-shell` $(no-shell)"}
    )
    assert command.startswith('python -c "') and nonce in command
    assert "--nonce " + nonce in command
    assert "literal" not in command
    assert len(command.encode()) < f.MAX_COMMAND_BYTES
    assert len(f.quote_plus(command).encode()) < f.MAX_COMMAND_BYTES
    with pytest.raises(f.h.RefusalError):
        f.remote_payload({"nonce": nonce, "model": "x" * (f.MAX_ARG_BYTES + 1)})
    with pytest.raises(f.h.RefusalError):
        f.remote_command({"nonce": "bad nonce"})


def frame_envelope(envelope):
    packed = f.base64.b64encode(zlib.compress(json.dumps(envelope).encode()))
    return (
        b"\n".join(packed[n : n + f.FRAME_BYTES] for n in range(0, len(packed), f.FRAME_BYTES))
        + b"\n.\n"
    )


def load_fixture(monkeypatch, payload, *, nonce="n", expected=None):
    events = []

    class Input(io.BytesIO):
        def readline(self, size=-1):
            assert events[:2] == ["signal", 10]
            events.append("read")
            return super().readline(size)

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "-c",
            "--nonce",
            nonce,
            "--source-sha256",
            expected or f.hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest(),
        ],
    )
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=Input(payload)))
    monkeypatch.setattr(signal, "signal", lambda *_: events.append("signal"))
    monkeypatch.setattr(signal, "alarm", events.append)
    namespace = {"__name__": "fixture"}
    exec(compile(f.LOADER_PROGRAM, "fixed_loader", "exec"), namespace)
    return namespace, events


def test_loader_round_trips_fixed_program_and_literal_argv_after_early_alarm(monkeypatch, capsys):
    options = {
        "nonce": "n",
        "mode": "manifest",
        "packages": '["httpx", "pydantic"]',
        "model": 'literal "quote" `no-shell` $(no-shell)',
    }
    payload = f.remote_payload(options)
    assert payload.endswith(b"\n.\n")
    assert all(len(line) <= f.FRAME_BYTES for line in payload.splitlines())
    namespace, events = load_fixture(monkeypatch, payload)
    assert namespace["program"] == f.REMOTE_PROGRAM
    assert namespace["opts"] == {"--" + key: value for key, value in options.items()}
    assert events[:2] == ["signal", f.LOADER_SECONDS]
    assert json.loads(capsys.readouterr().out.split(f.PREFIX.decode())[1])["kind"] == "loader"


@pytest.mark.parametrize(
    "change",
    [
        "program",
        "nonce",
        "extra",
        "argv_type",
        "arg_type",
        "oversized_arg",
        "duplicate",
        "even_argv",
        "decompression",
    ],
)
def test_loader_rejects_envelope_drift_before_runtime_start(monkeypatch, capsys, change):
    envelope = {"program": f.REMOTE_PROGRAM, "argv": ["-c", "--nonce", "n"]}
    if change == "program":
        envelope["program"] += "\nraise AssertionError('must not execute')"
    elif change == "nonce":
        envelope["argv"][-1] = "different"
    elif change == "extra":
        envelope["extra"] = "unexpected"
    elif change == "argv_type":
        envelope["argv"] = "not a list"
    elif change == "arg_type":
        envelope["argv"][-1] = 1
    elif change == "oversized_arg":
        envelope["argv"] += ["--model", "x" * (f.MAX_ARG_BYTES + 1)]
    elif change == "duplicate":
        envelope["argv"] += ["--nonce", "n"]
    elif change == "even_argv":
        envelope["argv"].append("unpaired")
    else:
        envelope["extra"] = "x" * f.MAX_ENVELOPE_BYTES
    with pytest.raises(ValueError):
        load_fixture(monkeypatch, frame_envelope(envelope))
    assert '"kind": "start"' not in capsys.readouterr().out


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b".\n",
        b"!bad!\n.\n",
        b"x" * 769 + b"\n.\n",
        b"A\n" * 16385 + b".\n",
        b"YWJj",
        b"YWJj\n.\n",
    ],
)
def test_loader_rejects_truncated_malformed_or_overbound_frames(monkeypatch, payload):
    with pytest.raises((ValueError, zlib.error)):
        load_fixture(monkeypatch, payload)


@pytest.mark.parametrize("change", ["truncated", "trailing"])
def test_loader_rejects_incomplete_or_trailing_compressed_stream(monkeypatch, change):
    raw = json.dumps({"program": f.REMOTE_PROGRAM, "argv": ["-c", "--nonce", "n"]}).encode()
    packed = zlib.compress(raw)
    packed = packed[:-2] if change == "truncated" else packed + b"trailing"
    encoded = f.base64.b64encode(packed)
    payload = (
        b"\n".join(encoded[n : n + f.FRAME_BYTES] for n in range(0, len(encoded), f.FRAME_BYTES))
        + b"\n.\n"
    )
    with pytest.raises(ValueError):
        load_fixture(monkeypatch, payload)


def test_local_payload_refuses_aggregate_capacity_before_exec():
    options = {
        f"k{i}": "".join(f.hashlib.sha256(f"{i}:{j}".encode()).hexdigest() for j in range(32))
        for i in range(16)
    }
    with pytest.raises(f.h.RefusalError, match="payload capacity"):
        f.remote_payload(options)
    with pytest.raises(f.h.RefusalError, match="argv capacity"):
        f.remote_payload({str(i): "x" for i in range(17)})


@pytest.fixture
def transport_collector(monkeypatch, tmp_path):
    state = SimpleNamespace(
        sent=bytearray(),
        clock=0.0,
        cbreak_after=1,
        cbreak_checks=0,
        read_count=0,
        block_writes=0,
        short_write=7,
        closes=[],
        signals=[],
        records=[],
        terminal_emitted=False,
        trailing=[],
        cli_closed=False,
        exit_code=0,
        hang=False,
        no_eof=False,
    )
    loader = {
        "kind": "loader",
        "nonce": "n",
        "ready": True,
        "source_sha256": f.hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest(),
    }
    state.early = [f.PREFIX + json.dumps(loader).encode() + b"\n"]
    state.payload = b"abc" * 500 + b"\n.\n"

    def tick():
        state.clock += 0.1
        return state.clock

    def cbreak(_fd):
        assert (tmp_path / "case-loader.json").exists()
        state.cbreak_checks += 1
        return [0, 0, 0, 0 if state.cbreak_checks >= state.cbreak_after else f.termios.ICANON]

    def select(_readable, writable, _errors, _timeout):
        if state.early:
            return [10], [], []
        if writable:
            return [], [10], []
        if len(state.sent) == len(state.payload):
            if state.no_eof and state.terminal_emitted:
                return [], [], []
            return [10], [], []
        return [], [], []

    def read(_fd, _size):
        state.read_count += 1
        if state.early:
            return state.early.pop(0)
        if state.terminal_emitted:
            return state.trailing.pop(0) if state.trailing else b""
        state.terminal_emitted = True
        return (
            f.PREFIX
            + json.dumps({"kind": "done", "nonce": "n", "ok": True, "clean_eof": True}).encode()
            + b"\n"
        )

    def write(_fd, data):
        assert not state.early and state.cbreak_checks >= state.cbreak_after
        assert (tmp_path / "case-loader.json").exists()
        if state.block_writes:
            state.block_writes -= 1
            raise BlockingIOError
        count = min(state.short_write, len(data))
        state.sent.extend(data[:count])
        return count

    class Process:
        pid = 987

        def poll(self):
            return state.exit_code if state.cli_closed else None

        def wait(self, timeout):
            if state.hang and not state.signals:
                raise f.subprocess.TimeoutExpired("owned", timeout)
            state.cli_closed = True
            return state.exit_code

    monkeypatch.setattr(
        f,
        "os",
        SimpleNamespace(
            close=state.closes.append,
            read=read,
            write=write,
            set_blocking=lambda *_: None,
            killpg=lambda pid, sig: state.signals.append((pid, sig)),
        ),
    )
    monkeypatch.setattr(f.pty, "openpty", lambda: (10, 11))
    monkeypatch.setattr(f.subprocess, "Popen", lambda *_args, **_kwargs: Process())
    monkeypatch.setattr(f.select, "select", select)
    monkeypatch.setattr(f.termios, "tcgetattr", cbreak)
    monkeypatch.setattr(f.time, "monotonic", tick)
    state.run = lambda: f.collect(["owned"], tmp_path, "case", "n", stdin_payload=state.payload)
    state.path = tmp_path
    return state


def test_collector_waits_for_ready_and_cbreak_then_advances_partial_offsets(transport_collector):
    state = transport_collector
    state.cbreak_after = 3
    state.short_write = 400
    state.block_writes = 1
    assert state.run()[-1]["kind"] == "done"
    assert state.sent == state.payload
    transfer = f.r.read(state.path / "case-transfer.json")
    assert transfer["bytes_sent"] == len(state.payload)
    assert transfer["payload_sha256"] == f.hashlib.sha256(state.payload).hexdigest()
    assert state.closes == [11, 10]
    assert state.signals == []
    assert f.r.read(state.path / "case-cli-closed.json")["exit_code"] == 0


@pytest.mark.parametrize(
    "change",
    ["wrong_nonce", "duplicate", "missing", "before_send", "no_cbreak", "blocked", "zero_write"],
)
def test_collector_uncertain_handshake_or_transfer_never_completes(transport_collector, change):
    state = transport_collector
    if change == "wrong_nonce":
        state.early[0] = state.early[0].replace(b'"n"', b'"wrong"')
    elif change == "duplicate":
        state.early.append(state.early[0])
    elif change == "missing":
        state.early.clear()
    elif change == "before_send":
        state.early.append(
            f.PREFIX + json.dumps({"kind": "http", "nonce": "n", "status": 200}).encode() + b"\n"
        )
    elif change == "no_cbreak":
        state.cbreak_after = 10000
    elif change == "blocked":
        state.block_writes = 10000
    else:
        state.short_write = 0
    with pytest.raises(f.h.RefusalError):
        state.run()
    assert state.sent == b""
    assert not (state.path / "case-transfer.json").exists()
    assert state.signals == [(987, signal.SIGTERM)]


@pytest.mark.parametrize("mode", ["nonzero", "hang", "no_eof", "duplicate", "trailing_fragment"])
def test_terminal_record_requires_natural_zero_close_and_post_terminal_validation(
    transport_collector, mode
):
    state = transport_collector
    state.short_write = 400
    if mode == "nonzero":
        state.exit_code = 1
    elif mode == "hang":
        state.hang = True
    elif mode == "no_eof":
        state.no_eof = True
    elif mode == "duplicate":
        state.trailing.append(
            f.PREFIX
            + json.dumps({"kind": "done", "nonce": "n", "ok": True, "clean_eof": True}).encode()
            + b"\n"
        )
    else:
        state.trailing.append(f.PREFIX + b'{"kind":"done"}')
    with pytest.raises(f.h.RefusalError):
        state.run()
    assert (state.path / "case-done.json").exists()
    assert not (state.path / "case-cli-closed.json").exists()
    assert state.signals == ([] if mode == "nonzero" else [(987, signal.SIGTERM)])


def test_native_local_collector_waits_for_cli_exit_without_forced_cleanup(monkeypatch, tmp_path):
    actual_popen, actual_killpg = f.subprocess.Popen, f.os.killpg
    processes, signals = [], []
    program = """
import json, sys, time, tty
tty.setcbreak(sys.stdin.fileno())
nonce, digest = sys.argv[1:]
print('FR_TABLE_MAINT:' + json.dumps(dict(kind='loader', nonce=nonce,
    source_sha256=digest, ready=True)), flush=True)
while sys.stdin.readline().strip() != '.': pass
print('FR_TABLE_MAINT:' + json.dumps(dict(kind='done', nonce=nonce,
    ok=True, clean_eof=True)), flush=True)
time.sleep(0.05)
"""

    def popen(_args, **kwargs):
        process = actual_popen(
            [
                sys.executable,
                "-c",
                program,
                "n",
                f.hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest(),
            ],
            **kwargs,
        )
        processes.append(process)
        return process

    def killpg(pid, sig):
        signals.append((pid, sig))
        return actual_killpg(pid, sig)

    monkeypatch.setattr(f.subprocess, "Popen", popen)
    monkeypatch.setattr(f.os, "killpg", killpg)
    assert (
        f.collect(["local-smoke"], tmp_path, "local", "n", stdin_payload=b"YWJj\n.\n")[-1]["kind"]
        == "done"
    )
    assert processes[0].returncode == 0 and signals == []
    closed = f.r.read(tmp_path / "local-cli-closed.json")
    assert closed == {
        "nonce": "n",
        "exit_code": 0,
        "natural": True,
        "done_sha256": f.artifact_hash(tmp_path / "local-done.json"),
    }


def test_remote_identity_and_separate_exit_probe(monkeypatch, tmp_path):
    monkeypatch.setattr(f, "paced_exec", immediate_exec)
    target = snapshot()
    packet = {
        "instance": target,
        "expires": f.time.time() + 100,
        "subscription": "s",
        "resource_group": "r",
        "app": "a",
        "run_id": "run",
        "source_binding": f.source_binding(),
    }
    calls = []

    def collect(args, _path, prefix, nonce, *, stdin_payload):
        envelope = json.loads(
            zlib.decompress(f.base64.b64decode(b"".join(stdin_payload.splitlines()[:-1])))
        )
        opts = dict(zip(envelope["argv"][1::2], envelope["argv"][2::2], strict=True))
        calls.append((args, opts))
        return remote_records(
            _path,
            packet,
            prefix,
            "probe" if prefix.endswith("-exit") else "calibrate",
            nonce=nonce,
            extra={
                key[2:]: value
                for key, value in opts.items()
                if key not in ("--mode", "--nonce", "--expires", "--boot", "--app-start")
            },
        )

    monkeypatch.setattr(f, "collect", collect)
    f.remote(None, packet, tmp_path, "calibration", "calibrate")
    assert len(calls) == 2 and "--replica" in calls[0][0]
    assert calls[1][1]["--target-pid"] == "100"
    packet["expires"] = 0
    with pytest.raises(f.h.RefusalError):
        f.remote(None, packet, tmp_path, "late", "calibrate")


def test_remote_phase_order_refuses_false_eof(monkeypatch, tmp_path):
    monkeypatch.setattr(f, "paced_exec", immediate_exec)
    monkeypatch.setattr(
        f,
        "collect",
        lambda *_args, **_kwargs: [{"kind": "start"}, {"kind": "terminal"}, {"kind": "done"}],
    )
    packet = {
        "instance": snapshot(),
        "expires": f.time.time() + 100,
        "subscription": "s",
        "resource_group": "r",
        "app": "a",
        "source_binding": f.source_binding(),
    }
    with pytest.raises(f.h.RefusalError):
        f.remote(None, packet, tmp_path, "case", "case")


@pytest.mark.parametrize("complete", [True, False])
@pytest.mark.parametrize("kill_timeout", [True, False])
def test_collector_durable_partial_receipts_and_owned_local_cleanup(
    monkeypatch, tmp_path, complete, kill_timeout
):
    events, writes, closed, signals, sent = [], [], [], [], bytearray()
    stdin_payload = b"abc\n.\n"
    records = [{"kind": "http", "nonce": "n", "status": 200}]
    if complete:
        records.append({"kind": "done", "nonce": "n", "ok": True, "clean_eof": True})
    chunks = [
        f.PREFIX
        + json.dumps(
            {
                "kind": "loader",
                "nonce": "n",
                "ready": True,
                "source_sha256": f.hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest(),
            }
        ).encode()
        + b"\n",
        b"ignored private CLI console\n"
        + b"".join(f.PREFIX + json.dumps(r).encode() + b"\n" for r in records),
        b"",
    ]

    def select(_readable, writable, _errors, _timeout):
        if not sent and len(chunks) == 3:
            return ([10], [], [])
        if writable:
            return ([], [10], [])
        return ([10], [], [])

    def write(_fd, data):
        sent.extend(data)
        return len(data)

    class Process:
        pid = 987
        stopped = False

        def poll(self):
            return 0 if self.stopped else None

        def wait(self, timeout):
            events.append(timeout)
            if kill_timeout and timeout == 3 and len(events) == 1:
                raise f.subprocess.TimeoutExpired("owned", timeout)
            self.stopped = True
            return 0

    monkeypatch.setattr(
        f,
        "os",
        SimpleNamespace(
            close=closed.append,
            read=lambda *_: chunks.pop(0),
            write=write,
            set_blocking=lambda *_: None,
            killpg=lambda pid, sig: signals.append((pid, sig)),
        ),
    )
    monkeypatch.setattr(f.pty, "openpty", lambda: (10, 11))
    monkeypatch.setattr(f.subprocess, "Popen", lambda *_args, **_kwargs: Process())
    monkeypatch.setattr(f.select, "select", select)
    monkeypatch.setattr(f.termios, "tcgetattr", lambda *_: [0, 0, 0, 0])
    monkeypatch.setattr(f, "artifact_hash", lambda *_: "loader-hash")
    monkeypatch.setattr(f.h, "create", lambda path, record: writes.append((path.name, record)))
    if complete:
        assert (
            f.collect(["owned"], tmp_path, "case", "n", stdin_payload=stdin_payload)[-1]["kind"]
            == "done"
        )
    else:
        with pytest.raises(f.h.RefusalError):
            f.collect(["owned"], tmp_path, "case", "n", stdin_payload=stdin_payload)
    assert writes[0][0] == "case-loader.json"
    assert sent == stdin_payload
    assert closed == [11, 10]
    if complete:
        assert signals == []
        assert writes[-1][0] == "case-cli-closed.json"
    else:
        assert signals[0] == (987, signal.SIGTERM)
        assert len(signals) == (2 if kill_timeout else 1)


def remote_namespace(monkeypatch, chunks, stream=True):
    monkeypatch.setattr(sys, "argv", ["-c", "--nonce", "n"])
    namespace = {"__name__": "fixture"}
    exec(compile(f.REMOTE_PROGRAM, "fixed_remote_program", "exec"), namespace)
    outputs = []
    namespace["opts"].update(
        {
            "--mode": "case",
            "--expires": str(f.time.time() + 100),
            "--boot": "boot",
            "--app-start": "100",
            "--model": "one",
            "--stream": str(stream).lower(),
        }
    )
    namespace["ident"] = lambda: {"pid": 1000, "start": "200", "boot": "boot", "app_start": "100"}
    namespace["emit"] = lambda kind, **fields: outputs.append({"kind": kind, **fields})
    namespace["signal"] = SimpleNamespace(
        signal=lambda *_: None, alarm=lambda *_: None, SIGALRM=signal.SIGALRM
    )
    monkeypatch.setenv("FOUNDRY_CLIENT_API_KEYS_JSON", '["synthetic-only"]')

    class Response:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def aiter_bytes(self):
            for chunk in chunks:
                yield chunk

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def stream(self, method, url, **kwargs):
            assert method == "POST" and url == "http://127.0.0.1:8000/openai/v1/responses"
            assert kwargs["json"]["max_output_tokens"] == 128
            return Response()

    namespace["httpx"] = SimpleNamespace(
        AsyncClient=Client, Timeout=httpx.Timeout, AsyncHTTPTransport=httpx.AsyncHTTPTransport
    )
    return namespace, outputs


def test_fixed_remote_program_complete_json_and_split_sse(monkeypatch):
    response = {"status": "completed", "usage": USAGE}
    for stream in (False, True):
        body = json.dumps({"type": "response.completed", "response": response}).encode()
        encoded = b"data: " + body + b"\r\n\r\n" if stream else json.dumps(response).encode()
        namespace, outputs = remote_namespace(
            monkeypatch, [encoded[:10], encoded[10:-1], encoded[-1:]], stream
        )
        asyncio.run(namespace["run"]())
        assert [r["kind"] for r in outputs] == ["start", "http", "terminal", "done"]
        assert outputs[-2]["usage"] == USAGE


@pytest.mark.parametrize(
    "body",
    [
        b'data: {"type":"response.failed"}\n\n',
        b"data: [DONE]\n\n",
        b"data: invalid\n\n",
        b'data: {"type":"response.completed","response":{"status":"incomplete"}}\n\n',
        b'data: {"type":"response.output_text.delta"}\n',
    ],
)
def test_fixed_remote_program_rejects_uncertain_streams(monkeypatch, body):
    namespace, outputs = remote_namespace(monkeypatch, [body])
    with pytest.raises((ValueError, KeyError)):
        asyncio.run(namespace["run"]())
    assert not any(r["kind"] == "done" for r in outputs)


def test_fixed_remote_program_rejects_duplicate_completion(monkeypatch):
    body = (
        b"data: "
        + json.dumps(
            {"type": "response.completed", "response": {"status": "completed", "usage": USAGE}}
        ).encode()
        + b"\n\n"
    )
    namespace, outputs = remote_namespace(monkeypatch, [body, body])
    with pytest.raises(ValueError):
        asyncio.run(namespace["run"]())
    assert [r["kind"] for r in outputs].count("terminal") == 1


def test_no_implicit_execution_from_cli_and_redacted_failure(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["capsule", "case", "--directory", "/unapproved"])
    assert f.main() == 1
    assert json.loads(capsys.readouterr().out)["details"] == "withheld"
