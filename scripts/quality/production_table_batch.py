"""Fixed, one-use four-case G2 observation primitive.

The trusted parent owns resource/fence/initialization evidence and migration effects.
This module makes no ARM mutations, row/secret writes, ingress changes or replays.
An exact saved-packet approval is required before the first possible dispatch.
"""

from __future__ import annotations

# ruff: noqa: E501 -- Embedded fixed subprocess source preserves reviewed bytes.
import ast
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
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from urllib.parse import quote_plus

import production_table_cutover as p
import table_fenced_acceptance as f
import table_production_acceptance as h

if TYPE_CHECKING:
    from collections.abc import Callable

Json = dict[str, Any]
WINDOW_SECONDS = 1800
SUPERVISOR_SECONDS = 480
CHILD_SECONDS = 55
SNAPSHOT_SECONDS = 35
CLEANUP_SECONDS = 6
FINAL_MARGIN_SECONDS = 8
COLLECT_SECONDS = 525
CASE_COUNT = 4
BACKEND_COUNT = 22
ORIGINAL_POOL_COUNT = 14
GROUP_COUNT = 4
MAX_SESSIONS = 2
SNAPSHOT_GROWTH_ALLOWANCE = 2048
SMALL_RECORD_BOUND = 1024
CONSOLE_BYTES = 524288
RECORD_COUNT = 31
PREFIX = b"FR_G2_BATCH:"
ROOT_FIELDS = {
    "admin",
    "boot_id",
    "container",
    "environment_sha256",
    "generation",
    "metrics_sha256",
    "process_start_ticks",
    "ready",
    "replica",
    "request_counters",
    "revision",
    "server_command_sha256",
}
ARM_FIELDS = ("revision", "replica", "container", "generation")
REQUIRED_EVIDENCE = {"g1", "resource", "seed", "initialization", "fence"}
RESOURCE_FIELDS = {"subscription", "resource_group", "app", "app_id", "image", "uami"}


def bounded_json(raw: bytes, *, limit: int = f.MAX_RECORD_BYTES) -> Json:
    h.require(len(raw) <= limit, "G2 JSON capacity exceeded")

    def pairs(items: list[tuple[str, Any]]) -> Json:
        value: Json = {}
        for key, item in items:
            h.require(key not in value, "Duplicate G2 JSON key")
            value[key] = item
        return value

    def constant(_name: str) -> Any:
        raise h.RefusalError("Nonfinite G2 JSON constant")

    try:
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except (ValueError, UnicodeError):
        raise h.RefusalError("Invalid G2 JSON") from None
    h.require(isinstance(value, dict), "G2 object required")
    return dict(value)


def read(path: Path) -> Json:
    h.require(
        not path.is_symlink() and path.stat().st_size <= f.MAX_ENVELOPE_BYTES, "Invalid G2 artifact"
    )
    return bounded_json(path.read_bytes())


def quiet(snapshot: Json) -> Json:
    h.require(
        set(snapshot) == ROOT_FIELDS and snapshot["ready"] is True, "Exact ready snapshot required"
    )
    groups = snapshot["admin"]["credit_groups"]
    h.require(len(groups) == GROUP_COUNT, "Exactly four canonical accounts required")
    residue: Json = {}
    for name, group in groups.items():
        live = group["live"]
        amount = live["reserved_inflight_usd"]
        h.require(
            type(live["active_reservations"]) is int
            and live["active_reservations"] == 0
            and type(amount) in (int, float)
            and math.isfinite(amount)
            and 0 <= amount <= f.INFLIGHT_EPSILON,
            "Canonical account not quiet",
        )
        residue[name] = {"active_reservations": 0, "reserved_inflight_usd": amount}
    f.accounts(snapshot)
    counters(snapshot)
    return residue


def counters(snapshot: Json) -> Json:
    result: Json = {}
    h.require(isinstance(snapshot["request_counters"], list), "Counter list required")
    for line in snapshot["request_counters"]:
        h.require(isinstance(line, str), "Counter line required")
        key, amount = line.rsplit(" ", 1)
        h.require(key not in result, "Duplicate counter series")
        value = float(amount)
        h.require(math.isfinite(value) and value >= 0, "Invalid request counter")
        result[key] = value
    return result


def baseline_projection(snapshot: Json) -> Json:
    """Exactly the shared finance/policy/identity/counter baseline; metrics excluded."""
    residue = quiet(snapshot)
    return {
        "canonical_finances": f.accounts(snapshot),
        "quiet_residue": residue,
        "next_reset_utc": {
            k: v["live"]["next_reset_utc"] for k, v in snapshot["admin"]["credit_groups"].items()
        },
        "admin": {
            **{
                k: copy.deepcopy(snapshot["admin"][k])
                for k in ("config", "models", "model_aliases")
            },
            "credit_groups": {
                k: {
                    field: copy.deepcopy(value) for field, value in group.items() if field != "live"
                }
                for k, group in snapshot["admin"]["credit_groups"].items()
            },
        },
        **{
            k: copy.deepcopy(snapshot[k])
            for k in ROOT_FIELDS - {"admin", "metrics_sha256", "request_counters"}
        },
        "request_counters": copy.deepcopy(snapshot["request_counters"]),
    }


def snapshot_stable(before: Json, after: Json) -> None:
    left, right = baseline_projection(before), baseline_projection(after)
    for key in ("canonical_finances", "request_counters"):
        left.pop(key)
        right.pop(key)
    h.require(left == right, "G2 process/policy/reset/residue drift")


