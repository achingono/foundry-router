"""The control relay process.

One process per session on the runner host. It owns no upstream-request code
path: it authenticates external senders over mTLS by pinned certificate
fingerprint, verifies the proxy over a Unix-domain socket peer credential
allowlist, relays exactly one proxy command in flight, forwards bounded proxy
events verbatim, enforces the local-monotonic pulse deadline, and refuses
everything after the proxy disconnects. It starts closed and never
substitutes its own answers.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import os
import signal
import time
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO

from .config import ControlConfig, require_owner_only
from .errors import AuthorizationError, ClosedError, ProtocolError, WatchdogError
from .proxy import _COMMAND_PARAM_KEYS, require_command_request
from .relay import (
    EVENT_KIND,
    HELLO_KIND,
    MAX_KIND_LENGTH,
    PULSE_KIND,
    REQUEST_KIND,
    RESULT_KIND,
    RelayServer,
    peer_credentials,
    peer_fingerprint,
    send_frame,
    server_context,
)
from .schema import canonical_json, require_exact_keys

if TYPE_CHECKING:
    from asyncio import StreamReader, StreamWriter
    from collections.abc import Callable, Mapping

PULSE_MISS_DEADLINE_SECONDS = 3.0
PULSE_MONITOR_SWEEP_SECONDS = 0.25
PULSE_DEADLINE_MAX_SECONDS = 60.0
SENDER_EVENT_QUEUE_MAX = 64
PROXY_PID_BOUND = 2**21

# Every command is accepted only from its pinned role; restart-record is
# available to both witnesses because the restart record needs two
# independent attestation objects.
ROLE_COMMANDS: Mapping[str, frozenset[str]] = {
    "_supervisor": frozenset({"challenge", "renew"}),
    "runner": frozenset({"close"}),
    "verifier": frozenset(
        {"status", "consume-receipt", "settlement", "probe", "probe-proof", "restart-record"}
    ),
    "operator": frozenset(
        {"arm", "deny-authorization", "restart-authorization", "restart-gate", "restart-record"}
    ),
}

type ProxyPidTerminator = Callable[[int], None]


def require_control_command(payload: dict[str, object]) -> tuple[str, str, dict[str, object]]:
    """Validate one external sender command frame; parameters stay opaque."""
    request_id, command, params = require_command_request(payload)
    if not isinstance(params, dict):
        raise ProtocolError("control command parameters must be an object")
    return request_id, command, params


class _SenderSession:
    """One authenticated external sender with a bounded event queue."""

    def __init__(self, role: str, writer: StreamWriter) -> None:
        self.role = role
        self.writer = writer
        self.queue: asyncio.Queue[dict[str, object]] = asyncio.Queue(maxsize=SENDER_EVENT_QUEUE_MAX)
        self.worker: asyncio.Task[None] | None = None

    def close(self) -> None:
        if not self.writer.is_closing():
            self.writer.close()


async def _sender_worker(session: _SenderSession) -> None:
    """Drain one sender's bounded event queue; a dead link ends the session."""
    try:
        while True:
            payload = await session.queue.get()
            await send_frame(session.writer, kind=EVENT_KIND, payload=payload)
    except (WatchdogError, OSError):
        return


def _terminate_proxy_pid(pid: int) -> None:
    """Local-monotonic deadline enforcement: the stalled proxy dies here."""
    os.kill(pid, signal.SIGKILL)


