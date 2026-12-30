"""G2 fixed-batch invariants; no Azure or provider calls."""

from __future__ import annotations

import base64
import copy
import importlib
import json
import signal
import sys
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/quality"
sys.path.insert(0, str(SCRIPTS))
b = importlib.import_module("production_table_batch")
REAL_PACED_EXEC = b.f.paced_exec
GROUPS = ["account-a", "account-b", "account-c", "account-d"]
USAGE = {
    "input_tokens": 8,
    "output_tokens": 2,
    "total_tokens": 10,
    "input_tokens_details": {"cached_tokens": 4},
}


def configuration():
    backends = {
        "backend-" + str(i): {
            "endpoint": "https://synthetic.openai.azure.com",
            "deployment": "physical-" + str(i),
            "credential": "synthetic-only",
            "credit_group": GROUPS[i % 4],
        }
        for i in range(22)
    }
    models = {
        "model-" + str(i): {"backends": {"backend-" + str(i): 1}, "streaming_enabled": True}
        for i in range(14)
    }
    models["model-0"]["backends"] = {"backend-0": 1, "backend-1": 2}
    price = {"input_per_million": 5, "output_per_million": 15, "cached_input_per_million": 0.2}
    return {
        "FOUNDRY_BACKENDS_JSON": json.dumps(backends),
        b.p.MODELS: json.dumps(models),
        b.p.PRICING: json.dumps(dict.fromkeys(models, price)),
        "FOUNDRY_MODEL_ALIASES_JSON": '{"friendly":"model-0"}',
        "FOUNDRY_CLIENT_API_KEYS_JSON": '["synthetic-client-only"]',
        "FOUNDRY_ADMIN_API_KEYS_JSON": '["synthetic-admin-only"]',
        "FOUNDRY_BACKEND_CYCLE_START_DAY_JSON": json.dumps(dict.fromkeys(GROUPS, 1)),
        "FOUNDRY_BACKEND_CYCLE_ALLOWANCE_USD_JSON": json.dumps(dict.fromkeys(GROUPS, 100)),
        b.p.SEED: json.dumps(dict.fromkeys(GROUPS, 100)),
        b.p.STATE: "memory",
        b.p.RETRY: "2",
    }


def instance(current):
    reset = "2099-01-01T00:00:00+00:00"
    return {
        "admin": {
            "config": {"retry_attempts": 0, "min_credit_reserve_usd": 10},
            "models": json.loads(current[b.p.MODELS]),
            "model_aliases": {"friendly": "model-0"},
            "credit_groups": {
                g: {
                    "cycle_allowance_usd": 100,
                    "cycle_start_day": 1,
                    "reserve_policy": {"minimum": 10},
                    "live": {
                        "estimated_remaining_usd": 100,
                        "current_cycle_start_utc": "2026-11-01T00:00:00+00:00",
                        "next_reset_utc": reset,
                        "debited_usd_total": 0,
                        "recovered_debit_usd_total": 0,
                        "active_reservations": 0,
                        "reserved_inflight_usd": 0,
                    },
                }
                for g in GROUPS
            },
        },
        "boot_id": "synthetic-boot",
        "process_start_ticks": "10",
        "server_command_sha256": "a" * 64,
        "environment_sha256": b.configuration_hashes(current),
        "metrics_sha256": "b" * 64,
        "request_counters": [],
        "ready": True,
        "revision": "synthetic-revision",
        "replica": "synthetic-replica",
        "container": "router",
        "generation": ["image-generation", "synthetic-uami"],
    }