def case_transition(before: Json, after: Json, case: Json, usage: Json) -> float:
    snapshot_stable(before, after)
    debit = f.usage_cost(usage, case["model"], {case["model"]: SimpleNamespace(**case["pricing"])})
    h.require(
        debit is not None and math.isfinite(debit) and 0 <= debit <= case["reserve_usd"],
        "G2 debit exceeds retained reserve",
    )
    assert debit is not None
    h.verify_debit(f.accounts(before), f.accounts(after), case["group"], debit)
    # Strict counter parsing rejects duplicate and nonfinite series before the unchanged predicate.
    counters(before)
    counters(after)
    f.counter_check(before, after, case)
    return float(debit)


def configuration_hashes(values: dict[str, str]) -> Json:
    return {
        k: hashlib.sha256(v.encode()).hexdigest()
        for k, v in sorted(values.items())
        if k.startswith("FOUNDRY_")
    }


def production_cases(
    original: dict[str, str], current: dict[str, str], source_model: str, selected: dict[str, str]
) -> list[Json]:
    old, now = h.settings_from(original), h.settings_from(current)
    groups = {b.credit_group or name for name, b in old.backends.items() if b.credit_metered}
    h.require(
        len(old.backends) == BACKEND_COUNT
        and len(old.models) == ORIGINAL_POOL_COUNT
        and len(groups) == GROUP_COUNT,
        "Complete production roster required",
    )
    expected = p.maintenance_pools(original, source_model, selected)
    for field in ("FOUNDRY_BACKENDS_JSON", p.MODELS, p.PRICING, "FOUNDRY_MODEL_ALIASES_JSON"):
        h.require(
            json.loads(current.get(field, "{}")) == json.loads(expected.get(field, "{}")),
            "Original roster/deployment/pricing/alias drift",
        )
    h.require(
        now.retry_attempts == 0 and now.state_backend == "table", "Table/zero-retry batch required"
    )
    h.require(
        set(now.backends) == set(old.backends)
        and set(now.models) == set(old.models) | set(selected),
        "Roster superset required",
    )
    h.require(
        {b.credit_group or name for name, b in now.backends.items() if b.credit_metered} == groups,
        "Canonical group membership drift",
    )
    # The exact isolated-pool helper stays unchanged; projection is local after full validation.
    projection = now.model_copy(
        update={"models": {name: now.models[name] for name in selected}, "model_aliases": {}}
    )
    cases = h.cases_for(projection, list(selected))
    h.require(
        len(cases) == CASE_COUNT and len({case["group"] for case in cases}) == p.POOL_COUNT,
        "Two distinct canonical targets required",
    )
    return cases


def child_nonce(supervisor: str, role: str) -> str:
    return hashlib.sha256(("g2-four-case-v1:" + supervisor + ":" + role).encode()).hexdigest()[
        : f.NONCE_HEX_LENGTH
    ]


def packed(value: Any) -> str:
    result = base64.b64encode(
        zlib.compress(json.dumps(value, sort_keys=True, separators=(",", ":")).encode(), 9)
    ).decode()
    h.require(len(result.encode()) <= f.MAX_ARG_BYTES, "G2 argument capacity exceeded")
    return result


