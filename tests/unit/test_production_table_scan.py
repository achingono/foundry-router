"""No live Azure/provider traffic: scan, terminal and receipt boundaries."""

from __future__ import annotations

import asyncio
import copy
import errno
import hashlib
import importlib.util
import io
import json
import signal
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/quality"))
SPEC = importlib.util.spec_from_file_location(
    "production_table_scan", ROOT / "scripts/quality/production_table_scan.py"
)
assert SPEC and SPEC.loader
s = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(s)
NONCE, PROBE_NONCE = "a" * 32, "b" * 32
CLIENT = "00000000-0000-0000-0000-000000000001"
BOOT = "00000000-0000-0000-0000-000000000002"
SUB = "00000000-0000-0000-0000-000000000003"
PRINCIPAL = "00000000-0000-0000-0000-000000000004"


@pytest.fixture
def context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, Any], Any, Path]:
    tmp_path.chmod(0o700)
    monkeypatch.setattr(s.f, "STATE_ROOT", tmp_path)
    app_id = (
        f"/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.App/containerApps/production"
    )
    identity_id = f"/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/runtime"
    app = {
        "id": app_id,
        "identity": {
            "type": "UserAssigned",
            "userAssignedIdentities": {identity_id: {"clientId": CLIENT, "principalId": PRINCIPAL}},
        },
        "properties": {
            "configuration": {"ingress": {"ipSecurityRestrictions": []}, "secrets": []},
            "template": {
                "containers": [{"name": "router", "image": "synthetic@sha256:" + "c" * 64}],
                "scale": {"minReplicas": 1, "maxReplicas": 1},
            },
        },
    }
    writer = {
        "name": "replica",
        "revision": "current",
        "properties": {
            "containers": [
                {"ready": True, "started": True, "containerId": "container", "restartCount": 0}
            ]
        },
    }
    now = time.time()
    packet = {
        "run_id": "d" * 32,
        "packet_sha256": "e" * 64,
        "created": now - 1,
        "expires": now + 1800,
        "subscription": SUB,
        "resource_group": "rg",
        "app": "production",
        "app_id": app_id,
        "instance": {
            "revision": "current",
            "replica": "replica",
            "container": "router",
            "boot_id": BOOT,
            "process_start_ticks": "42",
            "generation": ["replica", "container", 0],
        },
        "table_scan": {
            "endpoint": "https://synthetic.table.core.windows.net/",
            "credit_table": "ScanCredit1",
            "health_table": "ScanHealth1",
            "client_id": CLIENT,
            "uami_resource_id": identity_id,
            "uami_principal_id": PRINCIPAL,
        },
        "immutable": s.f.immutable(app),
        "source_binding": s.f.source_binding(),
        "scan_source_binding": s.scan_source_binding(),
        "models": {f"production-{i}": {} for i in range(14)},
        "model_aliases": {"original": "production-0"},
    }
    requests = []

    def run(arguments):
        requests.append(arguments)
        assert arguments[:3] == ["rest", "--method", "get"]
        assert arguments[-1] == app_id + "?api-version=" + s.f.API_VERSION
        return copy.deepcopy(app)

    azure = SimpleNamespace(
        run=run,
        writers=lambda: [copy.deepcopy(writer)],
        app_state=app,
        writer=writer,
        requests=requests,
    )
    return packet, azure, tmp_path


def records(packet, nonce=NONCE):
    common = {"nonce": nonce, "binding": s.scan_binding(s.scan_argv(packet, nonce))}
    return [
        {
            "kind": "start",
            **common,
            "pid": 101,
            "start": "100",
            "boot": BOOT,
            "app_start": "42",
            "utc": time.time(),
        },
        {
            "kind": "empty",
            **common,
            "table": 0,
            "pages": 2,
            "rows_observed": 0,
            "empty": True,
            "exhausted": True,
        },
        {
            "kind": "empty",
            **common,
            "table": 1,
            "pages": 1,
            "rows_observed": 0,
            "empty": True,
            "exhausted": True,
        },
        {"kind": "done", **common, "ok": True},
    ]


def wire(items, ending=b"\n"):
    return b"".join(s.PREFIX + json.dumps(item).encode() + ending for item in items)