@pytest.fixture
def packet_env(tmp_path, monkeypatch):
    monkeypatch.setattr(
        b.f, "paced_exec", lambda function, *args, **kwargs: function(*args, **kwargs)
    )
    monkeypatch.setattr(b.f, "STATE_ROOT", tmp_path)
    path = tmp_path / "batch"
    path.mkdir(mode=0o700)
    original = configuration()
    selected = {"temporary-a": "backend-0", "temporary-b": "backend-1"}
    current = b.p.maintenance_pools(original, "model-0", selected)
    current.update(
        {
            b.p.STATE: "table",
            b.p.RETRY: "0",
            b.p.ENDPOINT: "https://synthetic.table.core.windows.net/",
            b.p.CREDIT: "syntheticcredit",
            b.p.HEALTH: "synthetichealth",
        }
    )
    resource = {k: "synthetic-" + k for k in b.RESOURCE_FIELDS}
    evidence = {}
    for name in b.REQUIRED_EVIDENCE:
        file = tmp_path / (name + ".json")
        b.h.create(file, {"synthetic": True})
        evidence[name] = file
    monkeypatch.setattr(b, "source_binding", lambda: {"synthetic_frozen": "a" * 64, "runtime": {}})
    state = instance(current)
    prior = tmp_path / "prior"
    prior.mkdir(mode=0o700)
    predecessor = {
        "run_id": "3" * 32,
        "expires": time.time() - 1,
        "reserved_usd": 0.02,
        "limit_usd": 0.3,
        "historical_unknown_usd": 0.5,
        "cases": [{"reserve_usd": 0.02}],
    }
    b.h.create(prior / "prepared.json", predecessor)
    policy = {
        "schema": "operator-policy-v1",
        "currency": "USD",
        "limit_usd": 0.3,
        "retained_prior_usd": 0.02,
        "historical_unknown_usd": 0.5,
        "predecessor": {
            "directory": str(prior),
            "packet_sha256": b.h.file_hash(prior / "prepared.json"),
            "run_id": predecessor["run_id"],
            "expires": predecessor["expires"],
            "remote_sha256": "a" * 64,
            "loader_sha256": "b" * 64,
            "plan_path": str(tmp_path / "plan.local.json"),
            "plan_sha256": "c" * 64,
            "case0_receipt_sha256": "d" * 64,
        },
    }
    policy_path = tmp_path / "operator-policy.local.json"
    b.h.create(policy_path, policy)
    packet = b.prepare(
        path,
        original=original,
        current=current,
        selected=selected,
        source_model="model-0",
        instance=state,
        resource=resource,
        dependencies={"httpx": "0.27.2"},
        evidence=evidence,
        operator_policy=policy_path,
    )
    approval = path / "approval.json"
    b.h.create(
        approval,
        {
            "verdict": "approved",
            "packet_sha256": packet["packet_sha256"],
            "supervisor_sha256": b.BATCH_SHA,
            "operations": ["batch", "probe"],
        },
    )

    def observed(_final=None):
        return {
            "arm_instance": {k: copy.deepcopy(state[k]) for k in b.ARM_FIELDS},
            "resource": resource,
            "configuration_sha256": b.configuration_hashes(current),
            "raw_deny": b.f.DENY,
            "public_status": 403,
            "sole_table_worker": True,
            "seeds_verified": True,
            "dependencies": {"httpx": "0.27.2"},
        }

    return SimpleNamespace(
        path=path,
        packet=packet,
        original=original,
        current=current,
        selected=selected,
        state=state,
        evidence=evidence,
        approval=approval,
        observed=observed,
    )


def child_records(packet, index, pid=100):
    nonce = b.child_nonce(packet["supervisor_nonce"], "case:" + str(index))
    return [
        {
            "kind": "start",
            "nonce": nonce,
            "pid": pid,
            "start": "12",
            "boot": packet["instance"]["boot_id"],
            "app_start": packet["instance"]["process_start_ticks"],
            "utc": time.time(),
        },
        {"kind": "http", "nonce": nonce, "status": 200},
        {"kind": "terminal", "nonce": nonce, "usage": USAGE},
        {"kind": "done", "nonce": nonce, "ok": True, "clean_eof": True},
    ]


def after_case(before, case):
    after = copy.deepcopy(before)
    debit = b.f.usage_cost(
        USAGE, case["model"], {case["model"]: SimpleNamespace(**case["pricing"])}
    )
    live = after["admin"]["credit_groups"][case["group"]]["live"]
    live["estimated_remaining_usd"] -= debit
    live["debited_usd_total"] += debit
    expected = (
        'foundry_router_requests_total{model="'
        + case["model"]
        + '",backend="'
        + case["backend"]
        + '",status="200"}'
    )
    counters = b.counters(before)
    counters[expected] = counters.get(expected, 0) + 1
    after["request_counters"] = [key + " " + str(value) for key, value in sorted(counters.items())]
    after["metrics_sha256"] = "c" * 64
    return after


def records(packet):
    def emit(kind, **data):
        return {
            "kind": kind,
            "nonce": packet["supervisor_nonce"],
            "binding": b.options(packet)["binding"],
            **data,
        }

    def snapshot(phase, state):
        return emit(
            "snapshot",
            phase=phase,
            snapshot=state,
            pid=200 + phase,
            diagnostic_nonce=b.child_nonce(packet["supervisor_nonce"], "snapshot:" + str(phase)),
            exited=True,
        )

    before = copy.deepcopy(packet["instance"])
    output = [
        emit(
            "start",
            pid=99,
            start="11",
            boot=before["boot_id"],
            app_start=before["process_start_ticks"],
            utc=time.time(),
        ),
        snapshot(0, before),
    ]
    previous = b.h.digest(before)
    for index, case in enumerate(packet["cases"]):
        child = child_records(packet, index)
        output += [emit("child", index=index, record=value) for value in child]
        output.append(
            emit(
                "child_exit",
                index=index,
                pid=100,
                start="12",
                child_nonce=child[0]["nonce"],
                exit_code=0,
                survivors=[],
            )
        )
        after = after_case(before, case)
        output.append(snapshot(index + 1, after))
        item = {
            "index": index,
            "usage": USAGE,
            "debit_usd": b.case_transition(before, after, case, USAGE),
            "before_sha256": b.h.digest(before),
            "after_sha256": b.h.digest(after),
            "previous_sha256": previous,
            "argv_sha256": b.h.digest(b.child_argv(packet, index)),
        }
        output.append(emit("accepted", **item))
        previous = b.h.digest(item)
        before = after
    output.append(emit("done", ok=True))
    return output


