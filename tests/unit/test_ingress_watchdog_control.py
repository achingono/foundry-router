"""Control-relay process tests.

Real sockets exercise the mTLS role pins, single-flight relay, event
fan-out, the local-monotonic pulse deadline, and close-after-disconnect
refusals. The proxy side is a completed fake link over the real UDS
socket; no upstream gateway is simulated.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import shutil
import socket
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/quality"))

from ingress_watchdog.config import ControlConfig
from ingress_watchdog.control import (
    ROLE_COMMANDS,
    SENDER_EVENT_QUEUE_MAX,
    ControlProcess,
    _SenderSession,
)
from ingress_watchdog.errors import ClosedError, ProtocolError, WatchdogError
from ingress_watchdog.proxy import _COMMAND_PARAM_KEYS
from ingress_watchdog.relay import (
    EVENT_KIND,
    HELLO_KIND,
    MAX_FRAME_BYTES,
    PULSE_KIND,
    REQUEST_KIND,
    RESULT_KIND,
    RelayClient,
    client_context,
)
from ingress_watchdog.schema import canonical_json

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

ROLES = ("_supervisor", "verifier", "operator", "runner")
_WAIT_SECONDS = 2.0


def _owner_directory(path: Path, name: str = "run") -> Path:
    directory = path / name
    directory.mkdir(mode=0o700)
    directory.chmod(0o700)
    return directory


def _short_workspace() -> Path:
    """A macOS sun_path-safe base directory (Unix socket names cap at ~104)."""
    base = Path("/tmp") / f"wd-ctl-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    base.mkdir(mode=0o755)  # group/other cannot write the run parent either
    base.chmod(0o755)
    return base


def _write_owner_file(path: Path, encoded: bytes) -> Path:
    path.write_bytes(encoded)
    path.chmod(0o600)
    return path


def _pem_private_key(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


class ControlTls:
    """Local mTLS anchors with one pinned client certificate per role."""

    def __init__(self, tmp_path: Path) -> None:
        self.now = datetime.now(UTC)
        self.ca_key = ec.generate_private_key(ec.SECP256R1())
        self.ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "watchdog ca")])
        ca_certificate = (
            self._sign(self.ca_name, self.ca_name, self.ca_key.public_key(), self.ca_key)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .sign(self.ca_key, hashes.SHA256())
        )
        self.ca_file = _write_owner_file(
            tmp_path / "ca.pem",
            ca_certificate.public_bytes(serialization.Encoding.PEM),
        )
        server_key = ec.generate_private_key(ec.SECP256R1())
        server_certificate = (
            self._sign(
                x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]),
                self.ca_name,
                server_key.public_key(),
                self.ca_key,
            )
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .sign(self.ca_key, hashes.SHA256())
        )
        self.server_certificate_file = _write_owner_file(
            tmp_path / "server.pem",
            server_certificate.public_bytes(serialization.Encoding.PEM),
        )
        self.server_key_file = _write_owner_file(
            tmp_path / "server-key.pem",
            _pem_private_key(server_key),
        )
        self.client_certificates: dict[str, Path] = {}
        self.client_keys: dict[str, Path] = {}
        self.pins_sha256: dict[str, str] = {}
        for role in ROLES:
            issuer_certificate = self._client_certificate(role)
            self.client_certificates[role] = issuer_certificate[0]
            self.client_keys[role] = issuer_certificate[1]
            self.pins_sha256[role] = issuer_certificate[2]
        # A real CA-signed client that is deliberately not pinned anywhere.
        stranger_certificate = self._client_certificate("stranger")
        self.stranger_certificate_file = stranger_certificate[0]
        self.stranger_key_file = stranger_certificate[1]

    def _client_certificate(self, subject: str) -> tuple[Path, Path, str]:
        tmp = self.ca_file  # anchoring directory is derived from the CA file
        parent = tmp.parent
        client_key = ec.generate_private_key(ec.SECP256R1())
        client_certificate = self._sign(
            x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)]),
            self.ca_name,
            client_key.public_key(),
            self.ca_key,
        ).sign(self.ca_key, hashes.SHA256())
        certificate_file = _write_owner_file(
            parent / f"{subject}.pem",
            client_certificate.public_bytes(serialization.Encoding.PEM),
        )
        key_file = _write_owner_file(parent / f"{subject}-key.pem", _pem_private_key(client_key))
        fingerprint = hashlib.sha256(
            client_certificate.public_bytes(serialization.Encoding.DER)
        ).hexdigest()
        return certificate_file, key_file, fingerprint

    def _sign(
        self,
        subject: x509.Name,
        issuer: x509.Name,
        public_key: ec.EllipticCurvePublicKey,
        signing_key: ec.EllipticCurvePrivateKey,
    ) -> x509.CertificateBuilder:
        """Base builder with validity and the identifier extensions applied."""
        return (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(self.now - timedelta(minutes=1))
            .not_valid_after(self.now + timedelta(days=1))
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(signing_key.public_key()),
                critical=False,
            )
        )


class FakeProxyLink:
    """Drives the proxy side of the control UDS link over real sockets."""

    def __init__(self, socket_path: str, pid: int) -> None:
        self.pid = pid
        self.received_requests: list[dict[str, object]] = []
        self.received_total = 0
        self.relay: RelayClient | None = None
        self.writer = None
        self._link_closed = False
        self._socket_path = socket_path
        self._requests_task: asyncio.Task[None] | None = None

    async def connect(self, *, hello_pid: int | None = None) -> None:
        reader, writer = await asyncio.open_unix_connection(self._socket_path)
        self.writer = writer
        self.relay = RelayClient(reader, writer, kinds=frozenset({REQUEST_KIND}))
        await self.relay.send(
            kind=HELLO_KIND,
            payload={"pid": hello_pid if hello_pid is not None else self.pid},
        )
        self._requests_task = asyncio.create_task(self._request_loop())
        self.received_requests.clear()

    async def _request_loop(self) -> None:
        relay = self.relay
        if relay is None:
            return
        try:
            while True:
                kind, payload = await relay.recv()
                if kind != REQUEST_KIND:
                    return
                self.received_requests.append(payload)
                self.received_total += 1
        except (ProtocolError, WatchdogError, OSError):
            self._link_closed = True
            return

    async def wait_requests(self, count: int) -> bool:
        """Wait until at least `count` requests have ever arrived (never uncounts)."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _WAIT_SECONDS
        while self.received_total < count:
            if self.relay is None or self.relay.is_closing() or loop.time() > deadline:
                return False
            await asyncio.sleep(0.005)
        return True

    async def answer(self, *, ok: bool = True, value: dict[str, object] | None = None) -> None:
        """Answer the oldest received request with its own echoed request id."""
        relay = self.relay
        if relay is None or not self.received_requests:
            raise ClosedError("no request is pending on the fake proxy link")
        request = self.received_requests.pop(0)
        await relay.send(
            kind=RESULT_KIND,
            payload={
                "request_id": request["request_id"],
                "ok": ok,
                "value": {} if value is None else value,
            },
        )

    async def send_(self, kind: str, payload: dict[str, object]) -> None:
        relay = self.relay
        if relay is None:
            raise ClosedError("fake proxy link is not established")
        await relay.send(kind=kind, payload=payload)

    async def recv_closed(self) -> bool:
        """True when the control side has closed this link.

        Closure is observed without touching the framed stream so the probe
        never shares the reader with the request loop; half-closed asyncio
        transports only surface the peer cut through the reader.
        """
        relay = self.relay
        if relay is None:
            return False
        return await wait_for_true(lambda: self._link_closed or relay.peer_eof())

    async def stop(self) -> None:
        if self._requests_task is not None:
            self._requests_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._requests_task
        if self.relay is not None:
            self.relay.close()