class ControlProcess:
    """Relay without interpretation: pins roles, muxes one command in flight."""

    def __init__(
        self,
        config: ControlConfig,
        *,
        pulse_deadline_seconds: float = PULSE_MISS_DEADLINE_SECONDS,
        proxy_pid_terminator: ProxyPidTerminator | None = None,
    ) -> None:
        if not 0 < pulse_deadline_seconds <= PULSE_DEADLINE_MAX_SECONDS:
            raise ClosedError("control pulse deadline is outside the bounded window")
        self._config = config
        self._pins = dict(config.role_fingerprints_sha256)
        self._pulse_deadline = pulse_deadline_seconds
        self._proxy_pid_terminator: ProxyPidTerminator = (
            proxy_pid_terminator or _terminate_proxy_pid
        )
        self._proxy_relay: RelayServer | None = None
        self._proxy_writer: StreamWriter | None = None
        self._proxy_pid: int | None = None
        self._proxy_alive = False
        self._closed = False
        self._pending_result: asyncio.Future[dict[str, object]] | None = None
        self._dispatch_lock = asyncio.Lock()
        self._pulse_deadline_monotonic = 0.0
        self._pulse_monitor_task: asyncio.Task[None] | None = None
        self._senders: list[_SenderSession] = []
        self._sink_stream: BinaryIO | None = None
        self._uds_listener: asyncio.Server | None = None
        self._tls_listener: asyncio.Server | None = None

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        """Bind the proxy UDS socket and the external mTLS listener.

        Nothing is accepted until a single allowlisted proxy presents its
        hello; external senders can connect, and every command they submit
        while no proxy link exists is refused.
        """
        if self._uds_listener is not None or self._tls_listener is not None:
            raise ClosedError("control relay already started")
        socket_path = Path(self._config.control_socket_path)
        require_owner_only(socket_path.parent, label="control socket directory")
        # Binding the socket fails closed on any existing path; there is no
        # speculative unlink.
        if await asyncio.to_thread(socket_path.exists):
            raise ClosedError("control socket path already exists")
        try:
            self._uds_listener = await asyncio.start_unix_server(self._track_proxy, socket_path)
            await asyncio.to_thread(socket_path.chmod, 0o600)
            context = server_context(
                certificate_file=str(self._config.tls.certificate_file),
                private_key_file=str(self._config.tls.private_key_file),
                client_ca_file=str(self._config.tls.client_ca_file),
            )
            self._tls_listener = await asyncio.start_server(
                self._track_external,
                self._config.listen_host,
                self._config.listen_port,
                ssl=context,
            )
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """An operator-triggered complete shutdown; irreversible here."""
        self._proxy_gone()
        with contextlib.suppress(OSError, ValueError):
            if self._sink_stream is not None:
                self._sink_stream.close()
        self._sink_stream = None
        if self._uds_listener is not None:
            self._uds_listener.close()
            self._uds_listener = None
            with contextlib.suppress(OSError):
                Path(self._config.control_socket_path).unlink()
        if self._tls_listener is not None:
            self._tls_listener.close()
            self._tls_listener = None

    async def wait_closed(self) -> None:
        with contextlib.suppress(OSError, WatchdogError):
            if self._uds_listener is not None:
                await self._uds_listener.wait_closed()
            if self._tls_listener is not None:
                await self._tls_listener.wait_closed()

    # -- proxy side --------------------------------------------------------

    async def _track_proxy(self, reader: StreamReader, writer: StreamWriter) -> None:
        """Exactly one proxy link is admitted; hello validates its identity."""
        if self._proxy_writer is not None or self._closed:
            with contextlib.suppress(OSError):
                writer.close()
            return
        try:
            sock = writer.get_extra_info("socket")
            if sock is None:
                raise AuthorizationError("proxy link is not a Unix-domain stream")
            peer_credentials(sock, allowed_uids=frozenset(self._config.proxy_uids))
            kind, payload = await RelayServer(reader, writer, kinds=frozenset({HELLO_KIND})).recv()
            pid = self._validated_hello(kind, payload)
            if pid is None:
                raise ProtocolError("proxy hello is not a bounded process identity")
        except (WatchdogError, OSError):
            # A refused admission never leaves its link dangling: the peer is
            # cut first, then the whole relay goes fail-closed and irreversible.
            with contextlib.suppress(OSError):
                writer.close()
            self.close()
            return
        relay = RelayServer(reader, writer, kinds=frozenset({RESULT_KIND, EVENT_KIND, PULSE_KIND}))
        self._proxy_relay = relay
        self._proxy_writer = writer
        self._proxy_pid = pid
        self._proxy_alive = True
        await self._run_proxy_session(relay)

    def _validated_hello(self, kind: str, payload: dict[str, object]) -> int | None:
        require_exact_keys(payload, {"pid"}, label="proxy hello")
        if kind != HELLO_KIND:
            return None
        pid: object = payload["pid"]
        if not isinstance(pid, int) or isinstance(pid, bool) or not 0 < pid <= PROXY_PID_BOUND:
            return None
        return pid

    async def _run_proxy_session(self, relay: RelayServer) -> None:
        self._pulse_deadline_monotonic = time.monotonic() + self._pulse_deadline
        self._pulse_monitor_task = asyncio.create_task(
            self._pulse_monitor(), name="watchdog-pulse-monitor"
        )
        self._open_sink()
        try:
            while True:
                kind, payload = await relay.recv()
                if kind == PULSE_KIND:
                    self._consume_pulse(payload)
                elif kind == EVENT_KIND:
                    await self._fan_out_event(*self._validated_event(payload))
                elif kind == RESULT_KIND:
                    self._consume_result(payload)
                else:
                    raise ProtocolError("proxy frame kind is not a session kind")
        except (WatchdogError, OSError):
            self._proxy_gone()

    def _consume_pulse(self, payload: dict[str, object]) -> None:
        require_exact_keys(payload, {"pid"}, label="proxy pulse")
        if payload["pid"] != self._proxy_pid:
            raise ProtocolError("proxy pulse identity mismatched")
        self._pulse_deadline_monotonic = time.monotonic() + self._pulse_deadline

    def _validated_event(
        self, payload: dict[str, object]
    ) -> tuple[str, str | None, dict[str, object]]:
        """Validate the exact event frame keys; the content is relayed verbatim."""
        event = require_exact_keys(
            payload, {"name", "signed_object", "fields"}, label="proxy event"
        )
        name = event["name"]
        if (
            not isinstance(name, str)
            or not name.isascii()
            or not name
            or len(name) > MAX_KIND_LENGTH
        ):
            raise ProtocolError("proxy event name is not a bounded identifier")
        signed_object = event["signed_object"]
        if signed_object is not None and not isinstance(signed_object, str):
            raise ProtocolError("proxy event signed object must be text or null")
        if not isinstance(event["fields"], dict):
            raise ProtocolError("proxy event fields must be an object")
        fields = event["fields"]
        return name, signed_object, fields

    def _consume_result(self, payload: dict[str, object]) -> None:
        require_exact_keys(payload, {"request_id", "ok", "value"}, label="proxy result")
        future = self._pending_result
        if future is None or future.done():
            raise ProtocolError("proxy answered an unrequested command")
        self._pending_result = None
        ok = payload["ok"]
        request_id = payload["request_id"]
        value = payload["value"]
        if (
            not isinstance(ok, bool)
            or not isinstance(request_id, str)
            or not request_id.isascii()
            or not isinstance(value, dict)
        ):
            raise ProtocolError("proxy result is not a bounded answer triple")
        # The exact proxy answer is relayed unchanged; nothing here is
        # fabricated, cached, or substituted.
        future.set_result(payload)

    def _proxy_gone(self) -> None:
        """One-way session end: refuse everything, never answer for the proxy."""
        self._closed = True
        self._proxy_alive = False
        self._release_pending_result()
        if self._pulse_monitor_task is not None:
            self._pulse_monitor_task.cancel()
            self._pulse_monitor_task = None
        with contextlib.suppress(OSError):
            if self._proxy_writer is not None:
                self._proxy_writer.close()
        for sender in list(self._senders):
            sender.close()
        self._senders.clear()
        if self._uds_listener is not None:
            self._uds_listener.close()
            self._uds_listener = None
        if self._tls_listener is not None:
            self._tls_listener.close()
            self._tls_listener = None

    def _release_pending_result(self) -> None:
        """Wake a command awaiting the proxy without inventing an answer."""
        future = self._pending_result
        self._pending_result = None
        if future is not None and not future.done():
            future.set_exception(ClosedError("control relay is not answering"))

    # -- event sink --------------------------------------------------------

    def _open_sink(self) -> None:
        path = self._config.event_sink_file
        if path is None or self._sink_stream is not None:
            return
        try:
            require_owner_only(path, label="event sink file")
            # Long-lived append handle opened once; the durable sink is kept
            # mode-strict and every line is flushed as it is recorded.
            self._sink_stream = path.open("ab")
        except OSError as exc:
            raise ClosedError("event sink is not an appendable owner-only file") from exc

    async def _fan_out_event(
        self, name: str, signed_object: str | None, fields: dict[str, object]
    ) -> None:
        """Relay one bounded event verbatim to the sink and each sender."""
        payload: dict[str, object] = {
            "name": name,
            "signed_object": signed_object,
            "fields": fields,
        }
        if self._closed:
            return
        sink = self._sink_stream
        if sink is not None:
            try:
                sink.write(canonical_json(payload) + b"\n")
                sink.flush()
            except (OSError, ValueError):
                self.close()
                return
        for sender in list(self._senders):
            try:
                sender.queue.put_nowait(payload)
            except asyncio.QueueFull:
                # A sender whose event queue cannot absorb the next event
                # has stalled; it is cut rather than buffered indefinitely.
                sender.close()
                self._senders.remove(sender)

    # -- pulse monitor -----------------------------------------------------

    async def _pulse_monitor(self) -> None:
        """Terminate the proxy process when its pulse misses the deadline.

        The miss deadline is local monotonic scope only; trusted-time
        decisions stay in the proxy and in the state machine. A terminated
        proxy never gets a second link: the session is one-shot.
        """
        while True:
            await asyncio.sleep(min(self._pulse_deadline / 2, PULSE_MONITOR_SWEEP_SECONDS))
            if not self._proxy_alive or self._closed:
                return
            if time.monotonic() >= self._pulse_deadline_monotonic:
                pid = self._proxy_pid
                if pid is not None:
                    # A proxy that already died is already gone.
                    with contextlib.suppress(OSError):
                        self._proxy_pid_terminator(pid)
                self._proxy_gone()
                return

    # -- external senders --------------------------------------------------

    def _role_for(self, fingerprint: str) -> str:
        for role, pinned in self._pins.items():
            if hmac.compare_digest(pinned, fingerprint):
                return role
        raise AuthorizationError("control peer identity is not an approved role")

    async def _track_external(self, reader: StreamReader, writer: StreamWriter) -> None:
        try:
            fingerprint = peer_fingerprint(writer)
            role = self._role_for(fingerprint)
            if self._closed:
                raise ClosedError("control relay refuses after the proxy disconnect")
            session = _SenderSession(role, writer)
            session.worker = asyncio.create_task(_sender_worker(session))
            self._senders.append(session)
            requests = RelayServer(reader, writer, kinds=frozenset({REQUEST_KIND}))
            while True:
                _kind, payload = await requests.recv()
                request_id, command, params = require_control_command(payload)
                if command not in ROLE_COMMANDS.get(role, frozenset()):
                    raise AuthorizationError("control command is not allowed from this role")
                forwarded = self._steward_command_params(command, params, fingerprint)
                result = await self._relay_to_proxy(command, request_id, forwarded)
                await send_frame(writer, kind=RESULT_KIND, payload=result)
        except (WatchdogError, OSError):
            pass  # the sender link is gone, refused, or abandoned
        finally:
            # Every refused, abandoned, or ended sender link is cut; a live
            # session's worker is drained first so buffered events are out.
            if session is not None:
                with contextlib.suppress(ValueError):
                    self._senders.remove(session)
                if session.worker is not None and not session.worker.done():
                    session.worker.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await session.worker
                session.close()
            with contextlib.suppress(OSError):
                writer.close()

    def _steward_command_params(
        self, command: str, params: dict[str, object], fingerprint: str
    ) -> dict[str, object]:
        """Keep the exact parameter keys; close identity is relay-observed."""
        require_exact_keys(
            params, set(_COMMAND_PARAM_KEYS[command]), label="sender command parameters"
        )
        if command == "close":
            # A client-declared fingerprint is never trusted: the certificate
            # fingerprint pinned into the packet is injected here instead.
            return {"client_fingerprint_sha256": fingerprint}
        return params

    async def _relay_to_proxy(
        self, command: str, request_id: str, params: dict[str, object]
    ) -> dict[str, object]:
        """One command in flight; the proxy's answer travels unchanged."""
        relay = self._proxy_relay
        if relay is None or not self._proxy_alive or self._closed:
            raise ClosedError("control relay has no proxy link")
        async with self._dispatch_lock:
            relay = self._proxy_relay
            if relay is None or not self._proxy_alive or self._closed:
                raise ClosedError("control relay has no proxy link")
            future: asyncio.Future[dict[str, object]] = asyncio.get_running_loop().create_future()
            self._pending_result = future
            try:
                await relay.send(
                    kind=REQUEST_KIND,
                    payload={"request_id": request_id, "command": command, "params": params},
                )
            except WatchdogError as exc:
                self._proxy_gone()
                raise ClosedError("control relay could not reach the proxy") from exc
            try:
                return await future
            finally:
                if self._pending_result is future and not future.done():
                    self._pending_result = None
                    future.cancel()