def test_packet_full_roster_capacity_and_all_four_reserves(packet_env):
    e = packet_env
    assert len(e.packet["cases"]) == 4
    assert [c["stream"] for c in e.packet["cases"]] == [False, True, False, True]
    assert len(json.loads(e.current[b.p.MODELS])) == 16
    assert e.packet["budget"]["combined_reserved_usd"] == pytest.approx(
        sum(c["reserve_usd"] for c in e.packet["cases"]) + 0.02
    )
    assert e.packet["budget"]["historical_unknown_usd"] == 0.5
    sizes = b.capacities(e.packet)
    assert sizes["argv_items"] <= 33 and sizes["max_arg_bytes"] <= 2048
    assert sizes["envelope_bytes"] <= 65536 and sizes["framed_bytes"] <= 16384
    assert sizes["launcher_urlencoded_bytes"] < 2048
    assert "baseline-0" not in b.options(e.packet)
    assert b.options(e.packet)["baseline-sha"] == e.packet["baseline_sha256"]
    b.check(e.packet, e.path, expected=e.state)
    b.boundary(e.packet, e.path, e.observed)
    b.consume_slots(e.packet, e.path)
    b.verify_slots(e.packet, e.path)
    with pytest.raises(FileExistsError):
        b.consume_slots(e.packet, e.path)


def test_predecessor_liability_cannot_be_understated(packet_env):
    policy = copy.deepcopy(packet_env.packet["operator_policy"])
    policy["retained_prior_usd"] /= 2
    with pytest.raises(b.h.RefusalError, match="liabilities drift"):
        b.f.policy_predecessor(policy)


def test_new_batch_cannot_exceed_operator_allocation(packet_env):
    e = packet_env
    policy = copy.deepcopy(e.packet["operator_policy"])
    policy["predecessor"] = None
    policy["retained_prior_usd"] = 0
    policy["limit_usd"] = e.packet["budget"]["g2_reserved_usd"] / 2
    file = e.path.parent / "too-small.local.json"
    b.h.create(file, policy)
    path = e.path.parent / "new"
    path.mkdir(mode=0o700)
    with pytest.raises(b.h.RefusalError, match="aggregate reserve"):
        b.prepare(
            path,
            original=e.original,
            current=e.current,
            selected=e.selected,
            source_model="model-0",
            instance=e.state,
            resource=e.packet["resource"],
            dependencies=e.packet["dependencies"],
            evidence=e.evidence,
            operator_policy=file,
        )
    assert not (path / "prepared.json").exists()


def test_budget_policy_tampering_is_rejected_before_slot_consumption(packet_env):
    e = packet_env
    changed = copy.deepcopy(e.packet)
    changed["operator_policy"]["limit_usd"] += 1
    with pytest.raises(b.h.RefusalError):
        b.check(changed, e.path)
    assert not (e.path / "aggregate-consumed.json").exists()


def test_execution_does_not_reread_mutable_policy_input(packet_env):
    e = packet_env
    file = e.path.parent / "operator-policy.local.json"
    file.write_text('{"changed":true}')
    b.check(e.packet, e.path, expected=e.state)
    assert e.packet["budget"]["retained_g1_usd"] == 0.02


@pytest.mark.parametrize(
    "field",
    [
        "estimated_remaining_usd",
        "current_cycle_start_utc",
        "debited_usd_total",
        "recovered_debit_usd_total",
        "next_reset_utc",
        "reserved_inflight_usd",
    ],
)
def test_baseline_includes_all_canonical_fields(packet_env, field):
    state = copy.deepcopy(packet_env.state)
    live = state["admin"]["credit_groups"][GROUPS[3]]["live"]
    live[field] = (
        (live[field] + 1e-13)
        if isinstance(live[field], (int, float))
        else "2099-02-01T00:00:00+00:00"
    )
    assert b.h.digest(b.baseline_projection(state)) != packet_env.packet["baseline_sha256"]


@pytest.mark.parametrize(
    "field",
    [
        "revision",
        "replica",
        "container",
        "generation",
        "boot_id",
        "process_start_ticks",
        "server_command_sha256",
        "environment_sha256",
        "request_counters",
    ],
)
def test_baseline_includes_identity_environment_and_counters(packet_env, field):
    state = copy.deepcopy(packet_env.state)
    state[field] = (
        ['foundry_router_requests_total{a="b"} 1'] if field == "request_counters" else "changed"
    )
    assert b.baseline_projection(state) != b.baseline_projection(packet_env.state)