def _touch_owner_file(path: Path) -> Path:
    path.touch()
    path.chmod(0o600)
    return path


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class _Harness:
    """One control process with local TLS anchors; starts on demand."""

    def __init__(self, tmp_path: Path) -> None:
        self.base = _short_workspace()
        self.run_dir = _owner_directory(self.base, "run")
        self.tls = ControlTls(tmp_path)
        self.control: ControlProcess | None = None
        self.sink_path: Path | None = None
        self.port = _free_port()

    def config_path(self, *, with_sink: bool) -> Path:
        payload: dict[str, object] = {
            "control_socket_path": str(self.run_dir / "control.sock"),
            "proxy_uids": [os.getuid()],
            "listen_host": "localhost",
            "listen_port": self.port,
            "ingress_certificate_file": str(self.tls.server_certificate_file),
            "ingress_private_key_file": str(self.tls.server_key_file),
            "client_ca_file": str(self.tls.ca_file),
            "role_fingerprints_sha256": [
                {"role": role, "fingerprint_sha256": self.tls.pins_sha256[role]} for role in ROLES
            ],
            "event_sink_file": None,
        }
        if with_sink:
            self.sink_path = self.run_dir / "events.jsonl"
            self.sink_path.touch()
            self.sink_path.chmod(0o600)
            payload["event_sink_file"] = str(self.sink_path)
        return _write_owner_file(self.run_dir / "control.json", canonical_json(payload))

    async def start(
        self,
        *,
        with_sink: bool = False,
        pulse_deadline_seconds: float = 2.0,
        proxy_pid_terminator: object | None = None,
    ) -> ControlProcess:
        kwargs: dict[str, object] = {"pulse_deadline_seconds": pulse_deadline_seconds}
        if proxy_pid_terminator is not None:
            kwargs["proxy_pid_terminator"] = proxy_pid_terminator
        control = ControlProcess(
            ControlConfig.load(self.config_path(with_sink=with_sink)),
            **kwargs,  # type: ignore[arg-type]
        )
        await control.start()
        self.control = control
        return control

    async def stop(self) -> None:
        if self.control is not None:
            self.control.close()
            await self.control.wait_closed()
            self.control = None
        shutil.rmtree(self.base, ignore_errors=True)