def test_frozen_source_full_roster_and_command_binding(context):
    packet, _, _ = context
    before = copy.deepcopy(packet)
    assert hashlib.sha256(s.SCAN_PROGRAM.encode()).hexdigest() == s.SCAN_PROGRAM_SHA256
    assert (
        s.SCAN_PROGRAM_SHA256 == "aafdd2d5a3ee5ac09f20a57cc1b326f3f73e5a1ff536632fd228b4de0a60df2f"
    )
    assert (
        hashlib.sha256(s.f.REMOTE_PROGRAM.encode()).hexdigest()
        == "56f315c26beed3215d1048175472abc611d6ec4a2f491b27a354034ab5f34d07"
    )
    assert (
        hashlib.sha256(s.f.LOADER_PROGRAM.encode()).hexdigest()
        == "80c420e65efbfe4b1ec363479ea1083cacf8c7e2a3da8add0053186cc52742be"
    )
    argv = s.scan_argv(packet, NONCE)
    assert len(argv) == 10 and argv[-2:] == ["--nonce", NONCE]
    command = s.scan_command(packet, NONCE)
    assert len(command.encode()) < 2048 and len(s.quote(command, safe="").encode()) < 2048
    encoded = command.split("b64decode('")[1].split("')")[0]
    assert s.zlib.decompress(s.base64.b64decode(encoded)) == s.SCAN_PROGRAM.encode()
    args = s.exec_argv(packet, command)
    assert args[-1] == command and args[args.index("--replica") + 1] == "replica"
    assert packet == before and len(packet["models"]) == 14 and packet["model_aliases"]
    assert "scripts/quality/production_table_scan.py" not in s.f.source_binding()
    with pytest.raises(s.h.RefusalError):
        s.exec_argv(packet, command.replace("python -c", "python -O -c"))
    with pytest.raises(s.h.RefusalError):
        s.scan_argv(packet, "x" * 32)


@pytest.mark.parametrize(
    "field,value",
    [
        ("endpoint", "http://synthetic.table.core.windows.net/"),
        ("endpoint", "https://user:secret@synthetic.table.core.windows.net/"),
        ("endpoint", "https://synthetic.table.core.windows.net:443/"),
        ("endpoint", "https://synthetic.table.core.windows.net/other"),
        ("endpoint", "https://synthetic.table.core.windows.net/?token=secret"),
        ("endpoint", "https://synthetic.table.core.windows.net/#fragment"),
        ("endpoint", "https://bad$().example/"),
        ("credit_table", "bad;table"),
        ("health_table", "ScanCredit1"),
        ("credit_table", "ab"),
        ("client_id", "invalid"),
        ("client_id", "z" * 36),
        ("uami_principal_id", "wrong"),
    ],
)
def test_public_argument_validation(context, field, value):
    packet, _, _ = context
    packet["table_scan"][field] = value
    with pytest.raises(s.h.RefusalError):
        s.scan_argv(packet, NONCE)


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", "bad"),
        ("packet_sha256", "bad"),
        ("subscription", "bad"),
        ("app", "production $(touch)"),
        ("resource_group", "rg\ninjected"),
        ("expires", float("nan")),
        ("created", True),
        ("app_id", "/different"),
    ],
)
def test_packet_validation(context, field, value):
    packet, _, _ = context
    packet[field] = value
    with pytest.raises(s.h.RefusalError):
        s.scan_argv(packet, NONCE)


@pytest.mark.parametrize("drift", ["expired", "future", "g1_source", "scan_source", "program"])
def test_sources_and_freshness_refuse(context, monkeypatch, drift):
    packet, _, _ = context
    if drift == "expired":
        packet["created"], packet["expires"] = time.time() - 20, time.time() - 1
    elif drift == "future":
        packet["created"], packet["expires"] = time.time() + 10, time.time() + 20
    elif drift == "g1_source":
        packet["source_binding"] = {}
    elif drift == "scan_source":
        packet["scan_source_binding"] = {}
    else:
        monkeypatch.setattr(s, "SCAN_PROGRAM", s.SCAN_PROGRAM + "\n")
    with pytest.raises(s.h.RefusalError):
        s._current(packet)


def test_encoded_command_and_instance_bounds(context, monkeypatch):
    packet, _, _ = context
    command = s.scan_command(packet, NONCE)
    monkeypatch.setattr(s.f, "MAX_COMMAND_BYTES", len(s.quote(command, safe="").encode()))
    with pytest.raises(s.h.RefusalError, match="bound"):
        s.scan_command(packet, NONCE)
    packet["instance"]["process_start_ticks"] = "42 --nonce injected"
    with pytest.raises(s.h.RefusalError):
        s.scan_argv(packet, NONCE)