def test_metrics_excluded_policy_and_models_bound(packet_env):
    state = copy.deepcopy(packet_env.state)
    state["metrics_sha256"] = "different"
    assert b.baseline_projection(state) == b.baseline_projection(packet_env.state)
    state["admin"]["credit_groups"][GROUPS[2]]["cycle_allowance_usd"] = 99
    assert b.baseline_projection(state) != b.baseline_projection(packet_env.state)


@pytest.mark.parametrize(
    "field,value",
    [
        ("active_reservations", 1),
        ("active_reservations", False),
        ("reserved_inflight_usd", -1e-15),
        ("reserved_inflight_usd", 2e-12),
        ("reserved_inflight_usd", True),
        ("reserved_inflight_usd", float("nan")),
    ],
)
def test_quiet_requires_real_finite_bounded_residue(packet_env, field, value):
    state = copy.deepcopy(packet_env.state)
    state["admin"]["credit_groups"][GROUPS[0]]["live"][field] = value
    with pytest.raises(b.h.RefusalError):
        b.baseline_projection(state)


@pytest.mark.parametrize(
    "change", ["backend", "pool", "price", "alias", "group", "retry", "memory", "source_count"]
)
def test_projection_follows_full_production_roster_validation(packet_env, change):
    e = packet_env
    original, current = copy.deepcopy(e.original), copy.deepcopy(e.current)
    if change in ("backend", "group"):
        data = json.loads(current["FOUNDRY_BACKENDS_JSON"])
        data["backend-21"]["deployment" if change == "backend" else "credit_group"] = "changed"
        current["FOUNDRY_BACKENDS_JSON"] = json.dumps(data)
    elif change == "pool":
        data = json.loads(current[b.p.MODELS])
        data.pop("model-13")
        current[b.p.MODELS] = json.dumps(data)
    elif change == "price":
        data = json.loads(current[b.p.PRICING])
        data["model-13"]["input_per_million"] = 6
        current[b.p.PRICING] = json.dumps(data)
    elif change == "alias":
        current["FOUNDRY_MODEL_ALIASES_JSON"] = "{}"
    elif change == "retry":
        current[b.p.RETRY] = "1"
    elif change == "memory":
        current[b.p.STATE] = "memory"
    else:
        data = json.loads(original[b.p.MODELS])
        data.pop("model-13")
        original[b.p.MODELS] = json.dumps(data)
    with pytest.raises(b.h.RefusalError):
        b.production_cases(original, current, "model-0", e.selected)


@pytest.mark.parametrize(
    "raw", [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b"[]", b"\xff", b"{"]
)
def test_strict_json_refuses_duplicate_nonfinite_malformed(raw):
    with pytest.raises(b.h.RefusalError):
        b.bounded_json(raw)


def test_capacity_overflow_refuses_without_relaxation(packet_env):
    with pytest.raises(b.h.RefusalError):
        b.bounded_json(b" " * 65537)
    with pytest.raises(b.h.RefusalError):
        b.packed({"random": "".join(str(i) for i in range(3000))})
    bad = copy.deepcopy(packet_env.packet)
    bad["supervisor_nonce"] = "a" * 33
    with pytest.raises(b.h.RefusalError):
        b.command(bad)


def test_record_chain_and_real_roster_stream_capacity(packet_env):
    values = records(packet_env.packet)
    final = b.validate_records(values, packet_env.packet)
    assert final == values[-3]["snapshot"]
    assert len(values) == 31
    assert max(len(json.dumps(v).encode()) for v in values) < 65536
    assert sum(len(json.dumps(v).encode()) for v in values) < 524288


@pytest.mark.parametrize(
    "position,field,value",
    [
        (0, "pid", False),
        (1, "exited", False),
        (2, "index", True),
        (6, "exit_code", 1),
        (6, "survivors", [1]),
        (8, "debit_usd", float("nan")),
        (8, "previous_sha256", "bad"),
        (8, "argv_sha256", "bad"),
        (30, "ok", False),
        (1, "diagnostic_nonce", "bad"),
    ],
)
def test_chain_refuses_process_protocol_and_binding_drift(packet_env, position, field, value):
    values = records(packet_env.packet)
    values[position][field] = value
    with pytest.raises(b.h.RefusalError):
        b.validate_records(values, packet_env.packet)