async def connect_sender(harness: _Harness, role: str) -> RelayClient:
    control = harness.control
    if control is None or control._tls_listener is None:
        raise ClosedError("control listener is not listening")
    host, port = control._tls_listener.sockets[0].getsockname()[:2]
    reader, writer = await asyncio.open_connection(
        host,
        port,
        ssl=client_context(
            ca_file=str(harness.tls.ca_file),
            client_certificate_file=str(harness.tls.client_certificates[role]),
            client_private_key_file=str(harness.tls.client_keys[role]),
        ),
        server_hostname="localhost",
    )
    return RelayClient(reader, writer, kinds=frozenset({RESULT_KIND, EVENT_KIND}))


async def connect_stranger(harness: _Harness) -> RelayClient:
    control = harness.control
    if control is None or control._tls_listener is None:
        raise ClosedError("control listener is not listening")
    host, port = control._tls_listener.sockets[0].getsockname()[:2]
    reader, writer = await asyncio.open_connection(
        host,
        port,
        ssl=client_context(
            ca_file=str(harness.tls.ca_file),
            client_certificate_file=str(harness.tls.stranger_certificate_file),
            client_private_key_file=str(harness.tls.stranger_key_file),
        ),
        server_hostname="localhost",
    )
    return RelayClient(reader, writer, kinds=frozenset({RESULT_KIND, EVENT_KIND}))


async def recv_from(client: RelayClient) -> tuple[str, dict[str, object]]:
    return await asyncio.wait_for(client.recv(), _WAIT_SECONDS)


def socket_path_of(harness: _Harness) -> str:
    return str(harness.run_dir / "control.sock")


async def wait_for_true(predicate, *, seconds: float = _WAIT_SECONDS) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    while not predicate():
        if loop.time() > deadline:
            return False
        await asyncio.sleep(0.005)
    return True


@pytest.fixture
async def harness(tmp_path: Path) -> AsyncIterator[_Harness]:
    h = _Harness(tmp_path)
    try:
        yield h
    finally:
        await h.stop()


# -- role pins -------------------------------------------------------------


def test_role_command_allowlist_covers_every_proxy_command() -> None:
    allowed: set[str] = set()
    for commands in ROLE_COMMANDS.values():
        allowed |= set(commands)
    assert allowed == set(_COMMAND_PARAM_KEYS)
    for role, commands in ROLE_COMMANDS.items():
        assert commands, f"role {role} allows no command"
        for command in commands:
            assert command in _COMMAND_PARAM_KEYS