def child_argv(packet: Json, index: int) -> list[str]:
    case = packet["cases"][index]
    return [
        "--mode",
        "case",
        "--nonce",
        child_nonce(packet["supervisor_nonce"], "case:" + str(index)),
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


def options(packet: Json) -> Json:
    value = {
        "mode": "batch",
        "nonce": packet["supervisor_nonce"],
        "expires": str(packet["expires"]),
        "boot": packet["instance"]["boot_id"],
        "app-start": packet["instance"]["process_start_ticks"],
        "baseline-sha": packet["baseline_sha256"],
        "arm": packed({k: packet["instance"][k] for k in ARM_FIELDS}),
        "manifest-sha": h.digest(
            {"files": packet["source_binding"]["runtime"], "versions": packet["dependencies"]}
        ),
        "packages": packed(sorted(packet["dependencies"])),
        "cases": packed(
            [
                {
                    "index": i,
                    "case": case,
                    "child_nonce": child_nonce(packet["supervisor_nonce"], "case:" + str(i)),
                }
                for i, case in enumerate(packet["cases"])
            ]
        ),
    }
    value["binding"] = h.digest({"--" + k: v for k, v in value.items()})
    return value


def payload(packet: Json) -> bytes:
    argv = [
        "-c",
        *[part for key, value in options(packet).items() for part in ("--" + key, str(value))],
    ]
    h.require(
        len(argv) <= f.MAX_ARGV_ITEMS and all(len(x.encode()) <= f.MAX_ARG_BYTES for x in argv),
        "G2 argv capacity exceeded",
    )
    raw = json.dumps({"program": BATCH_PROGRAM, "argv": argv}, separators=(",", ":")).encode()
    h.require(len(raw) <= f.MAX_ENVELOPE_BYTES, "G2 envelope capacity exceeded")
    encoded = base64.b64encode(zlib.compress(raw, 9))
    h.require(len(encoded) <= f.MAX_PAYLOAD_BYTES, "G2 framed transfer capacity exceeded")
    return (
        b"\n".join(encoded[n : n + f.FRAME_BYTES] for n in range(0, len(encoded), f.FRAME_BYTES))
        + b"\n.\n"
    )


def command(packet: Json) -> str:
    nonce = packet["supervisor_nonce"]
    h.require(
        isinstance(nonce, str)
        and len(nonce) == f.NONCE_HEX_LENGTH
        and all(c in "0123456789abcdef" for c in nonce),
        "Invalid supervisor nonce",
    )
    code = (
        "exec(__import__('zlib').decompress(__import__('base64').b64decode('"
        + base64.b64encode(zlib.compress(f.LOADER_PROGRAM.encode(), 9)).decode()
        + "')))"
    )
    result = 'python -c "' + code + '" --nonce ' + nonce + " --source-sha256 " + BATCH_SHA
    h.require(
        len(result.encode()) < f.MAX_COMMAND_BYTES
        and len(quote_plus(result).encode()) < f.MAX_COMMAND_BYTES,
        "G2 launcher capacity exceeded",
    )
    return str(result)


def capacities(packet: Json) -> Json:
    argv = [
        "-c",
        *[part for key, value in options(packet).items() for part in ("--" + key, str(value))],
    ]
    raw = json.dumps({"program": BATCH_PROGRAM, "argv": argv}, separators=(",", ":")).encode()
    frames = payload(packet)
    launcher = command(packet)
    baseline = json.dumps(packet["instance"], separators=(",", ":")).encode()
    h.require(len(baseline) < f.MAX_RECORD_BYTES, "Actual baseline exceeds record capacity")
    # Fixed four dispatch counters plus bounded finite-number/schema growth.
    # This is a conservative pre-execution capacity witness, not a live transcript.
    counter_growth = sum(
        len(json.dumps({"model": c["model"], "backend": c["backend"], "status": 200}).encode())
        + 128
        for c in packet["cases"]
    )
    snapshot_bound = len(baseline) + counter_growth + SNAPSHOT_GROWTH_ALLOWANCE + SMALL_RECORD_BOUND
    stream_bound = (CASE_COUNT + 1) * snapshot_bound + (
        RECORD_COUNT - CASE_COUNT - 1
    ) * SMALL_RECORD_BOUND
    h.require(
        snapshot_bound <= f.MAX_RECORD_BYTES and stream_bound <= CONSOLE_BYTES,
        "G2 complete protocol capacity exceeded",
    )
    return {
        "snapshot_record_bound": snapshot_bound,
        "record_stream_bound": stream_bound,
        "argv_items": len(argv),
        "max_arg_bytes": max(len(x.encode()) for x in argv),
        "envelope_bytes": len(raw),
        "framed_bytes": len(frames),
        "launcher_bytes": len(launcher.encode()),
        "launcher_urlencoded_bytes": len(quote_plus(launcher).encode()),
        "baseline_bytes": len(baseline),
        "payload_sha256": hashlib.sha256(frames).hexdigest(),
    }


def source_binding() -> Json:
    paths = [
        Path(__file__),
        Path(f.__file__),
        Path(h.__file__),
        Path(p.__file__),
        h.ROOT / "pyproject.toml",
        h.ROOT / "tests/unit/test_production_table_batch.py",
    ]
    return {
        "files": {str(path.resolve()): h.file_hash(path) for path in paths},
        "runtime": f.runtime_sources(),
        "supervisor_sha256": BATCH_SHA,
        "child_sha256": hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest(),
        "snapshot_sha256": hashlib.sha256(h.SNAPSHOT_PROGRAM.encode()).hexdigest(),
        "loader_sha256": hashlib.sha256(f.LOADER_PROGRAM.encode()).hexdigest(),
    }


def prepare(  # noqa: PLR0913 -- Explicit immutable parent inputs.
    path: Path,
    *,
    original: dict[str, str],
    current: dict[str, str],
    source_model: str,
    selected: dict[str, str],
    instance: Json,
    resource: Json,
    dependencies: Json,
    evidence: dict[str, Path],
    operator_policy: Path,
) -> Json:
    h.private_directory(path)
    policy = f.load_operator_policy(operator_policy)
    if policy["predecessor"] is not None:
        f.policy_predecessor(policy)
    h.require(
        set(resource) == RESOURCE_FIELDS
        and all(isinstance(x, str) and x for x in resource.values()),
        "Exact parent resource binding required",
    )
    h.require(
        set(evidence) == REQUIRED_EVIDENCE and bool(dependencies),
        "Parent evidence/dependencies required",
    )
    cases = production_cases(original, current, source_model, selected)
    now = time.time()
    f.cycle_guard(instance, now + WINDOW_SECONDS)
    quiet(instance)
    groups = {
        b.credit_group or name
        for name, b in h.settings_from(current).backends.items()
        if b.credit_metered
    }
    h.require(
        set(instance["admin"]["credit_groups"]) == groups, "Baseline canonical membership drift"
    )
    h.require(instance["admin"]["config"]["retry_attempts"] == 0, "Observed zero retry required")
    h.require(
        instance["environment_sha256"] == configuration_hashes(current),
        "Observed full configuration mismatch",
    )
    reserve = sum(case["reserve_usd"] for case in cases)
    h.require(
        math.isfinite(reserve) and reserve + policy["retained_prior_usd"] <= policy["limit_usd"],
        "G2 aggregate reserve exceeds limit",
    )
    packet = {
        "schema": "g2-four-case-v1",
        "created": now,
        "expires": now + WINDOW_SECONDS,
        "run_id": uuid.uuid4().hex,
        "supervisor_nonce": uuid.uuid4().hex,
        "instance": copy.deepcopy(instance),
        "resource": copy.deepcopy(resource),
        "dependencies": copy.deepcopy(dependencies),
        "source_binding": source_binding(),
        "operator_policy": policy,
        "operator_policy_sha256": h.digest(policy),
        "original_configuration_sha256": configuration_hashes(original),
        "configuration_sha256": configuration_hashes(current),
        "cases": cases,
        "body_hashes": [h.digest(h.body_for(c["model"], c["stream"])) for c in cases],
        "baseline_sha256": h.digest(baseline_projection(instance)),
        "evidence": {
            name: {"path": str(file.resolve()), "sha256": h.file_hash(file)}
            for name, file in evidence.items()
        },
        "budget": {
            "g2_reserved_usd": reserve,
            "retained_g1_usd": policy["retained_prior_usd"],
            "combined_reserved_usd": reserve + policy["retained_prior_usd"],
            "limit_usd": policy["limit_usd"],
            "historical_unknown_usd": policy["historical_unknown_usd"],
        },
    }
    packet["capacities"] = capacities(packet)
    h.create(path / "prepared.json", packet)
    return load(path)


def load(path: Path) -> Json:
    h.private_directory(path)
    packet = read(path / "prepared.json")
    packet["packet_sha256"] = h.file_hash(path / "prepared.json")
    return packet


def check(packet: Json, path: Path, *, expected: Json | None = None) -> None:
    h.require(load(path) == packet, "Saved G2 packet drift")
    policy = f.packet_operator_policy(packet)
    if policy["predecessor"] is not None:
        f.policy_predecessor(policy)
    reserve = sum(case["reserve_usd"] for case in packet["cases"])
    h.require(
        packet["budget"]
        == {
            "g2_reserved_usd": reserve,
            "retained_g1_usd": policy["retained_prior_usd"],
            "combined_reserved_usd": reserve + policy["retained_prior_usd"],
            "limit_usd": policy["limit_usd"],
            "historical_unknown_usd": policy["historical_unknown_usd"],
        }
        and reserve + policy["retained_prior_usd"] <= policy["limit_usd"],
        "Frozen operator budget drift",
    )
    h.require(
        packet["schema"] == "g2-four-case-v1"
        and packet["expires"] - packet["created"] == WINDOW_SECONDS
        and packet["created"] <= time.time() < packet["expires"],
        "G2 immutable expiry failed",
    )
    h.require(
        source_binding() == packet["source_binding"] and capacities(packet) == packet["capacities"],
        "G2 source/payload drift",
    )
    h.require(
        packet["baseline_sha256"] == h.digest(baseline_projection(packet["instance"])),
        "G2 baseline binding drift",
    )
    h.require(
        packet["body_hashes"]
        == [h.digest(h.body_for(c["model"], c["stream"])) for c in packet["cases"]],
        "G2 body binding drift",
    )
    f.cycle_guard(packet["instance"], packet["expires"])
    for artifact in packet["evidence"].values():
        h.require(
            h.file_hash(Path(artifact["path"])) == artifact["sha256"], "Parent evidence drift"
        )
    if expected is not None:
        h.require(
            h.digest(baseline_projection(expected))
            == h.digest(baseline_projection(packet["instance"])),
            "Current baseline drift",
        )


def approve(packet: Json, approval: Path) -> None:
    value = read(approval)
    h.require(
        value
        == {
            "verdict": "approved",
            "packet_sha256": packet["packet_sha256"],
            "supervisor_sha256": BATCH_SHA,
            "operations": ["batch", "probe"],
        },
        "Exact G2 approval required",
    )


def consume_slots(packet: Json, path: Path) -> None:
    # All exclusive durable liabilities exist before any CLI launch. A partial failure never dispatches.
    for index, case in enumerate(packet["cases"]):
        h.create(
            path / ("slot-" + str(index) + "-consumed.json"),
            {
                "packet_sha256": packet["packet_sha256"],
                "index": index,
                "body_sha256": packet["body_hashes"][index],
                "reserve_usd": case["reserve_usd"],
                "possible_dispatch": True,
                "replay_permitted": False,
            },
        )
    h.create(
        path / "aggregate-consumed.json",
        {"packet_sha256": packet["packet_sha256"], "budget": packet["budget"], "slots": CASE_COUNT},
    )


def verify_slots(packet: Json, path: Path) -> None:
    for index, case in enumerate(packet["cases"]):
        h.require(
            read(path / ("slot-" + str(index) + "-consumed.json"))
            == {
                "packet_sha256": packet["packet_sha256"],
                "index": index,
                "body_sha256": packet["body_hashes"][index],
                "reserve_usd": case["reserve_usd"],
                "possible_dispatch": True,
                "replay_permitted": False,
            },
            "Retained slot drift",
        )
    h.require(
        read(path / "aggregate-consumed.json")
        == {
            "packet_sha256": packet["packet_sha256"],
            "budget": packet["budget"],
            "slots": CASE_COUNT,
        },
        "Aggregate retention drift",
    )


def invocation(packet: Json, path: Path, phase: str) -> None:
    h.require(phase in ("batch", "probe"), "Unknown G2 invocation")
    if phase == "probe":
        h.require(
            read(path / "exec-0-consumed.json")["phase"] == "batch", "Main invocation required"
        )
    index = 0 if phase == "batch" else 1
    h.create(
        path / ("exec-" + str(index) + "-consumed.json"),
        {"packet_sha256": packet["packet_sha256"], "phase": phase, "max_sessions": MAX_SESSIONS},
    )


def boundary(
    packet: Json, path: Path, observe: Callable[[], Json], *, final: Json | None = None
) -> None:
    check(packet, path)
    actual = observe()
    h.require(
        set(actual)
        == {
            "arm_instance",
            "resource",
            "configuration_sha256",
            "raw_deny",
            "public_status",
            "sole_table_worker",
            "seeds_verified",
            "dependencies",
        },
        "Exact parent boundary evidence required",
    )
    h.require(
        actual["resource"] == packet["resource"]
        and actual["configuration_sha256"] == packet["configuration_sha256"]
        and actual["raw_deny"] == f.DENY
        and type(actual["public_status"]) is int
        and actual["public_status"] == h.HTTP_DENIED
        and actual["sole_table_worker"] is True
        and actual["seeds_verified"] is True
        and actual["dependencies"] == packet["dependencies"],
        "Parent fence/resource/runtime predicate failed",
    )
    h.require(
        actual["arm_instance"] == {k: packet["instance"][k] for k in ARM_FIELDS},
        "Parent current ARM instance drift",
    )
    if final is not None:
        snapshot_stable(packet["instance"], final)
        f.cycle_guard(final, packet["expires"])
    check(packet, path)


def record_order() -> list[tuple[str, int | None]]:
    result: list[tuple[str, int | None]] = [("start", None), ("snapshot", 0)]
    for index in range(CASE_COUNT):
        result += [("child", index)] * 4 + [
            ("child_exit", index),
            ("snapshot", index + 1),
            ("accepted", index),
        ]
    return [*result, ("done", None)]


def record_position(value: Json, position: int) -> None:
    expected = record_order()
    h.require(position < len(expected), "Extra G2 record")
    kind, number = expected[position]
    h.require(
        value["kind"] == kind
        and (number is None or value.get("index", value.get("phase")) == number),
        "G2 record order mismatch",
    )
    if kind == "child":
        h.require(
            value["record"]["kind"] == ["start", "http", "terminal", "done"][(position - 2) % 7],
            "G2 child protocol order mismatch",
        )


def observation(raw: bytes, packet: Json) -> Json:
    value = bounded_json(raw)
    schema = {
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
        and kind in schema
        and set(value) == schema[kind] | {"kind", "nonce", "binding"},
        "G2 record schema mismatch",
    )
    h.require(
        value["nonce"] == packet["supervisor_nonce"]
        and value["binding"] == options(packet)["binding"],
        "G2 record binding mismatch",
    )
    if kind == "start":
        h.require(
            type(value["pid"]) is int
            and value["pid"] > 1
            and isinstance(value["start"], str)
            and value["start"].isdigit()
            and value["boot"] == packet["instance"]["boot_id"]
            and value["app_start"] == packet["instance"]["process_start_ticks"]
            and type(value["utc"]) in (int, float)
            and math.isfinite(value["utc"])
            and packet["created"] - f.CLOCK_SKEW_SECONDS <= value["utc"] < packet["expires"],
            "G2 supervisor identity mismatch",
        )
    elif kind == "snapshot":
        h.require(
            type(value["phase"]) is int
            and 0 <= value["phase"] <= CASE_COUNT
            and value["diagnostic_nonce"]
            == child_nonce(packet["supervisor_nonce"], "snapshot:" + str(value["phase"]))
            and type(value["pid"]) is int
            and value["pid"] > 1
            and value["exited"] is True,
            "G2 snapshot process mismatch",
        )
        quiet(value["snapshot"])
        f.cycle_guard(value["snapshot"], packet["expires"])
    elif kind in ("child", "child_exit", "accepted"):
        index = value["index"]
        h.require(type(index) is int and 0 <= index < CASE_COUNT, "G2 index mismatch")
        nonce = child_nonce(packet["supervisor_nonce"], "case:" + str(index))
        if kind == "child":
            h.require(
                isinstance(value["record"], dict)
                and f.observation(json.dumps(value["record"]).encode(), nonce) == value["record"],
                "G2 child schema/usage mismatch",
            )
        elif kind == "child_exit":
            h.require(
                type(value["pid"]) is int
                and value["pid"] > 1
                and isinstance(value["start"], str)
                and value["start"].isdigit()
                and value["child_nonce"] == nonce
                and type(value["exit_code"]) is int
                and value["exit_code"] == 0
                and value["survivors"] == [],
                "G2 natural wait/survivor proof missing",
            )
        else:
            h.require(
                h.response_usage({"status": "completed", "usage": value["usage"]}) == value["usage"]
                and type(value["debit_usd"]) in (int, float)
                and math.isfinite(value["debit_usd"])
                and value["debit_usd"] >= 0,
                "Invalid G2 settlement",
            )
    elif kind == "done":
        h.require(value["ok"] is True, "G2 completion failed")
    else:
        h.require(value["code"] == "batch_failed", "Unredacted G2 error")
    return value


def validate_records(values: list[Json], packet: Json) -> Json:
    h.require(len(values) == RECORD_COUNT, "G2 incomplete record chain")
    for pos, value in enumerate(values):
        observation(json.dumps(value).encode(), packet)
        record_position(value, pos)
    before = values[1]["snapshot"]
    h.require(
        h.digest(baseline_projection(before)) == packet["baseline_sha256"],
        "G2 actual initial baseline drift",
    )
    previous = h.digest(before)
    for index, case in enumerate(packet["cases"]):
        offset = 2 + index * 7
        child = [values[offset + n]["record"] for n in range(4)]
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
            "G2 child process drift",
        )
        debit = case_transition(before, after, case, child[2]["usage"])
        h.require(
            accepted["usage"] == child[2]["usage"]
            and accepted["debit_usd"] == debit
            and accepted["before_sha256"] == h.digest(before)
            and accepted["after_sha256"] == h.digest(after)
            and accepted["previous_sha256"] == previous
            and accepted["argv_sha256"] == h.digest(child_argv(packet, index)),
            "G2 settlement chain mismatch",
        )
        previous = h.digest(
            {k: v for k, v in accepted.items() if k not in {"kind", "nonce", "binding"}}
        )
        before = after
    return dict(before)