@pytest.mark.parametrize(
    "mutation",
    [
        "extra",
        "nonce",
        "binding",
        "bool_table",
        "bool_pages",
        "rows",
        "exhausted",
        "pid",
        "ticks",
        "utc",
        "done",
    ],
)
def test_record_types_and_bindings_refuse(context, mutation):
    packet, _, _ = context
    item = records(packet)[1]
    if mutation == "extra":
        item["PartitionKey"] = "secret-row"
    elif mutation in ("nonce", "binding"):
        item[mutation] = "wrong"
    elif mutation == "bool_table":
        item["table"] = False
    elif mutation == "bool_pages":
        item["pages"] = True
    elif mutation == "rows":
        item["rows_observed"] = 1
    elif mutation == "exhausted":
        item["exhausted"] = False
    elif mutation in ("pid", "ticks", "utc"):
        item = records(packet)[0]
        item[{"ticks": "start"}.get(mutation, mutation)] = {
            "pid": True,
            "ticks": "0",
            "utc": float("inf"),
        }[mutation]
    else:
        item = records(packet)[3]
        item["ok"] = False
    with pytest.raises(s.h.RefusalError):
        s.scan_record(json.dumps(item).encode(), NONCE, s.scan_binding(s.scan_argv(packet, NONCE)))


@pytest.mark.parametrize(
    "raw",
    [b"{}", b"[]", b"{", b"\xff", b'{"kind":"done","kind":"done"}', b'{"value":NaN}', b"x" * 1025],
)
def test_json_duplicates_capacity_and_malformed_refuse(raw):
    with pytest.raises(s.h.RefusalError):
        s.scan_record(raw, NONCE, "c" * 64)


def fake_process(monkeypatch, chunks, mode="ok"):
    cleanup = []

    class Process:
        pid = 1234
        code = None
        killed = False

        def poll(self):
            return self.code

        def wait(self, timeout):
            if timeout > 3 and mode in ("hang", "hang_kill"):
                raise s.subprocess.TimeoutExpired("owned", timeout)
            if timeout == 3 and mode == "hang_kill" and not self.killed:
                raise s.subprocess.TimeoutExpired("owned", timeout)
            self.code = 7 if mode == "nonzero" else 0
            return self.code

    process = Process()

    def read(_fd, _size):
        chunk = chunks.pop(0)
        if isinstance(chunk, BaseException):
            raise chunk
        return chunk

    def killpg(pid, sig):
        assert pid == 1234
        cleanup.append(sig)
        process.killed = sig == signal.SIGKILL

    monkeypatch.setattr(s.subprocess, "Popen", lambda *_args, **_kwargs: process)
    monkeypatch.setattr(s.select, "select", lambda *_args: ([1], [], []))
    monkeypatch.setattr(s.os, "read", read)
    monkeypatch.setattr(s.os, "killpg", killpg)
    return cleanup


@pytest.mark.parametrize("ending", [b"\r", b"\n", b"\r\n", b"\r\r\n"])
def test_collector_framing_and_natural_close(context, monkeypatch, ending):
    packet, _, path = context
    s.h.create(path / "scan-invocation.json", s._binding(packet, NONCE))
    encoded = wire(records(packet), ending)
    chunks = [bytes([byte]) for byte in encoded] + [OSError(errno.EIO, "eof")]
    cleanup = fake_process(monkeypatch, chunks)
    observed = s.collect_scan(
        s.exec_argv(packet, s.scan_command(packet, NONCE)), packet, path, NONCE
    )
    assert [v["kind"] for v in observed] == ["start", "empty", "empty", "done"]
    assert s._read(path / "scan-cli-closed.json")["natural"] is True and not cleanup