def test_role_pins_match_the_reviewed_routing_table() -> None:
    assert ROLE_COMMANDS["_supervisor"] == frozenset({"challenge", "renew"})
    assert ROLE_COMMANDS["runner"] == frozenset({"close"})
    assert ROLE_COMMANDS["verifier"] == frozenset(
        {"status", "consume-receipt", "settlement", "probe", "probe-proof", "restart-record"}
    )
    assert ROLE_COMMANDS["operator"] == frozenset(
        {"arm", "deny-authorization", "restart-authorization", "restart-gate", "restart-record"}
    )


# -- lifecycle -------------------------------------------------------------


async def test_start_binds_owner_only_socket(harness: _Harness) -> None:
    await harness.start()
    # The control socket file exists and is owner-only; the stat read runs off
    # the event loop so blocking filesystem access never stalls it.
    info = await asyncio.to_thread(os.stat, socket_path_of(harness))
    assert info.st_mode & 0o777 == 0o600


async def test_start_refuses_when_socket_file_already_exists(harness: _Harness) -> None:
    existing = _touch_owner_file(harness.run_dir / "control.sock")
    with pytest.raises(ClosedError, match="already exists"):
        await harness.start()
    assert existing.exists()


async def test_no_proxy_link_commands_are_refused(harness: _Harness) -> None:
    await harness.start()
    operator = await connect_sender(harness, "operator")
    # restart-gate is an operator-allowed command; the missing proxy link alone
    # must refuse it.
    await operator.send(
        kind=REQUEST_KIND,
        payload={"request_id": "op-0", "command": "restart-gate", "params": {}},
    )
    assert await asyncio.wait_for(_expect_closed(operator), _WAIT_SECONDS)


async def _expect_closed(client: RelayClient) -> bool:
    try:
        await client.recv()
    except (ProtocolError, WatchdogError, OSError):
        return True
    return False


async def test_invalid_proxy_hello_closes_the_relay(harness: _Harness) -> None:
    control = await harness.start()
    fake = FakeProxyLink(socket_path_of(harness), 424242)
    try:
        await fake.connect(hello_pid=0)
        assert await fake.recv_closed()
        assert control._closed
    finally:
        await fake.stop()


# -- events ----------------------------------------------------------------


async def test_events_reach_both_senders_and_the_durable_sink(harness: _Harness) -> None:
    await harness.start(with_sink=True)
    verifier = await connect_sender(harness, "verifier")
    operator = await connect_sender(harness, "operator")
    fake = FakeProxyLink(socket_path_of(harness), 4243)
    try:
        await fake.connect()
        signed = "c2Vzc2lvbiBhdHRlc3RhdGlvbiBiaXRzIGF0dGFjaGVk"
        await fake.send_(
            EVENT_KIND,
            {
                "name": "armed",
                "signed_object": signed,
                "fields": {"session_id": "session-1"},
            },
        )
        first = await recv_from(verifier)
        second = await recv_from(operator)
        expected = {
            "name": "armed",
            "signed_object": signed,
            "fields": {"session_id": "session-1"},
        }
        assert first[0] == EVENT_KIND
        assert first[1] == expected
        assert second == first
        sink = harness.sink_path
        assert sink is not None
        lines = (await asyncio.to_thread(sink.read_bytes)).decode("ascii").strip().split("\n")
        assert len(lines) == 1
        assert json.loads(lines[0]) == expected
    finally:
        await fake.stop()


async def test_malformed_event_frame_ends_the_session(harness: _Harness) -> None:
    control = await harness.start(pulse_deadline_seconds=2.0)
    verifier = await connect_sender(harness, "verifier")
    fake = FakeProxyLink(socket_path_of(harness), 57)
    try:
        await fake.connect()
        await fake.send_(
            EVENT_KIND,
            {"name": "armed", "signed_object": None, "fields": {}, "extra": 1},
        )
        assert await wait_for_true(lambda: control._closed)
        assert await asyncio.wait_for(_expect_closed(verifier), _WAIT_SECONDS)
    finally:
        await fake.stop()


# -- single-flight relay ---------------------------------------------------