@pytest.mark.parametrize(
    "change",
    [
        "partial",
        "duplicate",
        "order",
        "tail",
        "wrong_counter",
        "extra_counter",
        "wrong_debit",
        "other_account",
        "reset",
        "generation",
        "config",
    ],
)
def test_chain_refuses_missing_extra_and_financial_drift(packet_env, change):
    values = records(packet_env.packet)
    if change == "partial":
        values.pop()
    elif change == "duplicate":
        values[3] = values[2]
    elif change == "order":
        values[2], values[3] = values[3], values[2]
    elif change == "tail":
        values.append(values[-1])
    else:
        after = values[7]["snapshot"]
        if change == "wrong_counter":
            after["request_counters"] = []
        elif change == "extra_counter":
            after["request_counters"].append('foundry_router_requests_total{model="extra"} 1')
        elif change == "wrong_debit":
            after["admin"]["credit_groups"][GROUPS[0]]["live"]["estimated_remaining_usd"] -= 0.1
        elif change == "other_account":
            after["admin"]["credit_groups"][GROUPS[3]]["live"]["estimated_remaining_usd"] -= 0.1
        elif change == "reset":
            after["admin"]["credit_groups"][GROUPS[0]]["live"]["next_reset_utc"] = (
                "2099-02-01T00:00:00+00:00"
            )
        elif change == "generation":
            after["generation"] = ["other"]
        else:
            after["admin"]["config"]["retry_attempts"] = 1
    with pytest.raises(b.h.RefusalError):
        b.validate_records(values, packet_env.packet)


@pytest.mark.parametrize(
    "change", ["source", "expiry", "packet", "evidence", "body", "baseline", "payload"]
)
def test_boundary_hash_or_saved_packet_drift(packet_env, monkeypatch, change):
    e = packet_env
    packet = copy.deepcopy(e.packet)
    if change == "source":
        monkeypatch.setattr(b, "source_binding", dict)
    elif change == "expiry":
        monkeypatch.setattr(b.time, "time", lambda: e.packet["expires"] + 1)
    elif change == "evidence":
        next(iter(e.evidence.values())).write_text("{}")
    elif change == "body":
        packet["body_hashes"][0] = "bad"
    elif change == "baseline":
        packet["baseline_sha256"] = "bad"
    elif change == "payload":
        packet["capacities"]["payload_sha256"] = "bad"
    else:
        (e.path / "prepared.json").write_text("{}")
    with pytest.raises(b.h.RefusalError):
        b.check(packet, e.path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("public_status", 200),
        ("raw_deny", []),
        ("sole_table_worker", False),
        ("seeds_verified", False),
        ("dependencies", {}),
        ("configuration_sha256", {}),
        ("resource", {}),
    ],
)
def test_parent_operational_predicates_required(packet_env, field, value):
    actual = packet_env.observed()
    actual[field] = value
    with pytest.raises(b.h.RefusalError):
        b.boundary(packet_env.packet, packet_env.path, lambda: actual)


def test_persistence_failure_before_dispatch_retains_partial_no_replay(packet_env, monkeypatch):
    e = packet_env
    create = b.h.create

    def fail(path, value):
        if path.name == "slot-2-consumed.json":
            raise OSError("synthetic fsync failure")
        create(path, value)

    monkeypatch.setattr(b.h, "create", fail)
    monkeypatch.setattr(
        b, "collect", lambda *_args: pytest.fail("dispatch after persistence failure")
    )
    with pytest.raises(OSError):
        b.execute(e.path, e.approval, e.observed)
    assert (e.path / "slot-0-consumed.json").exists() and not (
        e.path / "exec-0-consumed.json"
    ).exists()
    with pytest.raises(FileExistsError):
        b.execute(e.path, e.approval, e.observed)


@pytest.mark.parametrize("failure", ["batch", "probe", "final_boundary"])
def test_uncertainty_retains_all_four_and_never_completes(packet_env, monkeypatch, failure):
    e = packet_env
    values = records(e.packet)
    final = b.validate_records(values, e.packet)

    def collect(*_args):
        if failure == "batch":
            raise b.h.RefusalError("synthetic batch uncertainty")
        return values

    def probe(*_args):
        raise b.h.RefusalError("synthetic probe uncertainty")

    monkeypatch.setattr(b, "collect", collect)
    monkeypatch.setattr(b, "probe", probe)
    observations = iter(
        [
            e.observed(),
            e.observed(),
            (
                {**e.observed(final), "arm_instance": {}}
                if failure == "final_boundary"
                else e.observed(final)
            ),
        ]
    )
    with pytest.raises(b.h.RefusalError):
        b.execute(e.path, e.approval, lambda: next(observations))
    b.verify_slots(e.packet, e.path)
    assert not (e.path / "completion.json").exists()
    with pytest.raises(FileExistsError):
        b.execute(e.path, e.approval, e.observed)


def test_success_exact_two_create_only_invocations(packet_env, monkeypatch):
    e = packet_env
    values = records(e.packet)
    final = b.validate_records(values, e.packet)
    monkeypatch.setattr(b, "collect", lambda *_args: values)
    monkeypatch.setattr(b, "probe", lambda *_args: [{"kind": "passed"}])
    observations = iter([e.observed(), e.observed(), e.observed(final), e.observed(final)])
    result = b.execute(e.path, e.approval, lambda: next(observations))
    assert result["accepted"] and result["session_count"] == 2
    with pytest.raises(FileExistsError):
        b.invocation(e.packet, e.path, "probe")


def remote_namespace():
    ns = {"__name__": "g2-test"}
    previous = signal.getsignal(signal.SIGALRM)
    try:
        exec(b.BATCH_PROGRAM, ns)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    return ns