@pytest.mark.parametrize(
    "mode",
    [
        "nonzero",
        "hang",
        "hang_kill",
        "missing",
        "fragment",
        "truncated",
        "duplicate",
        "post_done",
        "prefix",
        "overflow",
        "error",
        "nonempty",
        "bad_instance",
        "bad_table",
    ],
)
def test_collector_failure_never_proves_closure(context, monkeypatch, mode):  # noqa: PLR0912
    packet, _, path = context
    s.h.create(path / "scan-invocation.json", s._binding(packet, NONCE))
    items = records(packet)
    data = wire(items)
    if mode == "missing":
        data = b"unstructured secret console\n"
    elif mode == "fragment":
        data = data.rstrip(b"\n")
    elif mode == "truncated":
        data = s.PREFIX + b'{"kind":"start"\r'
    elif mode == "duplicate":
        data = wire([items[0], items[0]])
    elif mode == "post_done":
        data += wire([items[-1]])
    elif mode == "prefix":
        data = s.PREFIX + wire([items[0]])
    elif mode == "overflow":
        data = b"secret" * 12000
    elif mode in ("error", "nonempty"):
        failure = {"kind": mode, "nonce": NONCE, "binding": items[0]["binding"]}
        failure.update(
            {"code": "scan_failed"} if mode == "error" else {"table": 0, "rows_observed": 1}
        )
        data = wire([items[0], failure])
    elif mode == "bad_instance":
        items[0]["boot"] = CLIENT
        data = wire(items)
    elif mode == "bad_table":
        items[1]["table"] = 1
        data = wire(items)
    cleanup = fake_process(monkeypatch, [data, b""], mode)
    with pytest.raises(s.h.RefusalError):
        s.collect_scan(s.exec_argv(packet, s.scan_command(packet, NONCE)), packet, path, NONCE)
    assert not (path / "scan-cli-closed.json").exists()
    if mode == "hang_kill":
        assert cleanup == [signal.SIGTERM, signal.SIGKILL]
    if mode in ("error", "nonempty"):
        assert (path / f"scan-{mode}.json").exists()
    for file in path.iterdir():
        assert "secret" not in file.read_text() and "PartitionKey" not in file.read_text()


def test_launch_failure_closes_descriptors(context, monkeypatch):
    packet, _, path = context
    s.h.create(path / "scan-invocation.json", s._binding(packet, NONCE))
    opened, closed = [], []
    actual_open, actual_close = s.pty.openpty, s.os.close

    def openpty():
        pair = actual_open()
        opened.extend(pair)
        return pair

    def close(fd):
        closed.append(fd)
        actual_close(fd)

    monkeypatch.setattr(s.pty, "openpty", openpty)
    monkeypatch.setattr(s.os, "close", close)
    monkeypatch.setattr(
        s.subprocess, "Popen", lambda *_a, **_k: (_ for _ in ()).throw(OSError("private"))
    )
    with pytest.raises(s.h.RefusalError, match="launch"):
        s.collect_scan(s.exec_argv(packet, s.scan_command(packet, NONCE)), packet, path, NONCE)
    assert sorted(closed) == sorted(opened)


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_native_local_pty_exit(context, monkeypatch, ending):
    packet, _, path = context
    s.h.create(path / "scan-invocation.json", s._binding(packet, NONCE))
    actual_popen = s.subprocess.Popen
    processes = []

    def popen(_args, **kwargs):
        code = (
            "import json,sys\n"
            "for item in json.loads(sys.argv[1]):\n"
            " sys.stdout.write('FR_TABLE_SCAN:'+json.dumps(item)+sys.argv[2])\n"
            " sys.stdout.flush()\n"
        )
        process = actual_popen(
            [sys.executable, "-c", code, json.dumps(records(packet)), ending], **kwargs
        )
        processes.append(process)
        return process

    monkeypatch.setattr(s.subprocess, "Popen", popen)
    result = s.collect_scan(s.exec_argv(packet, s.scan_command(packet, NONCE)), packet, path, NONCE)
    assert processes[0].returncode == 0 and len(result) == 4
    assert s._read(path / "scan-cli-closed.json")["natural"] is True