async def test_single_flight_orders_concurrent_senders(harness: _Harness) -> None:
    control = await harness.start()
    operator = await connect_sender(harness, "operator")
    verifier = await connect_sender(harness, "verifier")
    fake = FakeProxyLink(socket_path_of(harness), 99)
    try:
        await fake.connect()
        # The relay begins only after the proxy hello is admitted; commands
        # submitted against a still-unadmitted proxy are refused by design.
        assert await wait_for_true(lambda: control._proxy_alive)
        await operator.send(
            kind=REQUEST_KIND,
            payload={"request_id": "op-1", "command": "restart-gate", "params": {}},
        )
        await verifier.send(
            kind=REQUEST_KIND,
            payload={"request_id": "ver-1", "command": "status", "params": {}},
        )
        assert await fake.wait_requests(1)
        # Until the first answer reaches its sender, nothing else is relayed.
        await asyncio.sleep(0.05)
        assert fake.received_total == 1
        await fake.answer(value={"n": 1})
        assert await fake.wait_requests(2)
        await fake.answer(value={"n": 2})
        op_result, ver_result = await asyncio.gather(recv_from(operator), recv_from(verifier))
        assert op_result[0] == RESULT_KIND
        assert ver_result[0] == RESULT_KIND
        assert op_result[1]["request_id"] == "op-1"
        assert ver_result[1]["request_id"] == "ver-1"
        assert op_result[1]["value"] in ({"n": 1}, {"n": 2})
        assert ver_result[1]["value"] in ({"n": 1}, {"n": 2})
        assert op_result[1]["value"] != ver_result[1]["value"]
    finally:
        await fake.stop()


async def test_wrong_role_command_refuses_without_proxy_side_effect(
    harness: _Harness,
) -> None:
    control = await harness.start()
    verifier = await connect_sender(harness, "verifier")
    fake = FakeProxyLink(socket_path_of(harness), 42)
    try:
        await fake.connect()
        assert await wait_for_true(lambda: control._proxy_alive)
        await verifier.send(
            kind=REQUEST_KIND,
            payload={
                "request_id": "ver-2",
                "command": "arm",
                "params": {"signed_packet": "x", "signed_allocation": "x"},
            },
        )
        # The offending sender link is cut; the proxy session stays untouched.
        assert await asyncio.wait_for(_expect_closed(verifier), _WAIT_SECONDS)
        assert fake.received_total == 0
        # The relay still serves approved roles after the refusal.
        rebound = await connect_sender(harness, "verifier")
        try:
            await rebound.send(
                kind=REQUEST_KIND,
                payload={"request_id": "ver-3", "command": "status", "params": {}},
            )
            assert await fake.wait_requests(1)
            await fake.answer(value={"phase": "active"})
            kind, payload = await recv_from(rebound)
        finally:
            rebound.close()
        assert kind == RESULT_KIND
        assert payload == {"request_id": "ver-3", "ok": True, "value": {"phase": "active"}}
    finally:
        await fake.stop()


async def test_close_command_carries_relay_observed_fingerprint(
    harness: _Harness,
) -> None:
    control = await harness.start()
    runner = await connect_sender(harness, "runner")
    fake = FakeProxyLink(socket_path_of(harness), 43)
    try:
        await fake.connect()
        assert await wait_for_true(lambda: control._proxy_alive)
        await runner.send(
            kind=REQUEST_KIND,
            payload={
                "request_id": "run-1",
                "command": "close",
                "params": {"client_fingerprint_sha256": "0" * 64},
            },
        )
        assert await fake.wait_requests(1)
        assert fake.received_requests[0]["command"] == "close"
        assert fake.received_requests[0]["params"] == {
            "client_fingerprint_sha256": harness.tls.pins_sha256["runner"]
        }
        await fake.answer(value={})
        result = await recv_from(runner)
        assert result[1]["request_id"] == "run-1"
        assert result[1]["ok"] is True
    finally:
        await fake.stop()


async def test_unpinned_sender_certificate_is_cut(harness: _Harness) -> None:
    await harness.start()
    stranger = await connect_stranger(harness)
    await stranger.send(
        kind=REQUEST_KIND,
        payload={"request_id": "stranger", "command": "status", "params": {}},
    )
    assert await asyncio.wait_for(_expect_closed(stranger), _WAIT_SECONDS)