@pytest.mark.parametrize("failure_index", [None, 0, 1, 3])
def test_supervisor_fixed_sequential_cases_stops_on_failure(packet_env, monkeypatch, failure_index):
    e = packet_env
    ns = remote_namespace()
    values = records(e.packet)
    opts = b.options(e.packet)
    argv = ["-c", *[x for k, v in opts.items() for x in ("--" + k, str(v))]]
    monkeypatch.setattr(sys, "argv", argv)
    ns["ident"] = lambda: {
        "pid": 99,
        "start": "11",
        "boot": e.state["boot_id"],
        "app_start": e.state["process_start_ticks"],
    }
    emitted = []
    ns["emit"] = lambda kind, **data: emitted.append(dict(kind=kind, **data))
    states = [e.state, *[values[7 + i * 7]["snapshot"] for i in range(4)]]
    ns["diagnostic"] = lambda phase: copy.deepcopy(states[phase])
    ns["runtime_guard"] = lambda: None
    calls = []

    def run(_code, _args, _seconds, _prefix):
        index = len(calls)
        calls.append(index)
        if index == failure_index:
            raise ValueError("synthetic child failure")
        return 100, child_records(e.packet, index)

    ns["run_process"] = run
    ns["survivors"] = lambda _: []
    if failure_index is None:
        ns["main"]()
        assert emitted[-1] == {"kind": "done", "ok": True}
        assert calls == [0, 1, 2, 3]
    else:
        with pytest.raises(ValueError):
            ns["main"]()
        assert calls == list(range(failure_index + 1)) and emitted[-1]["kind"] != "done"
    signal.alarm(0)


def test_supervisor_admission_reserves_pending_diagnostics_cleanup():
    ns = remote_namespace()
    ns["opts"] = {"--expires": str(time.time() + 1800)}
    ns["deadline"] = time.monotonic() + 456
    with pytest.raises(ValueError):
        ns["admission"](4, initial=True)
    ns["deadline"] = time.monotonic() + 480
    ns["admission"](4, initial=True)
    ns["deadline"] = time.monotonic() + 100
    with pytest.raises(ValueError):
        ns["admission"](1)


def test_real_small_subprocess_natural_wait_partial_record_and_timeout():
    ns = remote_namespace()
    pid, output = ns["run_process"]("print('FIXED:'+ '{\"ok\":true}')", [], 3, b"FIXED:")
    assert pid > 1 and output == [{"ok": True}]
    for source in ["import sys;sys.stdout.write('FIXED:{\"ok\":true}')", "raise SystemExit(1)"]:
        with pytest.raises(ValueError):
            ns["run_process"](source, [], 3, b"FIXED:")
    with pytest.raises(ValueError):
        ns["run_process"]("import time;time.sleep(5)", [], 0.05, b"FIXED:")
    assert ns["ACTIVE_PID"] is None


def transport_fixture(packet, values, *, suffix="", loader_override=None):
    loader = loader_override or {
        "kind": "loader",
        "nonce": packet["supervisor_nonce"],
        "source_sha256": b.BATCH_SHA,
        "ready": True,
    }
    encoded = base64.b64encode(zlib.compress(json.dumps(values).encode())).decode()
    return (
        "import sys,json,base64,zlib,tty;tty.setraw(0);print("
        + repr((b.f.PREFIX + json.dumps(loader).encode()).decode())
        + ",flush=True)\n"
        + "while sys.stdin.buffer.readline().strip()!=b'.':pass\n"
        + "for value in json.loads(zlib.decompress(base64.b64decode("
        + repr(encoded)
        + "))):print('FR_G2_BATCH:'+json.dumps(value),flush=True)\n"
        + suffix
    )


def test_real_local_pty_closure_and_partial_writes(packet_env, monkeypatch):
    e = packet_env
    values = records(e.packet)
    b.consume_slots(e.packet, e.path)
    monkeypatch.setattr(
        b, "exec_arguments", lambda _: [sys.executable, "-c", transport_fixture(e.packet, values)]
    )
    write = b.os.write
    monkeypatch.setattr(b.os, "write", lambda fd, data: write(fd, data[:17]))
    actual = b.collect(e.packet, e.path)
    assert actual == values and b.read(e.path / "batch-cli-closed.json")["natural"]


@pytest.mark.parametrize(
    "failure", ["partial", "nonzero", "duplicate_loader", "timeout", "record_order"]
)
def test_real_local_pty_uncertainty_never_records_closure(packet_env, monkeypatch, failure):
    e = packet_env
    values = records(e.packet)
    suffix = ""
    if failure == "partial":
        values.pop()
    elif failure == "record_order":
        values[2], values[3] = values[3], values[2]
    elif failure == "nonzero":
        suffix = "raise SystemExit(1)"
    elif failure == "timeout":
        suffix = "import time;time.sleep(5)"
        monkeypatch.setattr(b, "COLLECT_SECONDS", 1)
    else:
        suffix = (
            "print("
            + repr((b.f.PREFIX + json.dumps({"kind": "loader"}).encode()).decode())
            + ",flush=True)"
        )
    b.consume_slots(e.packet, e.path)
    monkeypatch.setattr(
        b,
        "exec_arguments",
        lambda _: [sys.executable, "-c", transport_fixture(e.packet, values, suffix=suffix)],
    )
    with pytest.raises(b.h.RefusalError):
        b.collect(e.packet, e.path)
    b.verify_slots(e.packet, e.path)
    assert not (e.path / "batch-cli-closed.json").exists()