def write_probe(packet, path, extras):
    options = s.f.remote_options(packet, PROBE_NONCE, "probe", extras)
    values = {
        "loader": {
            "kind": "loader",
            "nonce": PROBE_NONCE,
            "ready": True,
            "source_sha256": hashlib.sha256(s.f.REMOTE_PROGRAM.encode()).hexdigest(),
        },
        "start": {
            "kind": "start",
            "nonce": PROBE_NONCE,
            "pid": 102,
            "start": "101",
            "boot": BOOT,
            "app_start": "42",
            "utc": time.time(),
        },
        "probe": {"kind": "probe", "nonce": PROBE_NONCE, "exited": True, "survivors": []},
        "done": {"kind": "done", "nonce": PROBE_NONCE, "ok": True, "clean_eof": True},
    }
    for kind, item in values.items():
        s.h.create(path / f"scan-exit-{kind}.json", item)
    payload = s.f.remote_payload(options)
    s.h.create(
        path / "scan-exit-transfer.json",
        {
            "nonce": PROBE_NONCE,
            "source_sha256": values["loader"]["source_sha256"],
            "payload_sha256": hashlib.sha256(payload).hexdigest(),
            "bytes_sent": len(payload),
            "ready_sha256": s._hash(path / "scan-exit-loader.json"),
            "started": time.time(),
            "completed": time.time(),
        },
    )
    s.h.create(
        path / "scan-exit-cli-closed.json",
        {
            "nonce": PROBE_NONCE,
            "exit_code": 0,
            "natural": True,
            "done_sha256": s._hash(path / "scan-exit-done.json"),
        },
    )
    return [values[k] for k in ("start", "probe", "done")]


def mock_observation(context, monkeypatch):
    packet, azure, path = context
    calls = []

    def collect(_arguments, pkt, directory, nonce):
        observed = records(pkt, nonce)
        for item in observed:
            s.h.create(directory / (s._name(item) + ".json"), item)
        now = time.time()
        s.h.create(
            directory / "scan-cli-closed.json",
            {
                **s._binding(pkt, nonce),
                "exit_code": 0,
                "natural": True,
                "done_sha256": s._hash(directory / "scan-done.json"),
                "started": now,
                "completed": now,
            },
        )
        return observed

    def paced(function, *args, **kwargs):
        calls.append("paced")
        assert kwargs.pop("packet") is packet
        return function(*args, **kwargs)

    def remote(target, pkt, directory, prefix, mode, **extras):
        assert target is azure and pkt is packet and directory == path
        assert prefix == "scan-exit" and mode == "probe"
        assert extras == s._probe_options(s._read(path / "scan-start.json"))
        calls.append("probe")
        return write_probe(packet, path, extras)

    monkeypatch.setattr(s, "collect_scan", collect)
    monkeypatch.setattr(s.f, "paced_exec", paced)
    monkeypatch.setattr(s.f, "remote", remote)
    return calls


def test_full_receipt_original_probe_and_no_reuse(context, monkeypatch):
    packet, azure, path = context
    calls = mock_observation(context, monkeypatch)
    before = copy.deepcopy(packet)
    result = s.observe_empty_tables(azure, packet, path)
    assert result["empty"] is True and result["rows_observed"] == 0
    assert calls == ["paced", "probe"] and len(azure.requests) == 2
    assert packet == before and s.validate_scan_receipt(packet, path) == result
    with pytest.raises(FileExistsError):
        s.observe_empty_tables(azure, packet, path)
    assert calls == ["paced", "probe"]


@pytest.mark.parametrize(
    "file,field,value",
    [
        ("scan-invocation.json", "command_sha256", "wrong"),
        ("scan-start.json", "boot", CLIENT),
        ("scan-credit-empty.json", "exhausted", False),
        ("scan-cli-closed.json", "natural", False),
        ("scan-cli-closed.json", "exit_code", True),
        ("scan-cli-closed.json", "done_sha256", "wrong"),
        ("scan-exit-start.json", "app_start", "43"),
        ("scan-exit-probe.json", "survivors", [101]),
        ("scan-exit-loader.json", "source_sha256", "wrong"),
        ("scan-exit-transfer.json", "payload_sha256", "wrong"),
        ("scan-exit-cli-closed.json", "natural", False),
        ("scan-exit-verified.json", "child_sha256", "wrong"),
    ],
)
def test_receipt_changes_refuse(context, monkeypatch, file, field, value):
    packet, azure, path = context
    mock_observation(context, monkeypatch)
    s.observe_empty_tables(azure, packet, path)
    target = path / file
    item = s._read(target)
    item[field] = value
    target.write_text(json.dumps(item))
    with pytest.raises(s.h.RefusalError):
        s.validate_scan_receipt(packet, path)