def exec_arguments(packet: Json) -> list[str]:
    target, resource = packet["instance"], packet["resource"]
    return [
        "az",
        "containerapp",
        "exec",
        "--subscription",
        resource["subscription"],
        "-g",
        resource["resource_group"],
        "-n",
        resource["app"],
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
    check(packet, path)
    verify_slots(packet, path)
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
                        check(packet, path)
                        loader = bounded_json(line.split(f.PREFIX, 1)[1])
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
                        check(packet, path)
                        value = observation(line.split(PREFIX, 1)[1], packet)
                        record_position(value, len(records))
                        h.create(path / ("batch-record-" + str(len(records)) + ".json"), value)
                        records.append(value)
                        h.require(value["kind"] != "error", "Supervisor failed; details withheld")
            if writable:
                h.require(time.monotonic() < transfer_end, "Batch stdin transfer exhausted")
                check(packet, path)
                verify_slots(packet, path)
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
                            "ready_sha256": h.file_hash(path / "batch-loader.json"),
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
                "done_sha256": h.file_hash(
                    path / ("batch-record-" + str(len(records) - 1) + ".json")
                ),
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


def _probe_collect(  # noqa: PLR0912, PLR0915 -- Explicit bounded PTY state and cleanup.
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
    end = time.monotonic() + f.EXEC_SECONDS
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
                h.require(total <= CONSOLE_BYTES, "Remote console capacity exceeded")
                payload.extend(chunk)
                while b"\n" in payload:
                    line, rest = payload.split(b"\n", 1)
                    payload[:] = rest
                    if f.PREFIX in line:
                        h.require(line.count(f.PREFIX) == 1, "Duplicate probe framing")
                        decoded = bounded_json(bytes(line.split(f.PREFIX, 1)[1]).strip())
                        record = f.observation(json.dumps(decoded).encode(), nonce)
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
                            transfer_end = min(end, time.monotonic() + f.TRANSFER_SECONDS)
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
                segment = stdin_payload[offset : offset + f.FRAME_BYTES]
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
                            "source_sha256": hashlib.sha256(f.REMOTE_PROGRAM.encode()).hexdigest(),
                            "payload_sha256": hashlib.sha256(stdin_payload).hexdigest(),
                            "bytes_sent": offset,
                            "ready_sha256": h.file_hash(path / f"{prefix}-loader.json"),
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
        h.require(f.PREFIX not in payload, "Incomplete trailing structured record")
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
                "done_sha256": h.file_hash(path / f"{prefix}-done.json"),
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


def probe(packet: Json, path: Path, start: Json) -> list[Json]:
    """One independent exec, unchanged fixed probe/loader and natural PTY closure."""
    nonce = child_nonce(packet["supervisor_nonce"], "probe")
    extra = {
        "target-pid": start["pid"],
        "target-start": start["start"],
        "target-boot": start["boot"],
        "target-nonce": packet["supervisor_nonce"],
    }
    opts = f.remote_options(packet, nonce, "probe", extra)
    args = exec_arguments(packet)
    args[-1] = f.remote_command(opts)
    sent = time.time()
    records = _probe_collect(
        args, path, "supervisor-exit", nonce, stdin_payload=f.remote_payload(opts)
    )
    h.require(
        [v["kind"] for v in records] == ["start", "probe", "done"],
        "Independent supervisor probe incomplete",
    )
    h.require(
        records[0]["boot"] == packet["instance"]["boot_id"]
        and records[0]["app_start"] == packet["instance"]["process_start_ticks"]
        and sent - f.CLOCK_SKEW_SECONDS <= records[0]["utc"] <= time.time() + f.CLOCK_SKEW_SECONDS,
        "Independent probe instance/clock drift",
    )
    # collect validates each unchanged probe record and writes natural CLI closure.
    for item in records:
        f.observation(json.dumps(item).encode(), nonce)
    h.require(
        read(path / "supervisor-exit-cli-closed.json")["exit_code"] == 0,
        "Independent probe CLI uncertain",
    )
    return records


def execute(path: Path, approval: Path, observe: Callable[[], Json]) -> Json:
    """Execute the two approved sessions once; all uncertainty retains all slots."""
    packet = load(path)
    approve(packet, approval)
    boundary(packet, path, observe)
    consume_slots(packet, path)
    verify_slots(packet, path)
    boundary(packet, path, observe)
    approve(packet, approval)
    invocation(packet, path, "batch")

    def launch_batch() -> list[Json]:
        # The shared pacer waits first; G2 owns its schema and rechecks afterward.
        check(packet, path)
        verify_slots(packet, path)
        approve(packet, approval)
        return collect(packet, path)

    values = f.paced_exec(launch_batch)
    final = validate_records(values, packet)
    boundary(packet, path, observe, final=final)
    verify_slots(packet, path)
    approve(packet, approval)
    invocation(packet, path, "probe")

    def launch_probe() -> list[Json]:
        check(packet, path)
        verify_slots(packet, path)
        approve(packet, approval)
        return probe(packet, path, values[0])

    result = f.paced_exec(launch_probe)
    boundary(packet, path, observe, final=final)
    verify_slots(packet, path)
    approve(packet, approval)
    receipt = {
        "accepted": True,
        "packet_sha256": packet["packet_sha256"],
        "supervisor_sha256": BATCH_SHA,
        "final_snapshot_sha256": h.digest(final),
        "records": len(values),
        "probe_sha256": h.digest(result),
        "budget": packet["budget"],
        "session_count": MAX_SESSIONS,
        "record_max_bytes": max(len(json.dumps(v, separators=(",", ":")).encode()) for v in values),
        "record_stream_bytes": sum(
            len(PREFIX) + len(json.dumps(v, separators=(",", ":")).encode()) + 1 for v in values
        ),
    }
    h.create(path / "completion.json", receipt)
    return receipt


def _function(module: Any, name: str, alias: str | None = None) -> str:
    source = Path(module.__file__).read_text()
    node = next(
        n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == name
    )
    text = ast.get_source_segment(source, node)
    assert text is not None
    return text.replace("def " + name + "(", "def " + (alias or name) + "(", 1) + "\n"


_REMOTE = r"""
import os,signal,time
START_MONOTONIC=time.monotonic()
ACTIVE_PID=None
def alarm(*_):
    if ACTIVE_PID is not None:
        try:os.killpg(ACTIVE_PID,signal.SIGKILL)
        except ProcessLookupError:pass
    os._exit(124)
signal.signal(signal.SIGALRM,alarm);signal.alarm(480)
import base64,copy,hashlib,json,math,select,subprocess,sys,time,zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from datetime import datetime
from foundry_router.credit import estimate_response_usage_cost
from importlib.metadata import version
Json=dict[str,Any]
TOLERANCE=0.000002
INFLIGHT_EPSILON=1e-12
MAX_INPUT=64
MAX_OUTPUT=128
MAX_RECORD_BYTES=65536
RESET_MARGIN_SECONDS=600
CASE_COUNT=4
GROUP_COUNT=4
SNAPSHOT_SECONDS=35
CHILD_SECONDS=55
CLEANUP_SECONDS=6
FINAL_MARGIN_SECONDS=8
def require(ok,message="invalid G2 batch"):
    if not ok:raise ValueError("invalid G2 batch")
def decode(raw):
    def pairs(items):
        result={}
        for key,value in items:require(key not in result);result[key]=value
        return result
    def constant(_):raise ValueError("invalid G2 batch")
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)
def unpack(value):
    require(isinstance(value,str) and len(value.encode())<=2048)
    decoder=zlib.decompressobj()
    raw=decoder.decompress(base64.b64decode(value,validate=True),65537)
    require(len(raw)<=65536 and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail)
    return decode(raw)
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
def ticks(pid):return Path('/proc/'+str(pid)+'/stat').read_text().rsplit(')',1)[1].split()[19]
def ident():return dict(pid=os.getpid(),start=ticks(os.getpid()),boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),app_start=ticks(1))
def emit(kind,**data):
    record=dict(kind=kind,nonce=opts['--nonce'],binding=opts['--binding'],**data)
    encoded=json.dumps(record,separators=(',',':'))
    require(len(encoded.encode())<=65536)
    print('FR_G2_BATCH:'+encoded,flush=True)
def survivors(nonce):
    found=[]
    for path in Path('/proc').iterdir():
        if path.name.isdigit() and int(path.name)!=os.getpid():
            try:args=(path/'cmdline').read_bytes().split(b'\0')
            except (FileNotFoundError,ProcessLookupError):continue
            if any(a==b'--nonce' and i+1<len(args) and args[i+1]==nonce.encode() for i,a in enumerate(args)):
                found.append(int(path.name))
    return found
def run_process(code,argv,seconds,prefix):
    global ACTIVE_PID
    end=time.monotonic()+seconds
    process=subprocess.Popen([sys.executable,'-c',code,*argv],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
    ACTIVE_PID=process.pid;output=bytearray()
    try:
        while time.monotonic()<end:
            require(process.stdout is not None)
            if select.select([process.stdout],[],[],0.1)[0]:
                chunk=os.read(process.stdout.fileno(),4096)
                if not chunk:break
                output.extend(chunk);require(len(output)<=65536)
        else:require(False)
        remaining=end-time.monotonic();require(remaining>0)
        require(process.wait(timeout=remaining)==0 and time.monotonic()<end)
        records=[]
        for line in output.splitlines(keepends=True):
            if prefix in line:
                require(line.count(prefix)==1 and line.endswith((b'\r',b'\n')))
                records.append(decode(line.split(prefix,1)[1]))
        return process.pid,records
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
def admission(pending,initial=False):
    needed=pending*(CHILD_SECONDS+SNAPSHOT_SECONDS+2*CLEANUP_SECONDS)+FINAL_MARGIN_SECONDS
    if initial:needed+=SNAPSHOT_SECONDS+CLEANUP_SECONDS
    require(deadline-time.monotonic()>=needed and time.time()+needed<float(opts['--expires']))
def runtime_guard():
    import foundry_router
    package=Path(foundry_router.__file__).resolve().parent
    files={str(p.relative_to(package)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(package.rglob('*.py'))}
    names=unpack(opts['--packages']);require(isinstance(names,list) and len(names)==len(set(names)))
    versions={name:version(name) for name in names}
    require(digest(dict(files=files,versions=versions))==opts['--manifest-sha'])
def diagnostic(phase):
    runtime_guard()
    n=child_nonce(opts['--nonce'],'snapshot:'+str(phase))
    wrapper='import os,signal;signal.signal(signal.SIGALRM,lambda *_:os._exit(124));signal.alarm(35);exec('+repr(SNAPSHOT_PROGRAM)+')'
    pid,lines=run_process(wrapper,['--nonce',n],35,b'G1_SNAPSHOT:')
    require(len(lines)==1 and survivors(n)==[])
    actual=lines[0];require(set(actual)==ROOT_FIELDS-set(ARM_FIELDS))
    actual.update(arm)
    require(actual['boot_id']==opts['--boot'] and actual['process_start_ticks']==opts['--app-start'])
    quiet(actual);cycle_guard(actual,float(opts['--expires']))
    emit('snapshot',phase=phase,snapshot=actual,pid=pid,diagnostic_nonce=n,exited=True)
    return actual
def main():
    global opts,arm,deadline
    require(len(sys.argv)%2==1)
    opts=dict(zip(sys.argv[1::2],sys.argv[2::2]))
    require(len(opts)*2==len(sys.argv)-1 and set(opts)=={'--mode','--nonce','--expires','--boot','--app-start','--baseline-sha','--arm','--cases','--binding','--manifest-sha','--packages'} and opts['--mode']=='batch')
    require(opts['--binding']==digest({k:v for k,v in opts.items() if k!='--binding'}))
    arm=unpack(opts['--arm']);require(set(arm)==set(ARM_FIELDS))
    cases=unpack(opts['--cases']);require(isinstance(cases,list) and len(cases)==4 and [x['index'] for x in cases]==list(range(4)))
    require(len({x['case']['model'] for x in cases})==2 and len({x['case']['group'] for x in cases})==2)
    require([x['case']['stream'] for x in cases]==[False,True,False,True])
    deadline=START_MONOTONIC+480
    who=ident();require(who['boot']==opts['--boot'] and who['app_start']==opts['--app-start'])
    admission(4,initial=True)
    emit('start',**who,utc=time.time())
    before=diagnostic(0)
    require(digest(baseline_projection(before))==opts['--baseline-sha'])
    previous=digest(before)
    for index,item in enumerate(cases):
        admission(4-index)
        runtime_guard()
        case=item['case'];n=child_nonce(opts['--nonce'],'case:'+str(index));require(item['child_nonce']==n)
        args=['--mode','case','--nonce',n,'--expires',opts['--expires'],'--boot',opts['--boot'],'--app-start',opts['--app-start'],'--model',case['model'],'--stream',str(case['stream']).lower()]
        pid,raw=run_process(REMOTE_PROGRAM,args,55,b'FR_TABLE_MAINT:')
        child=[child_observation(json.dumps(value).encode(),n) for value in raw]
        require([v['kind'] for v in child]==['start','http','terminal','done'])
        start=child[0];require(start['pid']==pid and start['boot']==opts['--boot'] and start['app_start']==opts['--app-start'])
        for value in child:emit('child',index=index,record=value)
        require(survivors(n)==[])
        emit('child_exit',index=index,pid=pid,start=start['start'],child_nonce=n,exit_code=0,survivors=[])
        after=diagnostic(index+1)
        usage=child[2]['usage'];debit=case_transition(before,after,case,usage)
        accepted=dict(index=index,usage=usage,debit_usd=debit,previous_sha256=previous,before_sha256=digest(before),after_sha256=digest(after),argv_sha256=digest(args))
        emit('accepted',**accepted);previous=digest(accepted);before=after
    runtime_guard();emit('done',ok=True);signal.alarm(0)
"""


_HELPERS = "".join(
    [
        _function(h, "accounts", "ledger_accounts"),
        _function(h, "unchanged"),
        _function(h, "verify_debit"),
        _function(h, "response_usage"),
        _function(f, "accounts"),
        _function(f, "counter_check"),
        _function(f, "usage_cost"),
        _function(f, "cycle_guard"),
        _function(f, "observation", "child_observation"),
    ]
)
_OWN_HELPERS = "".join(
    _function(SimpleNamespace(__file__=__file__), name)
    for name in (
        "quiet",
        "counters",
        "baseline_projection",
        "snapshot_stable",
        "case_transition",
        "child_nonce",
    )
)
BATCH_PROGRAM = (
    "from __future__ import annotations\nREMOTE_PROGRAM="
    + repr(f.REMOTE_PROGRAM)
    + "\nSNAPSHOT_PROGRAM="
    + repr(h.SNAPSHOT_PROGRAM)
    + "\nROOT_FIELDS=set("
    + repr(sorted(ROOT_FIELDS))
    + ")"
    + "\nARM_FIELDS="
    + repr(ARM_FIELDS)
    + "\n"
    + _REMOTE.split("def main():", 1)[0]
    + _HELPERS
    + "\nh=SimpleNamespace(require=require,RefusalError=ValueError,HTTP_OK=200,accounts=ledger_accounts,response_usage=response_usage,verify_debit=verify_debit)\n"
    + "f=SimpleNamespace(accounts=accounts,counter_check=counter_check,usage_cost=usage_cost,INFLIGHT_EPSILON=1e-12,NONCE_HEX_LENGTH=32)\n"
    + _OWN_HELPERS
    + "\ndef main():"
    + _REMOTE.split("def main():", 1)[1]
    + "\nif __name__=='__main__':\n    try:main()\n    except Exception:\n        try:emit('error',code='batch_failed')\n        except Exception:pass\n        sys.exit(1)\n"
)
BATCH_SHA = hashlib.sha256(BATCH_PROGRAM.encode()).hexdigest()