def test_probe_uses_unchanged_fixed_child_and_exact_target(packet_env, monkeypatch):
    e = packet_env
    start = records(e.packet)[0]
    called = []

    def collect(args, path, prefix, nonce, *, stdin_payload):
        called.append((args, nonce, stdin_payload))
        envelope = zlib.decompress(base64.b64decode(b"".join(stdin_payload.splitlines()[:-1])))
        value = json.loads(envelope)
        assert value["program"] == b.f.REMOTE_PROGRAM
        opts = dict(zip(value["argv"][1::2], value["argv"][2::2], strict=True))
        assert (
            opts["--target-pid"] == str(start["pid"]) and opts["--target-nonce"] == start["nonce"]
        )
        b.h.create(path / (prefix + "-cli-closed.json"), {"exit_code": 0, "natural": True})
        return [
            {
                "kind": "start",
                "nonce": nonce,
                "pid": 100,
                "start": "12",
                "boot": e.state["boot_id"],
                "app_start": e.state["process_start_ticks"],
                "utc": time.time(),
            },
            {"kind": "probe", "nonce": nonce, "exited": True, "survivors": []},
            {"kind": "done", "nonce": nonce, "ok": True, "clean_eof": True},
        ]

    monkeypatch.setattr(b, "_probe_collect", collect)
    assert len(b.probe(e.packet, e.path, start)) == 3 and len(called) == 1


def probe_fixture(e, *, uncertain=False):
    nonce = b.child_nonce(e.packet["supervisor_nonce"], "probe")
    values = [
        {
            "kind": "start",
            "nonce": nonce,
            "pid": 100,
            "start": "12",
            "boot": e.state["boot_id"],
            "app_start": e.state["process_start_ticks"],
            "utc": time.time(),
        },
        {
            "kind": "probe",
            "nonce": nonce,
            "exited": not uncertain,
            "survivors": [5] if uncertain else [],
        },
        {"kind": "done", "nonce": nonce, "ok": True, "clean_eof": True},
    ]
    loader = {
        "kind": "loader",
        "nonce": nonce,
        "source_sha256": b.hashlib.sha256(b.f.REMOTE_PROGRAM.encode()).hexdigest(),
        "ready": True,
    }
    script = (
        "import sys,json,tty;tty.setraw(0);print("
        + repr((b.f.PREFIX + json.dumps(loader).encode()).decode())
        + ",flush=True)\n"
    )
    script += "while sys.stdin.buffer.readline().strip()!=b'.':pass\n"
    script += (
        "for value in " + repr(values) + ":print('FR_TABLE_MAINT:'+json.dumps(value),flush=True)\n"
    )
    opts = b.f.remote_options(
        e.packet,
        nonce,
        "probe",
        {
            "target-pid": 99,
            "target-start": "11",
            "target-boot": e.state["boot_id"],
            "target-nonce": e.packet["supervisor_nonce"],
        },
    )
    return [sys.executable, "-c", script], nonce, b.f.remote_payload(opts)


def test_real_probe_pty_natural_closure(packet_env):
    args, nonce, payload = probe_fixture(packet_env)
    values = b._probe_collect(args, packet_env.path, "probe-test", nonce, stdin_payload=payload)
    assert [v["kind"] for v in values] == ["start", "probe", "done"]
    assert b.read(packet_env.path / "probe-test-cli-closed.json")["natural"]


def test_real_probe_survivor_uncertainty(packet_env):
    args, nonce, payload = probe_fixture(packet_env, uncertain=True)
    with pytest.raises(b.h.RefusalError):
        b._probe_collect(args, packet_env.path, "probe-test", nonce, stdin_payload=payload)
    assert not (packet_env.path / "probe-test-cli-closed.json").exists()


@pytest.mark.parametrize("line", ["series 1\n", "series nan", "series -1"])
def test_invalid_or_duplicate_request_counters(packet_env, line):
    state = copy.deepcopy(packet_env.state)
    state["request_counters"] = [line, line]
    with pytest.raises(b.h.RefusalError):
        b.counters(state)


def test_packet_read_symlink_and_wrong_approval_fail(packet_env):
    link = packet_env.path / "link.json"
    link.symlink_to(packet_env.approval)
    with pytest.raises(b.h.RefusalError):
        b.read(link)
    packet_env.approval.write_text("{}")
    with pytest.raises(b.h.RefusalError):
        b.approve(packet_env.packet, packet_env.approval)