@pytest.mark.parametrize("drift", ["template", "uami", "workers", "generation"])
def test_fresh_arm_or_worker_drift_stops_before_exec(context, monkeypatch, drift):
    packet, azure, path = context
    calls = mock_observation(context, monkeypatch)
    if drift == "template":
        azure.app_state["properties"]["template"]["scale"]["maxReplicas"] = 2
    elif drift == "uami":
        next(iter(azure.app_state["identity"]["userAssignedIdentities"].values()))["clientId"] = (
            BOOT
        )
        packet["immutable"] = s.f.immutable(azure.app_state)
    elif drift == "workers":
        azure.writers = list
    else:
        azure.writer["properties"]["containers"][0]["restartCount"] = 1
    with pytest.raises(s.h.RefusalError):
        s.observe_empty_tables(azure, packet, path)
    assert calls == ["paced"] and not (path / "scan-start.json").exists()
    assert not (path / "scan-exit-verified.json").exists()


def run_fixed_source(context, monkeypatch, capsys, pages, failure=""):
    import builtins

    import azure.data.tables.aio
    import azure.identity.aio

    packet, _, _ = context
    calls, closed = [], []
    names = [packet["table_scan"]["credit_table"], packet["table_scan"]["health_table"]]

    class Credential:
        def __init__(self, **kwargs):
            assert kwargs == {
                "client_id": CLIENT,
                "retry_total": 0,
                "connection_timeout": 5,
                "read_timeout": 10,
                "logging_enable": False,
            }
            calls.append("credential")

        async def __aenter__(self):
            if failure == "auth":
                raise RuntimeError("secret authentication detail")
            return self

        async def __aexit__(self, *_args):
            closed.append("credential")
            if failure == "credential_close":
                raise RuntimeError("secret close detail")

    class Table:
        def __init__(self, endpoint, **kwargs):
            assert endpoint == packet["table_scan"]["endpoint"]
            self.index = names.index(kwargs.pop("table_name"))
            assert kwargs.pop("credential").__class__ is Credential
            assert kwargs == {
                "retry_total": 0,
                "connection_timeout": 5,
                "read_timeout": 10,
                "logging_enable": False,
            }
            calls.append(("table", self.index))

        async def __aenter__(self):
            if failure == "missing":
                raise RuntimeError("secret missing table")
            return self

        async def __aexit__(self, *_args):
            closed.append(self.index)
            if failure == "table_close":
                raise RuntimeError("secret table close")

        def list_entities(self, **kwargs):
            assert kwargs == {"results_per_page": 1, "select": ["PartitionKey", "RowKey"]}
            calls.append(("list", self.index))

            async def rows(items):
                for item in items:
                    yield item

            async def page_iter():
                for items in pages[self.index]:
                    if failure == "sdk":
                        raise RuntimeError("secret SDK detail")
                    if failure == "timeout":
                        await asyncio.sleep(10)
                    yield rows(items)

            return SimpleNamespace(by_page=page_iter)

    actual_open = builtins.open

    def proc_open(path, *args, **kwargs):
        if path == "/proc/sys/kernel/random/boot_id":
            return io.StringIO((CLIENT if failure == "boot" else BOOT) + "\n")
        if str(path).startswith("/proc/") and str(path).endswith("/stat"):
            ticks = "42" if path == "/proc/1/stat" else "100"
            if failure == "pid1" and path == "/proc/1/stat":
                ticks = "43"
            return io.StringIO("1 (python worker) " + " ".join(["S"] + ["0"] * 18 + [ticks]))
        return actual_open(path, *args, **kwargs)

    monkeypatch.setattr(azure.data.tables.aio, "TableClient", Table)
    monkeypatch.setattr(azure.identity.aio, "ManagedIdentityCredential", Credential)
    monkeypatch.setattr(builtins, "open", proc_open)
    monkeypatch.setenv("CONTAINER_APP_NAME", packet["app"])
    monkeypatch.setenv("FOUNDRY_AZURE_CLIENT_ID", CLIENT)
    monkeypatch.setenv("IDENTITY_ENDPOINT", "synthetic-identity-endpoint")
    monkeypatch.setenv("IDENTITY_HEADER", "secret-identity-header")
    if failure == "identity":
        monkeypatch.setenv("FOUNDRY_AZURE_CLIENT_ID", BOOT)
    elif failure == "app":
        monkeypatch.setenv("CONTAINER_APP_NAME", "other")
    elif failure in ("identity_endpoint", "identity_header"):
        monkeypatch.delenv(
            "IDENTITY_ENDPOINT" if failure == "identity_endpoint" else "IDENTITY_HEADER"
        )
    elif failure == "expired":
        packet["created"], packet["expires"] = time.time() - 20, time.time() - 1
    monkeypatch.setattr(signal, "signal", lambda *_args: calls.append("signal"))
    monkeypatch.setattr(signal, "alarm", lambda seconds: calls.append(("alarm", seconds)))
    monkeypatch.setattr(sys, "argv", ["-c", *s.scan_argv(packet, NONCE)])
    if failure == "timeout":
        actual_wait = asyncio.wait_for

        async def short_wait(awaitable, _timeout):
            assert _timeout == 35
            return await actual_wait(awaitable, 0.01)

        monkeypatch.setattr(asyncio, "wait_for", short_wait)
    code = 0
    try:
        exec(compile(s.SCAN_PROGRAM, "<fixed-scan>", "exec"), {})
    except SystemExit as error:
        code = error.code
    output = capsys.readouterr().out
    assert "secret" not in output and "PartitionKey" not in output and "RowKey" not in output
    observed = [
        s.scan_record(line.split(s.PREFIX, 1)[1], NONCE, s.scan_binding(s.scan_argv(packet, NONCE)))
        for line in output.encode().splitlines()
    ]
    return code, observed, calls, closed