# -- disconnect and pulse --------------------------------------------------


async def test_commands_refused_after_proxy_disconnect(harness: _Harness) -> None:
    control = await harness.start()
    operator = await connect_sender(harness, "operator")
    fake = FakeProxyLink(socket_path_of(harness), 46)
    try:
        await fake.connect()
        await fake.stop()  # EOF: the link is gone
        assert await wait_for_true(lambda: control._closed)
        # New senders are refused: the listener is gone.
        with pytest.raises((OSError, ClosedError)):
            await connect_sender(harness, "operator")
        # The retained sender link was cut by the control relay.
        assert await wait_for_true(operator.peer_eof)
    finally:
        await fake.stop()


@pytest.mark.parametrize("deadline", [0.2])
async def test_pulse_miss_terminates_the_stalled_proxy(harness: _Harness, deadline: float) -> None:
    killed: list[int] = []
    control = await harness.start(
        pulse_deadline_seconds=deadline, proxy_pid_terminator=killed.append
    )
    fake = FakeProxyLink(socket_path_of(harness), 424242)
    try:
        await fake.connect()  # hello only; pulses never start
        assert await wait_for_true(lambda: killed == [424242])
        assert control._closed
        assert await fake.recv_closed()
    finally:
        await fake.stop()


async def test_pulsing_keeps_the_session_alive_and_commands_flow(
    harness: _Harness,
) -> None:
    control = await harness.start(pulse_deadline_seconds=0.3)
    operator = await connect_sender(harness, "operator")
    fake = FakeProxyLink(socket_path_of(harness), 47)
    try:
        await fake.connect()
        # Pulses count only after the hello is admitted; beat the deadline.
        assert await wait_for_true(lambda: control._proxy_alive)
        for _ in range(8):
            await fake.send_(PULSE_KIND, {"pid": 47})
            await asyncio.sleep(0.05)
        assert not control._closed
        await operator.send(
            kind=REQUEST_KIND,
            payload={"request_id": "op-5", "command": "restart-gate", "params": {}},
        )
        assert await fake.wait_requests(1)
        await fake.answer(value={"phase": "active"})
        result = await recv_from(operator)
        assert result == (
            RESULT_KIND,
            {"request_id": "op-5", "ok": True, "value": {"phase": "active"}},
        )
    finally:
        await fake.stop()


async def test_pulsed_identity_mismatch_ends_the_session(harness: _Harness) -> None:
    control = await harness.start(pulse_deadline_seconds=2.0)
    fake = FakeProxyLink(socket_path_of(harness), 55)
    try:
        await fake.connect()
        await fake.send_(PULSE_KIND, {"pid": 56})
        assert await wait_for_true(lambda: control._closed)
        assert await fake.recv_closed()
    finally:
        await fake.stop()


async def test_oversized_proxy_frame_ends_the_session(harness: _Harness) -> None:
    control = await harness.start(pulse_deadline_seconds=2.0)
    fake = FakeProxyLink(socket_path_of(harness), 58)
    try:
        await fake.connect()
        writer = fake.writer
        assert writer is not None
        oversized = MAX_FRAME_BYTES + 1
        writer.write(oversized.to_bytes(4, "big") + b"[" * 64)
        await writer.drain()
        assert await wait_for_true(lambda: control._closed)
    finally:
        await fake.stop()


# -- sender event queue bounds --------------------------------------------


class _StubWriter:
    """Minimal writer stand-in for a stalled sender session."""

    def __init__(self) -> None:
        self.closed = False

    def is_closing(self) -> bool:
        return self.closed

    def close(self) -> None:
        self.closed = True


async def test_stalled_sender_queue_is_cut_not_buffered(harness: _Harness) -> None:
    control = await harness.start(pulse_deadline_seconds=2.0)
    assert control is not None
    stalled = _SenderSession("verifier", _StubWriter())
    for _index in range(SENDER_EVENT_QUEUE_MAX):
        stalled.queue.put_nowait({"name": "armed", "signed_object": None, "fields": {}})
    control._senders.append(stalled)  # type: ignore[arg-type]
    await control._fan_out_event("armed", None, {"session_id": "next"})
    assert stalled.writer.is_closing()
    assert control._senders == []