def test_source_binding_is_complete_and_deterministic():
    actual = b.source_binding()
    assert actual["runtime"] == b.f.runtime_sources()
    assert str(Path(b.__file__).resolve()) in actual["files"]
    assert str(Path(__file__).resolve()) in actual["files"]
    assert actual["supervisor_sha256"] == b.BATCH_SHA
    source = 'import sys;sys.path.insert(0,"scripts/quality");import production_table_batch as b;print(b.BATCH_SHA)'
    value = b.subprocess.run(
        [sys.executable, "-c", source], capture_output=True, text=True, check=True
    )
    assert value.stdout.strip() == b.BATCH_SHA


def pacing_clock(e, monkeypatch, *, last_finished=None, sleep_effect=None):
    clock = {"mono": 1000.0, "utc": e.packet["created"], "waits": []}
    monkeypatch.setattr(b.f, "paced_exec", REAL_PACED_EXEC)
    monkeypatch.setattr(b.f, "LAST_EXEC_FINISHED", last_finished)
    monkeypatch.setattr(b.time, "monotonic", lambda: clock["mono"])
    monkeypatch.setattr(b.time, "time", lambda: clock["utc"])

    def sleep(seconds):
        clock["waits"].append(seconds)
        clock["mono"] += seconds
        clock["utc"] += seconds
        if sleep_effect is not None:
            sleep_effect()

    monkeypatch.setattr(b.time, "sleep", sleep)
    return clock


def test_rapid_batch_completion_waits_before_independent_probe(packet_env, monkeypatch):
    e = packet_env
    values = records(e.packet)
    clock = pacing_clock(e, monkeypatch)
    launched = []

    def collect(*_args):
        launched.append(("batch", clock["mono"]))
        return values

    def probe(*_args):
        launched.append(("probe", clock["mono"]))
        return [{"kind": "passed"}]

    monkeypatch.setattr(b, "collect", collect)
    monkeypatch.setattr(b, "probe", probe)
    b.execute(e.path, e.approval, e.observed)
    assert launched == [("batch", 1030), ("probe", 1060)]
    assert clock["waits"] == [30, 30]
    assert b.f.LAST_EXEC_FINISHED == 1060


def test_recent_failed_launch_delays_g2_first_attempt(packet_env, monkeypatch):
    e = packet_env
    clock = pacing_clock(e, monkeypatch)

    def failed():
        raise OSError("synthetic launch failure")

    with pytest.raises(OSError):
        b.f.paced_exec(failed)
    assert b.f.LAST_EXEC_FINISHED == 1030
    values = records(e.packet)
    launched = []
    monkeypatch.setattr(b, "collect", lambda *_args: launched.append(clock["mono"]) or values)
    monkeypatch.setattr(b, "probe", lambda *_args: [])
    b.execute(e.path, e.approval, e.observed)
    assert launched == [1060] and clock["waits"] == [30, 30, 30]


@pytest.mark.parametrize("drift", ["expiry", "source"])
def test_packet_expiry_or_source_drift_during_pacing_prevents_launch(
    packet_env, monkeypatch, drift
):
    e = packet_env

    def changed():
        if drift == "expiry":
            clock["utc"] = e.packet["expires"]
        else:
            monkeypatch.setattr(b, "source_binding", dict)

    clock = pacing_clock(e, monkeypatch, last_finished=1000, sleep_effect=changed)
    monkeypatch.setattr(b, "collect", lambda *_args: pytest.fail("dispatch after pacing drift"))
    monkeypatch.setattr(b, "probe", lambda *_args: pytest.fail("probe after pacing drift"))
    with pytest.raises(b.h.RefusalError):
        b.execute(e.path, e.approval, e.observed)
    b.verify_slots(e.packet, e.path)
    assert (e.path / "exec-0-consumed.json").exists()
    assert not (e.path / "exec-1-consumed.json").exists()
    assert not (e.path / "completion.json").exists()
    assert b.f.LAST_EXEC_FINISHED == 1030


def test_probe_expiry_after_pacing_retains_all_without_probe_launch(packet_env, monkeypatch):
    e = packet_env
    values = records(e.packet)
    clock = pacing_clock(e, monkeypatch)
    launched = []

    def collect(*_args):
        launched.append("batch")
        clock["utc"] = e.packet["expires"] - 1
        return values

    monkeypatch.setattr(b, "collect", collect)
    monkeypatch.setattr(b, "probe", lambda *_args: pytest.fail("probe after pacing expiry"))
    with pytest.raises(b.h.RefusalError):
        b.execute(e.path, e.approval, e.observed)
    assert launched == ["batch"] and clock["waits"] == [30, 30]
    assert (e.path / "exec-1-consumed.json").exists()
    b.verify_slots(e.packet, e.path)
    assert not (e.path / "completion.json").exists()