@pytest.mark.parametrize("page_count", [1, 3, 64])
def test_fixed_source_exhausts_empty_continuations(context, monkeypatch, capsys, page_count):
    code, observed, calls, closed = run_fixed_source(
        context, monkeypatch, capsys, [[[]] * page_count, [[]]]
    )
    assert code == 0 and [v["kind"] for v in observed] == ["start", "empty", "empty", "done"]
    assert observed[1]["pages"] == page_count
    assert calls[:2] == ["signal", ("alarm", 45)] and calls[-1] == ("alarm", 0)
    assert closed == [0, 1, "credential"]


@pytest.mark.parametrize(
    "scenario",
    [
        "late_row",
        "first_row",
        "second_table",
        "cap",
        "auth",
        "missing",
        "sdk",
        "timeout",
        "table_close",
        "credential_close",
        "identity",
        "app",
        "identity_endpoint",
        "identity_header",
        "boot",
        "pid1",
        "expired",
    ],
)
def test_fixed_source_failures_are_redacted(context, monkeypatch, capsys, scenario):
    pages = [[[]], [[]]]
    row = {"PartitionKey": "secret-key", "RowKey": "secret-row"}
    failure = ""
    if scenario == "late_row":
        pages[0] = [[], [row]]
    elif scenario == "first_row":
        pages[0] = [[row]]
    elif scenario == "second_table":
        pages[1] = [[row]]
    elif scenario == "cap":
        pages[0] = [[]] * 65
    else:
        failure = scenario
    code, observed, calls, _closed = run_fixed_source(context, monkeypatch, capsys, pages, failure)
    assert code in (2, 4) and not any(v["kind"] == "done" for v in observed)
    assert observed[-1]["kind"] in ("error", "nonempty")
    if scenario == "late_row":
        assert not any(v["kind"] == "empty" for v in observed)
    if scenario in (
        "identity",
        "app",
        "identity_endpoint",
        "identity_header",
        "boot",
        "pid1",
        "expired",
    ):
        assert "credential" not in calls


@pytest.mark.parametrize("mode", ["deadline", "blocked_read", "select_wait", "read_error"])
def test_collector_absolute_deadline_and_read_paths(context, monkeypatch, mode):
    packet, _, path = context
    s.h.create(path / "scan-invocation.json", s._binding(packet, NONCE))
    chunks = [wire(records(packet)), b""]
    if mode == "blocked_read":
        chunks.insert(0, BlockingIOError())
    elif mode == "read_error":
        chunks[0] = OSError(errno.EBADF, "private")
    fake_process(monkeypatch, chunks)
    if mode == "select_wait":
        ready = iter([False, True])
        monkeypatch.setattr(
            s.select, "select", lambda *_args: ([1], [], []) if next(ready, True) else ([], [], [])
        )
    if mode == "deadline":
        count = 0

        def clock():
            nonlocal count
            count += 1
            return 0 if count == 1 else 61

        monkeypatch.setattr(s.time, "monotonic", clock)
    if mode in ("blocked_read", "select_wait"):
        assert (
            len(
                s.collect_scan(
                    s.exec_argv(packet, s.scan_command(packet, NONCE)), packet, path, NONCE
                )
            )
            == 4
        )
    else:
        with pytest.raises(s.h.RefusalError):
            s.collect_scan(s.exec_argv(packet, s.scan_command(packet, NONCE)), packet, path, NONCE)
        assert not (path / "scan-cli-closed.json").exists()


