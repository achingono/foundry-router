"""Resource ownership, faithful fixtures and real-helper benchmark checks."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import queue
import struct
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "quality"))
import azure_intake_benchmark as bench  # noqa: I001 -- namespace is added above


IMAGE = "example.invalid/router@sha256:" + "d" * 64


@pytest.mark.parametrize("size", [128, 4096, bench.PNG_CHUNK_BYTES + 80])
def test_png_generator_preserves_exact_size_and_valid_chunks(size):
    image = b"".join(bench.png_chunks(size))
    assert len(image) == size
    assert image[:8] == b"\x89PNG\r\n\x1a\n"
    position = 8
    kinds = []
    while position < len(image):
        count = struct.unpack(">I", image[position : position + 4])[0]
        kind = image[position + 4 : position + 8]
        data = image[position + 8 : position + 8 + count]
        crc = struct.unpack(">I", image[position + 8 + count : position + 12 + count])[0]
        assert crc == zlib.crc32(kind + data)
        if kind == b"IDAT":
            assert zlib.decompress(data) == b"\x00\x00\x00\x00\xff"
        kinds.append(kind)
        position += count + 12
    assert kinds[0] == b"IHDR" and kinds[-1] == b"IEND"


@pytest.mark.parametrize("size", [127, bench.MAX_CONTENT_BYTES + 1])
def test_png_refuses_outside_content_envelope(size):
    with pytest.raises(bench.BenchmarkError):
        list(bench.png_chunks(size))


@pytest.mark.parametrize("model_last", [False, True])
def test_streaming_fixture_matches_declared_wire_size_and_model_order(model_last):
    wire = b"".join(bench.fixture_chunks(512, model_last=model_last))
    assert len(wire) == bench.fixture_size(512, model_last=model_last)
    body = json.loads(wire)
    assert list(body)[-1 if model_last else 0] == "model"
    image = body["input"][0]["content"][0]["image_url"].split(",", 1)[1]
    assert base64.b64decode(image, validate=True) == b"".join(bench.png_chunks(512))


def test_base64_generator_preserves_odd_chunk_boundaries():
    pieces = iter([b"a", b"bcde", b"f", b"gh"])
    assert base64.b64decode(b"".join(bench.base64_chunks(pieces))) == b"abcdefgh"


@pytest.mark.parametrize("mode", bench.MODES[:-1])
@respx.mock
def test_worker_exercises_real_parse_estimate_rewrite_and_serialization(monkeypatch, mode):
    received = []

    def consume(request):
        body = json.loads(request.content)
        assert body["model"] == "benchmark-physical"
        received.append(len(request.content))
        return httpx.Response(
            200,
            json={
                "received_bytes": len(request.content),
                "sha256": hashlib.sha256(request.content).hexdigest(),
            },
        )

    respx.post(bench._MOCK_URL).mock(side_effect=consume)
    monkeypatch.setattr(
        bench,
        "memory_observation",
        lambda: {"cgroup_peak_bytes": 1000, "cgroup_limit_bytes": bench.MEMORY_BYTES},
    )
    client = TestClient(bench.worker_app(mode, bench.MAX_WIRE_BYTES))
    wire = b"".join(bench.fixture_chunks(512, model_last=True))
    response = client.post(
        "/benchmark",
        content=wire,
        headers={"Content-Type": "application/json", "Authorization": "Bearer benchmark-only"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["wire_bytes"] == len(wire)
    assert data["upstream_received_bytes"] == received[0]
    assert data["rewritten_model"] is True
    assert data["credit_admission_exercised"] is False
    body = json.loads(wire)
    settings = bench.benchmark_settings(bench.MAX_WIRE_BYTES)
    expected = bench.estimate_request_cost_checked(
        model="benchmark-model",
        operation="responses",
        body=body,
        pricing=settings.pricing,
        settings=settings,
    )
    assert data["estimated_input_tokens"] == expected.input_tokens
    assert data["estimated_cost_usd"] == expected.estimated_cost_usd
    assert (
        client.post(
            "/benchmark", json=body, headers={"Authorization": "Bearer benchmark-only"}
        ).status_code
        == 409
    )


@pytest.mark.parametrize("mode", bench.MODES[:-1])
def test_worker_failed_intake_never_calls_mock(mode):
    client = TestClient(bench.worker_app(mode, 100))
    response = client.post(
        "/benchmark",
        content=b"x" * 101,
        headers={"Content-Type": "application/json", "Authorization": "Bearer benchmark-only"},
    )
    assert response.status_code in {413, 500}
    assert response.json().get("rewritten_model") is None


def test_worker_auth_and_bad_mode():
    client = TestClient(bench.worker_app("current", 1024))
    assert client.get("/health/live").json() == {"ready": True}
    assert client.post("/benchmark", json={}).status_code == 401
    with pytest.raises(bench.BenchmarkError):
        bench.worker_app("other", 1024)


@pytest.mark.parametrize(
    "wire",
    [b'{"model":"x","model":"y"}', b'{"model":3}', b'{"model":"x","stream":0}', b"\xff", b"[1]"],
)
def test_minimal_parse_keeps_strict_object_and_duplicate_validation(wire):
    with pytest.raises(ValueError):
        bench._minimal_parse(bytearray(wire), 1024)


def test_mock_consumes_body_to_eof_without_buffering():
    client = TestClient(bench.mock_app())
    assert client.post("/consume", content=b"x" * 8192).json() == {
        "received_bytes": 8192,
        "sha256": hashlib.sha256(b"x" * 8192).hexdigest(),
    }


@pytest.mark.parametrize("value", ["x", "a" * 64, "a" * 129])
def test_cid_validation_and_no_symlink_cleanup(tmp_path, value):
    path = tmp_path / "container.cid"
    assert bench._owned_cid(path) is None
    path.write_text(value)
    assert bench._owned_cid(path) == (value if value == "a" * 64 else None)
    link = tmp_path / "link"
    link.symlink_to(path)
    assert bench._owned_cid(link) is None


@pytest.mark.parametrize("returncode,stdout", [(1, ""), (0, "x" * (bench.MAX_RESULT_BYTES + 1))])
def test_docker_errors_are_bounded_and_redacted(monkeypatch, returncode, stdout):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **_k: subprocess.CompletedProcess(a[0], returncode, stdout, "private error"),
    )
    with pytest.raises(bench.BenchmarkError, match="raw output withheld|exceeded"):
        bench.docker(["image", "inspect", IMAGE])


class _Event:
    def __init__(self):
        self.value = False

    def set(self):
        self.value = True

    def wait(self, _seconds):
        self.value = True
        return True

    def is_set(self):
        return self.value


class _Queue(queue.Queue):
    def close(self):
        pass


class _Process:
    def __init__(self, *, target, args):
        self.result = args[-1]

    def start(self):
        self.result.put({"samples": 3, "failures": 0, "maximum_seconds": 0.01})

    def join(self, _seconds):
        pass

    def is_alive(self):
        return False


def _mock_driver_result(content_bytes=1024, model_last=True, fixture_kind="image"):

    return {
        "wire_bytes": bench.fixture_size(
            content_bytes, model_last=model_last, fixture_kind=fixture_kind
        ),
        "cgroup_peak_bytes": 1000,
        "cgroup_limit_bytes": bench.MEMORY_BYTES,
        "rewritten_model": True,
        "benchmark_only_ceiling_override": True,
        "credit_admission_exercised": False,
        "readiness": {"samples": 3, "failures": 0, "maximum_seconds": 0.01},
    }


def _fake_docker(  # noqa: PLR0913, PLR0915 -- independent lifecycle fault injection
    monkeypatch,
    *,
    fail_run=False,
    wrong_owner=False,
    violation=None,
    wait_exit="0",
    raw_result=None,
    wait_timeout=False,
    cleanup_fail=False,
):
    calls = []
    resources = {}
    network_id = "a" * 64
    image_id = "sha256:" + "e" * 64
    ids = iter(["b" * 64, "c" * 64, "d" * 64])
    control = None
    content_bytes = 1024
    model_last = False
    fixture_kind = "image"
    checked = set()

    def docker(args, **kwargs):  # noqa: PLR0911 -- Docker lifecycle test double
        nonlocal control, content_bytes, model_last, fixture_kind
        calls.append(args)
        if args[:2] == ["image", "inspect"]:
            return json.dumps([{"Architecture": "amd64", "Os": "linux", "Id": image_id}])
        if args[:2] == ["network", "create"]:
            run_id = args[args.index("--label") + 1].split("=", 1)[1]
            resources[network_id] = {
                "Internal": True,
                "Labels": {"foundry-intake-benchmark": run_id},
            }
            return network_id
        if args[0] == "run":
            identity = next(ids)
            run_id = args[args.index("--label") + 1].split("=", 1)[1]
            role = args[args.index("--network-alias") + 1]
            Path(args[args.index("--cidfile") + 1]).write_text(identity)
            resources[identity] = {
                "Image": image_id,
                "Config": {
                    "Labels": {"foundry-intake-benchmark": "wrong" if wrong_owner else run_id}
                },
                "State": {"Status": "running", "Running": True, "ExitCode": 0, "OOMKilled": False},
                "HostConfig": {
                    "Memory": {
                        "mock": bench.MOCK_MEMORY_BYTES,
                        "worker": int(
                            next(
                                arg.split("=", 1)[1] for arg in args if arg.startswith("--memory=")
                            )
                        )
                        if role == "worker"
                        else bench.MEMORY_BYTES,
                        "driver": bench.DRIVER_MEMORY_BYTES,
                    }[role],
                    "MemorySwap": {
                        "mock": bench.MOCK_MEMORY_BYTES,
                        "worker": int(
                            next(
                                arg.split("=", 1)[1] for arg in args if arg.startswith("--memory=")
                            )
                        )
                        if role == "worker"
                        else bench.MEMORY_BYTES,
                        "driver": bench.DRIVER_MEMORY_BYTES,
                    }[role],
                    "NanoCpus": bench.CPU_NANOS if role == "worker" else bench.AUXILIARY_CPU_NANOS,
                    "PidsLimit": bench.PIDS_LIMIT,
                    "ReadonlyRootfs": True,
                    "Privileged": False,
                    "CapDrop": ["ALL"],
                    "SecurityOpt": ["no-new-privileges"],
                    "NetworkMode": network_id,
                    "PortBindings": {},
                    "Tmpfs": {"/scratch": bench._SCRATCH_OPTIONS}
                    if role == "worker"
                    and "--mode" in args
                    and args[args.index("--mode") + 1] == "process-spool"
                    else {},
                },
                "Mounts": [{"RW": False}] * (2 if role == "driver" else 1),
                "NetworkSettings": {
                    "Ports": {"8000/tcp": []},
                    "Networks": {"owned": {"NetworkID": network_id}},
                },
            }
            if violation is not None:
                violation(role, resources[identity])
            if role == "driver":
                mount = args[args.index("--mount", args.index("--mount") + 1) + 1]
                control = Path(mount.split("source=", 1)[1].split(",", 1)[0])
                assert not (control / "dispatch").exists()
                assert control.stat().st_mode & 0o777 == 0o755
                assert control.parent.stat().st_mode & 0o777 == 0o700
                content_bytes = int(args[args.index("--content-bytes") + 1])
                model_last = "--model-last" in args
                fixture_kind = args[args.index("--fixture-kind") + 1]
            if fail_run and identity == "c" * 64:
                raise subprocess.TimeoutExpired(args, 30)
            return identity
        if args[1] == "inspect":
            checked.add(args[-1])
            return json.dumps([resources[args[-1]]])
        if args[:2] == ["container", "wait"]:
            assert kwargs["timeout"] == bench.RUN_SECONDS
            assert checked == {network_id, "b" * 64, "c" * 64, "d" * 64}
            assert (control / "dispatch").is_file()
            if wait_timeout:
                raise subprocess.TimeoutExpired(args, bench.RUN_SECONDS)
            resources[args[-1]]["State"] = {
                "Status": "exited",
                "Running": False,
                "ExitCode": int(wait_exit),
                "OOMKilled": False,
            }
            return wait_exit
        if args[:2] == ["container", "stop"]:
            resources[args[-1]]["State"]["Running"] = False
            resources[args[-1]]["State"]["Status"] = "exited"
            return args[-1]
        if args[:2] == ["container", "logs"]:
            assert args[2:4] == ["--tail", "1"]
            return (
                raw_result
                if raw_result is not None
                else json.dumps(_mock_driver_result(content_bytes, model_last, fixture_kind))
            )
        if cleanup_fail and args[:2] == ["container", "rm"] and args[-1] == "d" * 64:
            raise bench.BenchmarkError("cleanup failed")
        return ""

    monkeypatch.setattr(bench, "docker", docker)
    return calls


def test_orchestration_uses_internal_network_limits_and_only_owned_cleanup(monkeypatch):
    calls = _fake_docker(monkeypatch)
    result = bench.run_case(IMAGE, "current", 1024, model_last=True)
    assert result["capacity_pass"] is True
    assert result["generator_mock_observer_outside_router_cgroup"] is True
    assert result["no_published_ports"] is True
    assert result["confinement_verified_before_dispatch"] is True
    assert result["role_states"]["driver"] == {
        "status": "exited",
        "running": False,
        "exit_code": 0,
        "oom_killed": False,
    }
    runs = [call for call in calls if call[0] == "run"]
    assert len(runs) == 3
    assert all(
        "--pull=never" in call and "--read-only" in call and "-p" not in call for call in runs
    )
    assert [call for call in calls if "rm" in call] == [
        ["container", "rm", "--force", "d" * 64],
        ["container", "rm", "--force", "c" * 64],
        ["container", "rm", "--force", "b" * 64],
        ["network", "rm", "a" * 64],
    ]


def test_run_timeout_cleans_valid_owned_cid_but_not_unknown_name(monkeypatch):
    calls = _fake_docker(monkeypatch, fail_run=True)
    result = bench.run_case(IMAGE, "current", 1024, model_last=False)
    assert result["capacity_pass"] is False
    assert result["pipeline_error"] == "TimeoutExpired"
    assert result["failure_stage"] == "worker_start"
    assert ["container", "rm", "--force", "c" * 64] in calls


def test_resource_label_mismatch_retains_container(monkeypatch):
    calls = _fake_docker(monkeypatch, wrong_owner=True)
    result = bench.run_case(IMAGE, "current", 1024, model_last=False)
    assert result["capacity_pass"] is False
    assert result["cleanup_errors"] == ["driver_retained", "worker_retained", "mock_retained"]
    assert not [call for call in calls if call[:2] == ["container", "rm"]]
    assert not [call for call in calls if call[:2] == ["container", "wait"]]


@pytest.mark.parametrize("role", ["worker", "mock", "driver"])
@pytest.mark.parametrize(
    "field,value",
    [
        ("Memory", 100),
        ("MemorySwap", -1),
        ("NanoCpus", 100),
        ("ReadonlyRootfs", False),
        ("Privileged", True),
        ("CapDrop", []),
        ("CapAdd", ["NET_ADMIN"]),
        ("SecurityOpt", []),
        ("PidsLimit", 1000),
        ("NetworkMode", "host"),
        ("PortBindings", {"8000/tcp": [{}]}),
    ],
)
def test_confinement_failure_prevents_dispatch(monkeypatch, role, field, value):
    def violate(selected, data):
        if selected == role:
            data["HostConfig"][field] = value

    calls = _fake_docker(monkeypatch, violation=violate)
    result = bench.run_case(IMAGE, "current", 1024, model_last=True)
    assert result["capacity_pass"] is False
    assert result["failure_stage"] == "confinement"
    assert not [call for call in calls if call[:2] == ["container", "wait"]]
    assert len(result["owned_container_ids"]) == 3


@pytest.mark.parametrize(
    "target,value",
    [
        ("State", {"Status": "exited", "Running": False, "ExitCode": 9, "OOMKilled": True}),
        ("Mounts", [{"RW": True}]),
        ("NetworkSettings", {"Networks": {"other": {"NetworkID": "f" * 64}}, "Ports": {}}),
        ("NetworkSettings", {"Networks": {"one": {"NetworkID": "a" * 64}, "two": {}}, "Ports": {}}),
        ("Image", "sha256:wrong"),
    ],
)
def test_state_mount_network_and_image_failures_prevent_dispatch(monkeypatch, target, value):
    def violate(role, data):
        if role == "worker":
            data[target] = value

    calls = _fake_docker(monkeypatch, violation=violate)
    result = bench.run_case(IMAGE, "current", 1024, model_last=True)
    assert not result["capacity_pass"]
    assert not [call for call in calls if call[:2] == ["container", "wait"]]
    if target == "State":
        assert result["role_states"]["worker"]["oom_killed"] is True
        assert result["role_states"]["worker"]["exit_code"] == 9


@pytest.mark.parametrize(
    "options,stage",
    [
        ({"wait_timeout": True}, "driver_wait"),
        ({"wait_exit": "9"}, "driver_result"),
        ({"raw_result": "[]"}, "driver_result"),
        ({"raw_result": "x" * (bench.MAX_RESULT_BYTES + 1)}, "driver_result"),
        ({"raw_result": '{"run_id":"spoof"}'}, "driver_result"),
        ({"raw_result": '{"wire_bytes":1}'}, "driver_result"),
    ],
)
def test_wait_and_result_failures_cleanup_and_keep_stage(monkeypatch, options, stage):
    calls = _fake_docker(monkeypatch, **options)
    result = bench.run_case(IMAGE, "current", 1024, model_last=False)
    assert result["capacity_pass"] is False
    assert result["failure_stage"] == stage
    assert len([call for call in calls if call[:2] == ["container", "rm"]]) == 3
    assert result["run_id"] != "spoof"


def test_owned_cleanup_failure_prevents_capacity_pass(monkeypatch):
    _fake_docker(monkeypatch, cleanup_fail=True)
    result = bench.run_case(IMAGE, "current", 1024, model_last=False)
    assert result["cleanup_errors"] == ["driver_retained"]
    assert not result["capacity_pass"]


def test_invalid_image_is_rejected_before_docker(monkeypatch):
    monkeypatch.setattr(bench, "docker", lambda *_a, **_k: pytest.fail("Docker must not run"))
    with pytest.raises(bench.BenchmarkError):
        bench.run_case("example.invalid/router:latest", "current", 1024, model_last=False)


@pytest.mark.parametrize("status", [200, 503])
def test_independent_readiness_observer_counts_latency_and_failures(monkeypatch, status):
    stop, ready, result = _Event(), _Event(), _Queue()
    monkeypatch.setattr(httpx, "get", lambda *_a, **_k: httpx.Response(status))
    bench._readiness_observer("http://127.0.0.1:1", stop, ready, result)
    values = result.get()
    assert ready.is_set()
    assert values["samples"] == 1
    assert values["failures"] == (0 if status == 200 else 1)


def test_results_are_exclusive_owner_only_files(tmp_path):
    tmp_path.chmod(0o700)
    path = tmp_path / "result.json"
    bench.write_result(path, {"numeric": 1})
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        bench.write_result(path, {})
    tmp_path.chmod(0o755)
    with pytest.raises(bench.BenchmarkError):
        bench.write_result(tmp_path / "second.json", {})


@pytest.mark.parametrize(
    "wire", ["[]", '{"a":1,"a":2}', '{"wire_bytes":NaN}', '{"role_states":{}}']
)
def test_driver_results_strictly_bound_shape_and_protected_metadata(wire):
    with pytest.raises(ValueError):
        bench._driver_result(wire)


def _fake_observer(monkeypatch, process_type=_Process):
    monkeypatch.setattr(
        bench.multiprocessing,
        "get_context",
        lambda _: SimpleNamespace(Event=_Event, Queue=lambda **_: _Queue(), Process=process_type),
    )


def test_driver_runs_gate_liveness_then_separate_observer_and_fixture(monkeypatch):
    stages = []
    monkeypatch.setattr(bench, "_wait_for_dispatch", lambda: stages.append("gate"))
    monkeypatch.setattr(bench, "_wait_for_liveness", lambda: stages.append("live"))
    _fake_observer(monkeypatch)

    def fixture(content_bytes, *, model_last, fixture_kind):
        stages.append("fixture")
        assert content_bytes == 1024 and model_last and fixture_kind == "image"
        return _mock_driver_result()

    monkeypatch.setattr(bench, "_send_fixture", fixture)
    result = bench.driver_case(1024, model_last=True)
    assert stages == ["gate", "live", "fixture"]
    assert "pipeline_error" not in result
    assert result["readiness"]["samples"] == 3


@pytest.mark.parametrize(
    "function,stage",
    [
        ("_wait_for_dispatch", "dispatch_gate"),
        ("_wait_for_liveness", "liveness"),
        ("_send_fixture", "fixture_pipeline"),
    ],
)
def test_driver_failures_preserve_stage_without_raw_error(monkeypatch, function, stage):
    monkeypatch.setattr(bench, "_wait_for_dispatch", lambda: None)
    monkeypatch.setattr(bench, "_wait_for_liveness", lambda: None)
    _fake_observer(monkeypatch)

    def fail(*_args, **_kwargs):
        raise bench.BenchmarkError("private error text")

    monkeypatch.setattr(bench, function, fail)
    result = bench.driver_case(1024, model_last=False)
    assert result["failure_stage"] == stage
    assert result["pipeline_error"] == "BenchmarkError"
    assert "private" not in json.dumps(result)


def test_dispatch_gate_waits_for_regular_file_and_times_out(monkeypatch, tmp_path):
    gate = tmp_path / "dispatch"
    monkeypatch.setattr(bench, "_DISPATCH_FILE", gate)
    monkeypatch.setattr(bench.time, "sleep", lambda _: gate.touch())
    bench._wait_for_dispatch()
    target = tmp_path / "target"
    target.touch()
    gate.unlink()
    gate.symlink_to(target)
    with pytest.raises(bench.BenchmarkError, match="regular file"):
        bench._wait_for_dispatch()
    gate.unlink()
    ticks = iter([0, 31])
    monkeypatch.setattr(bench.time, "monotonic", lambda: next(ticks))
    with pytest.raises(bench.BenchmarkError, match="dispatch gate deadline"):
        bench._wait_for_dispatch()


def test_liveness_waits_for_worker_and_mock_and_bounds_failure(monkeypatch):
    calls = []

    def healthy(url, **kwargs):
        calls.append(url)
        assert kwargs["trust_env"] is False
        return httpx.Response(200)

    monkeypatch.setattr(httpx, "get", healthy)
    bench._wait_for_liveness()
    assert calls == ["http://worker:8000/health/live", "http://mock:8000/health/live"]
    ticks = iter([0, 0, 31])
    monkeypatch.setattr(bench.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(bench.time, "sleep", lambda _: None)
    monkeypatch.setattr(httpx, "get", lambda *_a, **_k: httpx.Response(503))
    with pytest.raises(bench.BenchmarkError, match="liveness deadline"):
        bench._wait_for_liveness()


@pytest.mark.parametrize(
    "readiness",
    [
        None,
        {"samples": "1"},
        {"samples": 1, "failures": 0, "maximum_seconds": "0"},
        {"samples": 1, "failures": 0, "maximum_seconds": True},
        {"samples": 1, "failures": 0, "maximum_seconds": 3},
    ],
)
def test_malformed_or_slow_readiness_never_passes(monkeypatch, readiness):
    result = _mock_driver_result()
    result["readiness"] = readiness
    _fake_docker(monkeypatch, raw_result=json.dumps(result))
    assert not bench.run_case(IMAGE, "minimal", 1024, model_last=True)["capacity_pass"]


def test_fixture_streams_to_internal_worker_and_closes_on_rejection(monkeypatch):
    class Connection:
        def __init__(self, host, port, *, timeout):
            assert host == "worker" and port == 8000 and timeout == bench.RUN_SECONDS
            self.sent = bytearray()
            self.headers = {}
            self.closed = False

        def putrequest(self, method, path):
            assert (method, path) == ("POST", "/benchmark")

        def putheader(self, key, value):
            self.headers[key] = value

        def endheaders(self):
            pass

        def send(self, chunk):
            self.sent.extend(chunk)

        def getresponse(self):
            assert len(self.sent) == int(self.headers["Content-Length"])
            assert json.loads(self.sent)["model"] == "benchmark-model"
            return SimpleNamespace(status=413, read=lambda _bound: b'{"error":"rejected"}')

        def close(self):
            self.closed = True

    instances = []

    def connection(*args, **kwargs):
        obj = Connection(*args, **kwargs)
        instances.append(obj)
        return obj

    monkeypatch.setattr(bench.http.client, "HTTPConnection", connection)
    with pytest.raises(bench.BenchmarkError, match="unsupported metadata"):
        bench._send_fixture(512, model_last=True)
    assert instances[0].closed


@pytest.fixture
def spool_root(monkeypatch, tmp_path):
    monkeypatch.setattr(bench, "_SCRATCH_ROOT", tmp_path)
    return tmp_path


def _child_files(tmp_path, wire):
    folder = tmp_path / "private"
    folder.mkdir(mode=0o700)
    input_path, output_path = folder / "input", folder / "output"
    input_path.write_bytes(wire)
    output_path.touch(mode=0o600)
    input_path.chmod(0o600)
    return input_path, output_path


@pytest.mark.parametrize("model_last", [False, True])
def test_child_exact_httpx_bytes_estimator_and_bounded_metadata(tmp_path, model_last):
    wire = b"".join(bench.fixture_chunks(512, model_last=model_last))
    paths = _child_files(tmp_path, wire)
    result = bench.process_child(*paths, time.monotonic() + 30)
    assert "pipeline_error" not in result
    body = json.loads(wire)
    upstream, metrics = bench._upstream(body, {})
    expected = httpx.Request("POST", bench._MOCK_URL, json=upstream).content
    assert paths[1].read_bytes() == expected
    assert result["encoded_bytes"] == len(expected)
    assert result["upstream_sha256"] == hashlib.sha256(expected).hexdigest()
    assert result["estimated_input_tokens"] == metrics["estimated_input_tokens"]
    assert result["estimated_cost_usd"] == metrics["estimated_cost_usd"]
    assert len(json.dumps(result)) < bench.MAX_RESULT_BYTES
    assert set(result["child_phases"]) >= {
        "decode_seconds",
        "strict_parse_seconds",
        "encoding_seconds",
        "read_seconds",
        "output_write_close_seconds",
    }


@pytest.mark.parametrize(
    "body",
    [
        {"model": "benchmark-model", "input": "é😀", "max_output_tokens": 8},
        {
            "input": [{"role": "user", "content": "hello"}],
            "model": "benchmark-model",
            "tools": [
                {
                    "type": "function",
                    "name": "x",
                    "parameters": {"type": "object", "properties": {"x": {"type": "string"}}},
                }
            ],
        },
    ],
)
def test_child_unicode_whitespace_and_nested_json_match_httpx(tmp_path, body):
    wire = json.dumps(body, ensure_ascii=False, indent=2).encode()
    paths = _child_files(tmp_path, wire)
    result = bench.process_child(*paths, time.monotonic() + 30)
    assert "pipeline_error" not in result
    upstream, _ = bench._upstream(body, {})
    assert paths[1].read_bytes() == httpx.Request("POST", bench._MOCK_URL, json=upstream).content


@pytest.mark.parametrize(
    "wire",
    [
        b'{"model":"a","model":"b"}',
        b"\xff",
        b'{"model":"benchmark-model","stream":1}',
        b'{"model":"benchmark-model","input":NaN}',
        b"[]",
    ],
)
def test_child_strict_failure_does_not_write_output(tmp_path, wire):
    paths = _child_files(tmp_path, wire)
    result = bench.process_child(*paths, time.monotonic() + 30)
    assert result["pipeline_error"] in {"ValueError", "UnicodeDecodeError", "BenchmarkError"}
    assert result["failure_stage"] == "child_parse"
    assert paths[1].stat().st_size == 0


def test_child_actual_input_bound_and_deadline(tmp_path):
    paths = _child_files(tmp_path, b"x" * 512)
    result = bench.process_child(*paths, time.monotonic() + 30, limit=511)
    assert result["failure_stage"] == "child_read"
    assert paths[1].stat().st_size == 0
    assert bench.process_child(*paths, time.monotonic() - 1)["failure_stage"] == "child_read"


def test_giant_preflight_is_exact_for_canonical_ascii_and_refuses_other_shapes():
    body = json.loads(b"".join(bench.fixture_chunks(512, model_last=True)))
    body["model"] = "benchmark-physical"
    expected = len(httpx.Request("POST", bench._MOCK_URL, json=body).content)
    assert bench._encoding_preflight(body, bench.SMALL_PARITY_BYTES + 1, expected) == expected
    with pytest.raises(bench.BenchmarkError, match="exceeds output bound"):
        bench._encoding_preflight(body, bench.SMALL_PARITY_BYTES + 1, expected - 1)
    body["input"][0]["content"][0]["image_url"] += "é"
    with pytest.raises(bench.BenchmarkError, match="canonical ASCII"):
        bench._encoding_preflight(body, bench.SMALL_PARITY_BYTES + 1, bench.MAX_WIRE_BYTES)
    with pytest.raises(bench.BenchmarkError, match="shape"):
        bench._encoding_preflight(
            {"model": "x"}, bench.SMALL_PARITY_BYTES + 1, bench.MAX_WIRE_BYTES
        )


def test_child_preflight_refuses_before_full_encoding(monkeypatch, tmp_path):
    wire = b"".join(bench.fixture_chunks(512, model_last=True))
    paths = _child_files(tmp_path, wire)
    monkeypatch.setattr(bench, "_httpx_encoded", lambda _: pytest.fail("Full encoder must not run"))
    result = bench.process_child(*paths, time.monotonic() + 30, limit=len(wire))
    assert result["failure_stage"] == "child_preflight"
    assert paths[1].stat().st_size == 0


def test_spool_path_permissions_and_symlink_refused(tmp_path):
    paths = _child_files(tmp_path, b"x")
    bench._owned_spool_path(paths[0])
    paths[0].chmod(0o644)
    with pytest.raises(bench.BenchmarkError, match="ownership"):
        bench._owned_spool_path(paths[0])
    paths[0].chmod(0o600)
    paths[1].unlink()
    paths[1].symlink_to(paths[0])
    with pytest.raises(bench.BenchmarkError, match="identity"):
        bench._owned_spool_path(paths[1])


def test_write_all_handles_short_writes_and_refuses_no_progress():
    written = bytearray()

    class ShortWriter:
        def write(self, view):
            count = min(2, len(view))
            written.extend(view[:count])
            return count

    bench._write_all(ShortWriter(), b"abcdefg")
    assert written == b"abcdefg"
    with pytest.raises(bench.BenchmarkError, match="Incomplete"):
        bench._write_all(SimpleNamespace(write=lambda _: 0), b"x")


@pytest.mark.asyncio
async def test_cancellation_waits_for_actual_file_io_completion():
    started, released, completed = threading.Event(), threading.Event(), threading.Event()

    def operation():
        started.set()
        assert released.wait(3)
        completed.set()

    task = asyncio.create_task(bench._completed_io(operation))
    await asyncio.to_thread(started.wait, 3)
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done() and not completed.is_set()
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done()
    released.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert completed.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data", [b"[]", b'{"private":"payload"}', b"x" * (bench.MAX_RESULT_BYTES + 1)]
)
async def test_child_metadata_is_bounded_and_allowlisted(data):
    stream = asyncio.StreamReader()
    stream.feed_data(data)
    stream.feed_eof()
    with pytest.raises(ValueError):
        await bench._metadata_read(stream)


class _FakeChild:
    def __init__(self, *, running=True, refuses_terminate=False, refuses_kill=False):
        self.returncode = None if running else 0
        self.pid = 12345
        self.refuses_terminate = refuses_terminate
        self.refuses_kill = refuses_kill
        self.calls = []

    def terminate(self):
        self.calls.append("terminate")
        if not self.refuses_terminate:
            self.returncode = -15

    def kill(self):
        self.calls.append("kill")
        if not self.refuses_kill:
            self.returncode = -9

    async def wait(self):
        if self.returncode is None:
            raise TimeoutError
        return self.returncode


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refuses_terminate,refuses_kill,cleaned",
    [(False, False, True), (True, False, True), (True, True, False)],
)
async def test_owned_child_termination_and_unproven_spool_retention(
    spool_root, refuses_terminate, refuses_kill, cleaned
):
    case = bench.SpoolCase()
    assert case.directory.parent == spool_root
    child = _FakeChild(refuses_terminate=refuses_terminate, refuses_kill=refuses_kill)
    case.child = child
    assert await case.close() is cleaned
    if cleaned:
        assert not case.directory.exists()
    else:
        assert case.termination == "unproven"
        assert case.directory.exists() and all(p.exists() for p in case.paths)
        child.returncode = -9
        assert await case.close()
    assert child.calls == (["terminate", "kill"] if refuses_terminate else ["terminate"])


@pytest.mark.asyncio
async def test_parent_spool_pipeline_real_child_byte_parity_and_cleanup(monkeypatch, spool_root):
    wire = b"".join(bench.fixture_chunks(512, model_last=True))

    class Request:
        async def stream(self):
            for offset in range(0, len(wire), 37):
                yield wire[offset : offset + 37]

        async def is_disconnected(self):
            return False

    async def mock(content, size, digest):
        received = bytearray()
        async for chunk in content:
            assert len(chunk) <= bench.IO_CHUNK_BYTES
            received.extend(chunk)
        assert len(received) == size and hashlib.sha256(received).hexdigest() == digest
        assert len(list(spool_root.iterdir())) == 1
        return {"upstream_received_bytes": size, "upstream_sha256": digest}

    monkeypatch.setattr(bench, "_mock_forward", mock)
    result = {"phases": {}}
    await bench._spool_pipeline(Request(), bench.MAX_WIRE_BYTES, result, time.monotonic() + 30)
    assert result["child_exit_proven"] and result["child_exit_code"] == 0
    assert result["spool_cleanup_proven"] and result["child_termination"] == "exited"
    assert not list(spool_root.iterdir())
    assert result["wire_bytes"] == len(wire)


@pytest.mark.asyncio
async def test_crossing_input_chunk_does_not_write_or_start_child(monkeypatch, spool_root):
    seen = []
    real_write = bench._write_all

    def write(handle, chunk):
        seen.append(len(chunk))
        real_write(handle, chunk)

    monkeypatch.setattr(bench, "_write_all", write)

    class Request:
        async def stream(self):
            yield b"a" * 7
            yield b"b" * 4

    result = {"phases": {}}
    with pytest.raises(bench.BenchmarkError, match="Input spool"):
        await bench._spool_pipeline(Request(), 10, result, time.monotonic() + 30)
    assert seen == [7] and result["spool_cleanup_proven"]
    assert not list(spool_root.iterdir())


@pytest.mark.asyncio
async def test_child_disconnection_watcher_rejects_before_termination():
    child = _FakeChild()

    class Request:
        async def is_disconnected(self):
            return True

    with pytest.raises(bench.BenchmarkError, match="disconnected"):
        await bench._disconnect_watch(Request(), child)


@pytest.mark.asyncio
async def test_parent_cancellation_terminates_live_child_before_spool_cleanup(
    monkeypatch, spool_root
):
    entered = asyncio.Event()
    child = _FakeChild()

    async def waiting(self, _deadline, _request):
        self.child = child
        entered.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(bench.SpoolCase, "child_result", waiting)

    class Request:
        async def stream(self):
            yield b"{}"

    result = {"phases": {}}
    task = asyncio.create_task(
        bench._spool_pipeline(Request(), bench.MAX_WIRE_BYTES, result, time.monotonic() + 30)
    )
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert child.calls == ["terminate"] and child.returncode == -15
    assert result["spool_cleanup_proven"] and not list(spool_root.iterdir())


@pytest.mark.asyncio
async def test_parent_unknown_child_termination_never_cleans_spool(monkeypatch, spool_root):
    child = _FakeChild(refuses_terminate=True, refuses_kill=True)

    async def failed(self, _deadline, _request):
        self.child = child
        raise bench.BenchmarkError("child failed")

    monkeypatch.setattr(bench.SpoolCase, "child_result", failed)

    class Request:
        async def stream(self):
            yield b"{}"

    result = {"phases": {}}
    with pytest.raises(bench.BenchmarkError):
        await bench._spool_pipeline(Request(), bench.MAX_WIRE_BYTES, result, time.monotonic() + 30)
    assert not result["spool_cleanup_proven"]
    assert result["failure_stage"] == "child_termination_unproven"
    assert len(list(spool_root.iterdir())) == 1


def test_process_mode_requires_actual_scratch_mount_before_dispatch(monkeypatch):
    def violate(role, data):
        if role == "worker":
            data["HostConfig"]["Tmpfs"] = {"/scratch": "size=999g"}

    calls = _fake_docker(monkeypatch, violation=violate)
    result = bench.run_case(IMAGE, "process-spool", 1024, model_last=True)
    assert not result["capacity_pass"]
    assert result["failure_stage"] == "confinement"
    assert not [call for call in calls if call[:2] == ["container", "wait"]]


@pytest.mark.parametrize(
    "proof,value",
    [
        ("child_exit_proven", False),
        ("spool_cleanup_proven", False),
        ("child_exit_code", 9),
        ("child_termination", "unproven"),
    ],
)
def test_process_capacity_requires_exit_and_spool_cleanup_proof(monkeypatch, proof, value):
    result = _mock_driver_result()
    result.update(
        {
            "mode": "process-spool",
            "child_exit_proven": True,
            "spool_cleanup_proven": True,
            "child_exit_code": 0,
            "child_termination": "exited",
        }
    )
    result[proof] = value
    _fake_docker(monkeypatch, raw_result=json.dumps(result))
    assert not bench.run_case(IMAGE, "process-spool", 1024, model_last=True)["capacity_pass"]


@respx.mock
def test_process_worker_route_real_child_httpx_stream_digest_and_owned_cleanup(
    monkeypatch, spool_root
):
    observed = []

    def consume(request):
        observed.append(request.content)
        assert request.headers["content-type"] == "application/json"
        assert int(request.headers["content-length"]) == len(request.content)
        assert "transfer-encoding" not in request.headers
        return httpx.Response(
            200,
            json={
                "received_bytes": len(request.content),
                "sha256": hashlib.sha256(request.content).hexdigest(),
            },
        )

    respx.post(bench._MOCK_URL).mock(side_effect=consume)
    monkeypatch.setattr(
        bench,
        "memory_observation",
        lambda: {"cgroup_peak_bytes": 1000, "cgroup_limit_bytes": bench.MEMORY_BYTES},
    )
    client = TestClient(bench.worker_app("process-spool", bench.MAX_WIRE_BYTES))
    response = client.post(
        "/benchmark",
        content=b"".join(bench.fixture_chunks(512, model_last=True)),
        headers={"Content-Type": "application/json", "Authorization": "Bearer benchmark-only"},
    )
    assert response.status_code == 200, response.json()
    data = response.json()
    assert (
        data["child_exit_proven"]
        and data["spool_cleanup_proven"]
        and data["child_termination"] == "exited"
    )
    assert len(observed) == 1 and data["upstream_received_bytes"] == len(observed[0])
    assert data["loop"]["samples"] > 0
    assert not list(spool_root.iterdir())
    assert (
        client.post(
            "/benchmark", json={}, headers={"Authorization": "Bearer benchmark-only"}
        ).status_code
        == 409
    )


@pytest.mark.asyncio
async def test_nonzero_child_failure_stage_is_preserved_and_output_not_forwarded(
    monkeypatch, spool_root
):
    class Request:
        async def stream(self):
            yield b'{"model":"x","model":"y"}'

        async def is_disconnected(self):
            return False

    async def unexpected(*_args):
        pytest.fail("Failed child must not forward")

    monkeypatch.setattr(bench, "_mock_forward", unexpected)
    result = {"phases": {}}
    with pytest.raises(bench.BenchmarkError):
        await bench._spool_pipeline(Request(), bench.MAX_WIRE_BYTES, result, time.monotonic() + 30)
    assert result["failure_stage"] == "child_parse"
    assert result["child_exit_code"] == 1 and result["child_exit_proven"]
    assert result["spool_cleanup_proven"] and not list(spool_root.iterdir())


def test_partial_spool_creation_failure_removes_only_created_files(monkeypatch, spool_root):
    real_open = bench.os.open

    def fail_output(path, *args, **kwargs):
        if str(path).endswith("/output"):
            raise OSError("fixture creation failure")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(bench.os, "open", fail_output)
    with pytest.raises(OSError):
        bench.SpoolCase()
    assert not list(spool_root.iterdir())


def test_unknown_child_state_forces_exact_worker_stop_before_scratch_removal(monkeypatch):
    data = _mock_driver_result()
    data.update(
        {
            "mode": "process-spool",
            "child_exit_proven": False,
            "spool_cleanup_proven": False,
            "child_termination": "unproven",
            "pipeline_error": "BenchmarkError",
            "failure_stage": "child_termination_unproven",
        }
    )
    calls = _fake_docker(monkeypatch, raw_result=json.dumps(data), wait_exit="1")
    result = bench.run_case(IMAGE, "process-spool", 1024, model_last=True)
    stopped = ["container", "stop", "--time", "5", "c" * 64]
    removed = ["container", "rm", "--force", "c" * 64]
    assert calls.index(stopped) < calls.index(removed)
    assert result["forced_worker_shutdown"] and result["worker_tree_exit_proven"]
    assert not result["capacity_pass"] and result["failure_stage"] == "child_termination_unproven"


@pytest.mark.asyncio
async def test_outbound_disconnect_after_child_exit_cleans_owned_spool(monkeypatch, spool_root):
    class Request:
        disconnected = False

        async def stream(self):
            yield b"".join(bench.fixture_chunks(512, model_last=True))

        async def is_disconnected(self):
            return self.disconnected

    request = Request()

    async def disconnected(content, _size, _digest):
        request.disconnected = True
        async for _chunk in content:
            pytest.fail("Disconnected output must not send a chunk")

    monkeypatch.setattr(bench, "_mock_forward", disconnected)
    result = {"phases": {}}
    with pytest.raises(bench.BenchmarkError, match="outbound"):
        await bench._spool_pipeline(request, bench.MAX_WIRE_BYTES, result, time.monotonic() + 30)
    assert result["child_exit_proven"] and result["spool_cleanup_proven"]
    assert result["failure_stage"] == "outbound_spool" and not list(spool_root.iterdir())


@pytest.mark.parametrize("fixture_kind", bench.FIXTURE_KINDS)
@pytest.mark.parametrize("model_last", [False, True])
def test_narrow_unicode_fixture_exact_wire_size_and_shape(fixture_kind, model_last):
    wire = b"".join(bench.fixture_chunks(512, model_last=model_last, fixture_kind=fixture_kind))
    assert len(wire) == bench.fixture_size(512, model_last=model_last, fixture_kind=fixture_kind)
    body = json.loads(wire)
    assert list(body)[-1 if model_last else 0] == "model"
    if fixture_kind == "text-unicode":
        assert isinstance(body["input"], str) and body["input"].endswith("😀")
        assert len(body["input"].encode()) == 512
    else:
        encoded = body["input"][0]["content"][0]["image_url"].split(",", 1)[1]
        assert len(base64.b64decode(encoded)) == 512
    if fixture_kind.startswith("image-unicode"):
        assert body["instructions"] == bench._ORDINARY_INSTRUCTIONS
        assert body["metadata"] == bench._ORDINARY_METADATA
        assert wire.isascii() is (fixture_kind == "image-unicode-escaped")


def test_literal_and_escaped_unicode_image_have_identical_parsed_semantics():
    literal = b"".join(bench.fixture_chunks(4096, model_last=True, fixture_kind="image-unicode"))
    escaped = b"".join(
        bench.fixture_chunks(4096, model_last=True, fixture_kind="image-unicode-escaped")
    )
    assert literal != escaped and json.loads(literal) == json.loads(escaped)
    assert len(escaped) > len(literal)


@pytest.mark.parametrize("fixture_kind", ["image-unicode", "image-unicode-escaped", "text-unicode"])
def test_narrow_unicode_preflight_matches_actual_httpx_encoding(fixture_kind):
    body = json.loads(
        b"".join(bench.fixture_chunks(512, model_last=True, fixture_kind=fixture_kind))
    )
    body["model"] = "benchmark-physical"
    expected = len(httpx.Request("POST", bench._MOCK_URL, json=body).content)
    assert bench._encoding_preflight(body, bench.SMALL_PARITY_BYTES + 1, expected) == expected
    with pytest.raises(bench.BenchmarkError, match="output bound"):
        bench._encoding_preflight(body, bench.SMALL_PARITY_BYTES + 1, expected - 1)


@pytest.mark.parametrize("fixture_kind", ["image-unicode", "image-unicode-escaped"])
def test_unicode_image_child_real_parse_estimate_httpx_byte_parity(tmp_path, fixture_kind):
    wire = b"".join(
        bench.fixture_chunks(bench.IO_CHUNK_BYTES, model_last=True, fixture_kind=fixture_kind)
    )
    paths = _child_files(tmp_path, wire)
    result = bench.process_child(*paths, time.monotonic() + 30)
    assert "pipeline_error" not in result, result
    upstream, metrics = bench._upstream(json.loads(wire), {})
    expected = httpx.Request("POST", bench._MOCK_URL, json=upstream).content
    assert paths[1].read_bytes() == expected
    assert result["upstream_sha256"] == hashlib.sha256(expected).hexdigest()
    assert result["estimated_input_tokens"] == metrics["estimated_input_tokens"]


def test_eight_mib_text_late_emoji_current_parser_actual_httpx_parity(tmp_path):
    wire = b"".join(
        bench.fixture_chunks(
            bench.MAX_TEXT_FIXTURE_BYTES, model_last=True, fixture_kind="text-unicode"
        )
    )
    assert len(wire) == bench.fixture_size(
        bench.MAX_TEXT_FIXTURE_BYTES, model_last=True, fixture_kind="text-unicode"
    )
    paths = _child_files(tmp_path, wire)
    result = bench.process_child(*paths, time.monotonic() + 30)
    assert "pipeline_error" not in result, result
    upstream, _ = bench._upstream(json.loads(wire), {})
    expected = httpx.Request("POST", bench._MOCK_URL, json=upstream).content
    assert paths[1].read_bytes() == expected and result["encoded_bytes"] == len(expected)
    assert len(json.loads(wire)["input"].encode()) == bench.MAX_TEXT_FIXTURE_BYTES


def test_narrow_fixture_rejects_unapproved_size_shape_and_metadata():
    with pytest.raises(bench.BenchmarkError, match="size"):
        bench.fixture_size(
            bench.MAX_TEXT_FIXTURE_BYTES + 1, model_last=True, fixture_kind="text-unicode"
        )
    with pytest.raises(bench.BenchmarkError, match="fixture"):
        bench.fixture_edges(model_last=True, fixture_kind="other")
    body = json.loads(
        b"".join(bench.fixture_chunks(512, model_last=True, fixture_kind="image-unicode"))
    )
    body["instructions"] = "unapproved" * 1000
    with pytest.raises(bench.BenchmarkError, match="Unicode metadata"):
        bench._encoding_preflight(body, bench.SMALL_PARITY_BYTES + 1, bench.MAX_WIRE_BYTES)
    text = {
        "model": "benchmark-physical",
        "input": "arbitrary Unicode text😀",
        "max_output_tokens": 8,
        "stream": False,
    }
    with pytest.raises(bench.BenchmarkError, match="text fixture"):
        bench._encoding_preflight(text, bench.SMALL_PARITY_BYTES + 1, bench.MAX_WIRE_BYTES)


def test_native_six_gib_inspection_and_target_eight_gib_gate_are_separate(monkeypatch):
    data = _mock_driver_result()
    data["cgroup_limit_bytes"] = bench.NATIVE_MEMORY_BYTES
    data["cgroup_peak_bytes"] = int(bench.MEMORY_BYTES * 0.69)
    calls = _fake_docker(monkeypatch, raw_result=json.dumps(data))
    result = bench.run_case(
        IMAGE, "current", 1024, model_last=True, worker_memory_bytes=bench.NATIVE_MEMORY_BYTES
    )
    assert result["capacity_pass"]
    assert result["target_memory_bytes"] == bench.MEMORY_BYTES
    assert result["enforced_memory_bytes"] == bench.NATIVE_MEMORY_BYTES
    assert result["cgroup_limit_bytes"] == bench.NATIVE_MEMORY_BYTES
    worker = next(call for call in calls if call[0] == "run" and "worker" in call)
    assert (
        f"--memory={bench.NATIVE_MEMORY_BYTES}" in worker
        and f"--memory-swap={bench.NATIVE_MEMORY_BYTES}" in worker
    )


@pytest.mark.parametrize("field", ["Memory", "MemorySwap"])
def test_native_requested_memory_mismatch_prevents_dispatch(monkeypatch, field):
    def violate(role, data):
        if role == "worker":
            data["HostConfig"][field] = bench.MEMORY_BYTES

    calls = _fake_docker(monkeypatch, violation=violate)
    result = bench.run_case(
        IMAGE, "current", 1024, model_last=True, worker_memory_bytes=bench.NATIVE_MEMORY_BYTES
    )
    assert not result["capacity_pass"] and result["failure_stage"] == "confinement"
    assert not [call for call in calls if call[:2] == ["container", "wait"]]


def test_native_cgroup_report_must_match_enforced_limit(monkeypatch):
    _fake_docker(monkeypatch)
    result = bench.run_case(
        IMAGE, "current", 1024, model_last=True, worker_memory_bytes=bench.NATIVE_MEMORY_BYTES
    )
    assert result["cgroup_limit_bytes"] == bench.MEMORY_BYTES
    assert result["enforced_memory_bytes"] == bench.NATIVE_MEMORY_BYTES
    assert not result["capacity_pass"]


@pytest.mark.parametrize(
    "memory", [4 * 1024**3, 7 * 1024**3, True, float(bench.NATIVE_MEMORY_BYTES)]
)
def test_only_explicit_six_or_eight_gib_before_docker(monkeypatch, memory):
    monkeypatch.setattr(
        bench, "docker", lambda *_a, **_k: pytest.fail("No Docker operation allowed")
    )
    with pytest.raises(bench.BenchmarkError):
        bench.run_case(IMAGE, "current", 1024, model_last=True, worker_memory_bytes=memory)


def test_fixture_kind_reaches_driver_with_truthful_expected_size(monkeypatch):
    calls = _fake_docker(monkeypatch)
    result = bench.run_case(
        IMAGE, "current", 1024, model_last=True, fixture_kind="image-unicode-escaped"
    )
    assert result["capacity_pass"]
    assert result["fixture_kind"] == "image-unicode-escaped"
    assert result["expected_wire_bytes"] == bench.fixture_size(
        1024, model_last=True, fixture_kind="image-unicode-escaped"
    )
    driver = next(call for call in calls if call[0] == "run" and "driver" in call)
    assert driver[driver.index("--fixture-kind") + 1] == "image-unicode-escaped"