@pytest.mark.parametrize(
    "name",
    ["scan-start.json", "scan-cli-closed.json", "scan-exit-done.json", "scan-exit-verified.json"],
)
def test_incomplete_receipt_never_proves_empty(context, monkeypatch, name):
    packet, azure, path = context
    mock_observation(context, monkeypatch)
    s.observe_empty_tables(azure, packet, path)
    (path / name).unlink()
    with pytest.raises((FileNotFoundError, s.h.RefusalError)):
        s.validate_scan_receipt(packet, path)


@pytest.mark.parametrize("name", ["scan-error.json", "scan-nonempty.json"])
def test_negative_evidence_blocks_success_even_with_complete_chain(context, monkeypatch, name):
    packet, azure, path = context
    mock_observation(context, monkeypatch)
    s.observe_empty_tables(azure, packet, path)
    s.h.create(path / name, {"code": "scan_failed"})
    with pytest.raises(s.h.RefusalError, match="Failed scan evidence"):
        s.validate_scan_receipt(packet, path)


@pytest.mark.parametrize(
    "kind,field,value",
    [
        ("probe", "survivors", [101]),
        ("probe", "exited", False),
        ("start", "boot", CLIENT),
        ("start", "app_start", "43"),
        ("start", "utc", 0),
    ],
)
def test_matching_probe_hashes_still_require_exit_and_instance_semantics(
    context, monkeypatch, kind, field, value
):
    packet, azure, path = context
    mock_observation(context, monkeypatch)
    s.observe_empty_tables(azure, packet, path)
    target = path / f"scan-exit-{kind}.json"
    item = s._read(target)
    item[field] = value
    target.write_text(json.dumps(item))
    exited = s._read(path / "scan-exit-verified.json")
    exited.update(s._exit_binding(packet, path, s._read(path / "scan-start.json")))
    (path / "scan-exit-verified.json").write_text(json.dumps(exited))
    with pytest.raises(s.h.RefusalError):
        s.validate_scan_receipt(packet, path)


def test_uncertain_probe_stops_without_exit_receipt_or_replay(context, monkeypatch):
    packet, azure, path = context
    calls = mock_observation(context, monkeypatch)
    monkeypatch.setattr(
        s.f, "remote", lambda *_a, **_k: (_ for _ in ()).throw(s.h.RefusalError("Uncertain probe"))
    )
    with pytest.raises(s.h.RefusalError, match="Uncertain probe"):
        s.observe_empty_tables(azure, packet, path)
    assert not (path / "scan-exit-verified.json").exists()
    with pytest.raises(FileExistsError):
        s.observe_empty_tables(azure, packet, path)
    assert calls == ["paced"]


def test_create_failure_preserves_uncertainty_and_local_cleanup(context, monkeypatch):
    packet, _, path = context
    s.h.create(path / "scan-invocation.json", s._binding(packet, NONCE))
    cleanup = fake_process(monkeypatch, [wire(records(packet)), b""])
    create = s.h.create

    def fail(target, value):
        if target.name == "scan-start.json":
            raise OSError("disk capacity")
        create(target, value)

    monkeypatch.setattr(s.h, "create", fail)
    with pytest.raises(OSError):
        s.collect_scan(s.exec_argv(packet, s.scan_command(packet, NONCE)), packet, path, NONCE)
    assert cleanup == [signal.SIGTERM] and not (path / "scan-cli-closed.json").exists()


def test_runtime_container_identity_is_exact_including_runtime_scheme(context):
    packet, azure, _path = context
    packet["instance"]["generation"][1] = "containerd://opaque-container"
    azure.writer["properties"]["containers"][0]["containerId"] = "containerd://opaque-container"
    s._fresh_target(azure, packet)
    azure.writer["properties"]["containers"][0]["containerId"] = "containerd://different-container"
    with pytest.raises(s.h.RefusalError, match="generation"):
        s._fresh_target(azure, packet)
