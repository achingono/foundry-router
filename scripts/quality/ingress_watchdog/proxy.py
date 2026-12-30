"""Default-deny TLS ingress proxy process for the isolated acceptance gateway.

Fit for the gateway host: sole owner of upstream sockets, active lease and
phase state, one-close-per-process lifetime. Every accepted connection is
revalidated against the live state machine before any request bytes are
interpreted; expiry, control loss, clock anomaly, or any state failure closes
all streams without fabricating responses or retrying.

Dispatch ordering (never retried, per the ratified protocol):

1. authenticate the pinned TLS peer and its exact route/body shape,
2. establish the fixed-origin TLS connection first (no dispatch state and no
   financial snapshot before the handshake succeeds),
3. ``prepare_dispatch`` consumes the allocation slot and dispatch record,
4. the signed preparation notice is emitted over the control relay and a
   signed one-use pre-dispatch receipt is awaited from the verifier,
5. ``authorize_and_initiate`` performs the first bounded nonblocking write
   with no intervening await between receipt verification and the write,
6. response bytes stream through ``ResponseInspector`` passthrough; the
   signed witness is emitted at clean EOF, and ``advance`` consumes the
   verifier settlement exactly once.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import os
import secrets
import ssl as ssl_module
from typing import TYPE_CHECKING, Literal

import h11

from .clock import MAX_CLOCK_UNCERTAINTY_NS
from .errors import (
    AuthorizationError,
    ClockError,
    ClosedError,
    LedgerError,
    ProtocolError,
    WatchdogError,
)
from .relay import (
    EVENT_KIND,
    HELLO_KIND,
    PULSE_KIND,
    REQUEST_KIND,
    RESULT_KIND,
    RelayClient,
    b64_decode_object,
    b64_object,
    peer_fingerprint,
)
from .responses import (
    HTTP_OK,
    ResponseEvidence,
    ResponseInspector,
    ResponseLimits,
)
from .schema import parse_canonical_json, require_exact_keys
from .signing import KeyRole, sign_object
from .state import HTTP_DENIED, DispatchPermit, Packet, Phase
from .transport import (
    ADMIN_ROUTE,
    HEALTH_ROUTE,
    READ_CHUNK_BYTES,
    RESPONSES_ROUTE,
    create_ingress_server_context,
    create_origin_client_context,
    open_fixed_origin,
    read_ingress_request,
)

if TYPE_CHECKING:
    from asyncio import StreamReader, StreamWriter
    from collections.abc import Awaitable, Callable, Iterable, Mapping

    from .clock import Clock, ClockSample
    from .config import ProxyConfig
    from .signing import VerificationKey
    from .state import CaseSpec, GatewayState

PULSE_INTERVAL_SECONDS = 0.5
RECEIPT_WAIT_SECONDS = 5.0
ORIGIN_CONNECT_TIMEOUT_SECONDS = 5.0
ORIGIN_READ_TIMEOUT_SECONDS = 10.0
RUNNER_FLUSH_TIMEOUT_SECONDS = 5.0
MAX_ATTESTATION_MARGIN_NS = 1_000_000_000
ATTESTATION_MARGIN_PAD_SECONDS = 0.05
RUNNER_FLUSH_THRESHOLD_BYTES = 524_288
MAX_FORWARD_RESPONSE_BYTES = 65_536
CASE_BODY_CHUNK_BYTES = 4096
REQUEST_ID_MAX_BYTES = 96
SHA256_HEX_LENGTH = 64
_RUNNER_ROLE = "runner"
_VERIFIER_ROLE = "verifier"
HEALTH_TARGET = HEALTH_ROUTE[1]
RESPONSES_TARGET = RESPONSES_ROUTE[1]
ADMIN_TARGET = ADMIN_ROUTE[1]
_COMMAND_PARAM_KEYS: dict[str, frozenset[str]] = {
    "arm": frozenset({"signed_packet", "signed_allocation"}),
    "challenge": frozenset(),
    "renew": frozenset({"signed_heartbeat"}),
    "status": frozenset(),
    "consume-receipt": frozenset({"signed_receipt"}),
    "settlement": frozenset({"signed_settlement"}),
    "close": frozenset({"client_fingerprint_sha256"}),
    "deny-authorization": frozenset({"signed_authorization"}),
    "probe": frozenset({"phase", "signed_authorization"}),
    "probe-proof": frozenset({"phase", "signed_proof"}),
    "restart-authorization": frozenset({"signed_authorization"}),
    "restart-gate": frozenset(),
    "restart-record": frozenset({"signed_attestation", "signed_start_proof"}),
}
# Header pairs accepted from the pinned origin; bytes from h11, str from parse fallback.
type _OriginHeaderPair = tuple[bytes, bytes] | tuple[str, str]

# Uniform handler signature: every command accepts (self, params).
type ProxyCommandMethod = Callable[[ProxyProcess, dict[str, object]], Awaitable[dict[str, object]]]


class ProxyProcess:
    """One-shot gateway process; starts closed, closes irreversibly."""

    def __init__(  # noqa: PLR0913 -- every identity/seam is independently configured
        self,
        *,
        config: ProxyConfig,
        state: GatewayState,
        clock: Clock,
        keyring: dict[str, VerificationKey],
        gateway_private_key: object,
        origin_connector: Callable[
            [str],
            Awaitable[tuple[StreamReader, StreamWriter]],
        ]
        | None = None,
        restart_mutation_initiator: Callable[[str], bool] | None = None,
    ) -> None:
        key = keyring.get(config.gateway_key_id)
        if key is None or key.role is not KeyRole.GATEWAY:
            raise AuthorizationError("configured gateway key is unknown to the trusted keyring")
        self._config = config
        self._state = state
        self._clock = clock
        self._gateway_key_id = config.gateway_key_id
        self._gateway_private_key = gateway_private_key
        self._origin_connector: Callable[[str], Awaitable[tuple[StreamReader, StreamWriter]]] = (
            origin_connector or self._default_origin_connector
        )
        # Local default: the proxy owns no restart mutation; an injected
        # initiator is required to move the one-shot gate (refused locally
        # otherwise, which fails closed the whole session).
        self._restart_mutation_initiator = restart_mutation_initiator
        self._send_lock = asyncio.Lock()
        self._case_lock = asyncio.Lock()
        self._connection_tasks: set[asyncio.Task[None]] = set()
        self._receipt_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1)
        self._receipt_pending = False
        self._session_witness: bytes | None = None
        self._probe_attestations: dict[str, bytes] = {}
        self._restart_marker: str | None = None
        self._packet: Packet | None = None
        self._relay: RelayClient | None = None
        self._listener: asyncio.Server | None = None
        self._ingress_context: ssl_module.SSLContext | None = None
        self._origin_context: ssl_module.SSLContext | None = None
        self._roles: dict[str, str] = {_VERIFIER_ROLE: config.verifier_fingerprint_sha256}
        self._closing = False
        self._started = False
        self._finalize_task: asyncio.Task[None] | None = None

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        """Validate state and clock, connect control, and only then accept.

        The startup/resume gate samples the state machine before any control
        or client traffic: a refused sample (including detected host
        suspension) raises and the process never binds its listener.
        """
        await self._state.describe()
        self._validate_startup_sample()
        self._ingress_context = create_ingress_server_context(
            certificate_file=str(self._config.tls.certificate_file),
            private_key_file=str(self._config.tls.private_key_file),
            client_ca_file=str(self._config.tls.client_ca_file),
        )
        self._origin_context = create_origin_client_context(
            origin_ca_file=str(self._config.origin_ca_file),
            client_certificate_file=str(self._config.tls.certificate_file),
            client_private_key_file=str(self._config.tls.private_key_file),
        )
        try:
            reader, writer = await asyncio.open_unix_connection(self._config.control_socket_path)
        except OSError as exc:
            raise ClosedError("control relay connection failed") from exc
        # The proxy only ever receives control requests; every emission is a
        # send of pulse/event/result frames on the same single-flight link.
        self._relay = RelayClient(reader, writer, kinds=frozenset({REQUEST_KIND}))
        try:
            await self._relay_send(kind=HELLO_KIND, payload={"pid": os.getpid()})
            self._listener = await asyncio.start_server(
                self._track_connection,
                self._config.ingress_host,
                self._config.ingress_port,
                ssl=self._ingress_context,
            )
        except BaseException:
            self._relay.close()
            self._relay = None
            raise
        self._started = True

    async def run_forever(self) -> None:
        """Drive control relay, pulse, and expiry monitoring until closed."""
        if not self._started or self._relay is None:
            raise ClosedError("the gateway has not started safely")
        tasks = {
            asyncio.create_task(self._relay_loop(), name="watchdog-relay-loop"),
            asyncio.create_task(self._pulse_loop(), name="watchdog-pulse-loop"),
            asyncio.create_task(self._expiry_monitor(), name="watchdog-expiry-monitor"),
        }
        done: set[asyncio.Task[None]] = set()
        pending: set[asyncio.Task[None]] = set()
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.close()
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        failure: BaseException | None = None
        for task in done:
            try:
                exc = task.exception()
            except asyncio.CancelledError:
                continue
            if exc is not None and not isinstance(exc, asyncio.CancelledError):
                failure = exc
                break
        await self.wait_closed()
        if failure is not None:
            raise ClosedError("a gateway task failed closed") from failure

    def _validate_startup_sample(self) -> None:
        try:
            sample = self._clock.sample()
        except WatchdogError as exc:
            raise ClosedError("clock health refused the gateway startup") from exc
        if (
            not sample.trusted
            or sample.uncertainty_ns < 0
            or sample.uncertainty_ns > MAX_CLOCK_UNCERTAINTY_NS
        ):
            raise ClosedError("clock trust or uncertainty is outside the approved bound")

    def close(self) -> None:
        """Close listener, relay, and all streams; fail-closed direction."""
        if self._closing:
            return
        self._closing = True
        if self._listener is not None:
            self._listener.close()
        if self._relay is not None:
            self._relay.close()
        current = asyncio.current_task()
        for task in list(self._connection_tasks):
            if task is not current:
                task.cancel()
        self._connection_tasks.clear()
        self._start_finalize()

    def _start_finalize(self) -> None:
        if self._finalize_task is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._finalize_task = loop.create_task(self._finalize_closed(), name="watchdog-finalize")

    async def _finalize_closed(self) -> None:
        """Emit the sanitized closure event, then make the state terminal."""
        # Emission must never keep the gate open; closure still proceeds.
        with contextlib.suppress(WatchdogError, OSError):
            await self._emit("fail-closed", None, {})
        await self._state.fail_closed()

    async def wait_closed(self) -> None:
        self._start_finalize()
        if self._listener is not None:
            await self._listener.wait_closed()
        for task in list(self._connection_tasks):
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._connection_tasks.clear()
        if self._finalize_task is not None:
            await self._finalize_task

    # -- control relay -----------------------------------------------------

    async def _relay_send(self, *, kind: str, payload: dict[str, object]) -> None:
        relay = self._relay
        if relay is None:
            raise ClosedError("control relay is unavailable")
        async with self._send_lock:
            await relay.send(kind=kind, payload=payload)

    async def _relay_loop(self) -> None:
        """Receive exactly one control request at a time; answer in order."""
        relay = self._relay
        assert relay is not None
        while not self._closing:
            try:
                kind, payload = await relay.recv()
            except (WatchdogError, OSError):
                # Disconnect or malformed frame: the link is gone.
                return
            if kind != REQUEST_KIND:
                return
            try:
                request_id, command, params = require_command_request(payload)
            except ProtocolError:
                return
            try:
                value = await self._execute_command(command, params)
                response: dict[str, object] = {
                    "request_id": request_id,
                    "ok": True,
                    "value": value,
                }
            except (WatchdogError, OSError) as exc:
                fatal = isinstance(
                    exc, (ClosedError, LedgerError, ClockError)
                ) or self._state.phase in {Phase.CLOSED, Phase.TERMINAL}
                response = {"request_id": request_id, "ok": False, "value": {}}
                if not await self._attempt_relay_result(response):
                    return
                if fatal:
                    self.close()
                    return
                continue
            if not await self._attempt_relay_result(response):
                return

    async def _attempt_relay_result(self, payload: dict[str, object]) -> bool:
        """Send one command result; a broken relay link ends the loop."""
        try:
            await self._relay_send(kind=RESULT_KIND, payload=payload)
        except (WatchdogError, OSError):
            return False
        return True

    async def _pulse_loop(self) -> None:
        """Periodic liveness pulse; a stopped proxy stops pulsing."""
        while not self._closing:
            await asyncio.sleep(PULSE_INTERVAL_SECONDS)
            try:
                await self._relay_send(kind=PULSE_KIND, payload={"pid": os.getpid()})
            except (WatchdogError, OSError):
                if not self._closing:
                    self.close()
                return

    async def _expiry_monitor(self) -> None:
        """Steady sampling cadence; expiry or clock anomaly closes everything."""
        interval = self._config.expiry_sample_interval_seconds
        if not 0 < interval <= 1.0:
            self.close()
            return
        while not self._closing:
            await asyncio.sleep(interval)
            try:
                status = await self._state.describe()
            except WatchdogError:
                self.close()
                return
            phase = status["phase"]
            if phase in {Phase.CLOSED.value, Phase.TERMINAL.value}:
                self.close()
                return
            if phase not in {Phase.ACTIVE.value, Phase.CASE_PENDING.value}:
                continue
            fields = _expiry_sample(status)
            if fields is None:
                self.close()
                return
            sample_boottime, lease_expires, sample_utc, sample_uncertainty, deadline = fields
            expired = sample_boottime >= lease_expires or (
                deadline is not None and sample_utc + sample_uncertainty >= deadline
            )
            if expired:
                self.close()
                return

    async def _emit(
        self, name: str, signed_object: bytes | None, fields: dict[str, object] | None
    ) -> None:
        payload: dict[str, object] = {
            "name": name,
            "signed_object": b64_object(signed_object) if signed_object is not None else None,
            "fields": {},
        }
        if fields:
            payload["fields"] = fields
        await self._relay_send(kind=EVENT_KIND, payload=payload)

    # -- ingress -----------------------------------------------------------

    def _track_connection(self, reader: StreamReader, writer: StreamWriter) -> None:
        task: asyncio.Task[None] = asyncio.get_running_loop().create_task(
            self._serve(reader, writer)
        )
        self._connection_tasks.add(task)
        task.add_done_callback(self._connection_tasks.discard)

    async def _serve(self, reader: StreamReader, writer: StreamWriter) -> None:
        try:
            fingerprint = peer_fingerprint(writer)
            role = self._role_for(fingerprint)
            await self._liveness_gate()
            packet = self._packet
            if packet is None:
                raise ProtocolError("gateway is not armed")
            request = await read_ingress_request(
                reader,
                origin_host=packet.origin_host,
                max_request_bytes=packet.max_request_bytes,
                peer_role=_peer_role(role),
                forwarding_open=self._forwarding_open(),
            )
            if role == _RUNNER_ROLE and request.target == RESPONSES_TARGET:
                await self._case_flow(writer, request.body)
            elif request.target == ADMIN_TARGET:
                await self._respond_admin(writer)
            else:
                await self._forward_health(writer)
        except (
            WatchdogError,
            OSError,
            RuntimeError,
            h11.LocalProtocolError,
            ssl_module.SSLError,
        ) as exc:
            self._serve_failure(exc)
        finally:
            if not writer.is_closing():
                writer.close()
            with contextlib.suppress(OSError, RuntimeError):
                await writer.wait_closed()

    def _serve_failure(self, exc: BaseException) -> None:
        """Classify one connection failure; state-health failures close all."""
        fatal = isinstance(exc, (ClockError, LedgerError, ClosedError)) or self._state.phase in {
            Phase.CLOSED,
            Phase.TERMINAL,
        }
        if fatal:
            self.close()

    def _role_for(self, fingerprint: str) -> str:
        for role, pinned in self._roles.items():
            if hmac.compare_digest(pinned, fingerprint):
                return role
        raise AuthorizationError("TLS peer identity is not an approved role")

    async def _liveness_gate(self) -> None:
        """Recheck the live state machine before any request bytes are read.

        Refusals are connection-local; whole-process closure is decided by
        the expiry monitor and the state machine's own terminal transitions.
        """
        status = await self._state.describe()
        phase = status["phase"]
        if phase not in {Phase.ACTIVE.value, Phase.CASE_PENDING.value}:
            raise ProtocolError("gateway phase does not admit traffic")
        fields = _expiry_sample(status)
        if fields is None:
            raise ProtocolError("gateway session record is not a bounded expiry sample")
        sample_boottime, lease_expires, sample_utc, sample_uncertainty, deadline = fields
        expired = sample_boottime >= lease_expires or (
            deadline is not None and sample_utc + sample_uncertainty >= deadline
        )
        if expired:
            raise ProtocolError("gateway session validity does not admit traffic")

    def _forwarding_open(self) -> bool:
        return self._state.phase in {Phase.ACTIVE, Phase.CASE_PENDING}

    def _trusted_sample(self) -> ClockSample:
        try:
            sample = self._clock.sample()
        except WatchdogError as exc:
            raise ClosedError("clock health refused a timing bound") from exc
        if (
            not sample.trusted
            or sample.uncertainty_ns < 0
            or sample.uncertainty_ns > MAX_CLOCK_UNCERTAINTY_NS
        ):
            raise ClosedError("clock trust or uncertainty is outside the approved bound")
        return sample

    async def _paced_sample(self) -> ClockSample:
        """Sample a start time guaranteed to postdate the previous sample.

        Pacing waits past ``2 * uncertainty`` so the returned sample
        conservatively postdates the prior trusted sample even when the
        underlying clock advanced by less than its uncertainty bound.
        """
        uncertainty = self._trusted_sample().uncertainty_ns
        padding = 2 * uncertainty + int(ATTESTATION_MARGIN_PAD_SECONDS * 1_000_000_000)
        if padding > MAX_ATTESTATION_MARGIN_NS:
            raise ClosedError("gateway clock uncertainty exceeds the pacing bound")
        if padding > 0:
            await asyncio.sleep(padding / 1_000_000_000)
        return self._trusted_sample()

    async def _attestation_time(self, observed: ClockSample, other_uncertainty_ns: int) -> int:
        """Sample an issue time beyond the combined clock uncertainties.

        The state machine requires the attestation issue time to conservatively
        postdate the observed response by both uncertainties. A short bounded
        wait is the only honest way to satisfy that when the margin is positive.
        """
        margin = observed.uncertainty_ns + other_uncertainty_ns
        if margin > MAX_ATTESTATION_MARGIN_NS:
            raise ClosedError("diagnostic clock uncertainty exceeds the attestation margin bound")
        if margin > 0:
            await asyncio.sleep(margin / 1_000_000_000 + ATTESTATION_MARGIN_PAD_SECONDS)
        return self._trusted_sample().utc_ns

    def _sign_gateway(self, kind: str, payload: dict[str, object]) -> bytes:
        return sign_object(
            kind,
            payload,
            key_id=self._gateway_key_id,
            private_key=self._gateway_private_key,  # type: ignore[arg-type]
        )

    # -- case flow ---------------------------------------------------------

    async def _case_flow(self, writer: StreamWriter, body: bytes) -> None:
        """One approved case from fixed-origin TLS to settlement evidence.

        No step is ever retried; once the dispatch is committed any failure
        closes the whole process and strands the consumed liability. State
        failures before the commit also terminate the process, because the
        state machine marks those transitions terminal itself.
        """
        if self._case_lock.locked() or self._state.phase is not Phase.ACTIVE:
            raise ProtocolError("another case is in flight or forwarding is not active")
        case_id = self._state.next_case_id
        packet = self._packet
        if packet is None:
            raise ProtocolError("gateway is not armed")
        case = _case_by_id(packet, case_id)
        if case is None:
            raise ProtocolError("the ordered case is not available")
        committed = False
        origin_writer: StreamWriter | None = None
        async with self._case_lock:
            status = await self._state.describe()
            if (
                status["phase"] != Phase.ACTIVE.value
                or status["pending_dispatch"] is not None
                or status["dispatched_case"] is not None
            ):
                raise ProtocolError("ordered case dispatch is not open")
            # Fixed-origin TLS must be established before any financial
            # snapshot or dispatch state is consumed. A failed handshake
            # strands nothing: no bytes were sent and no state was consumed.
            reader, opened_writer = await self._open_origin()
            origin_writer = opened_writer
            try:
                permit = await self._state.prepare_dispatch(case.case_id, body)
                committed = True
                await self._prepare_notice(packet, case, permit)
                signed_receipt = await self._await_receipt()
                rendered = self._render_upstream_request(packet, body, case.case_id)

                def initiate() -> bool:
                    if origin_writer is None or origin_writer.is_closing():
                        return False
                    try:
                        origin_writer.write(rendered)
                    except (OSError, RuntimeError):
                        return False
                    else:
                        return True

                await self._state.authorize_and_initiate(permit, signed_receipt, initiate)
                self._receipt_pending = False
                if not await _bounded_flush(origin_writer):
                    raise ClosedError("upstream bytes could not be delivered after initiation")
                await self._stream_origin_response(packet, case, permit, reader, writer)
            except (
                WatchdogError,
                OSError,
                RuntimeError,
                h11.LocalProtocolError,
                ssl_module.SSLError,
            ):
                if committed:
                    self.close()
                raise
            finally:
                if origin_writer is not None and not origin_writer.is_closing():
                    origin_writer.close()

    async def _prepare_notice(self, packet: Packet, case: CaseSpec, permit: DispatchPermit) -> None:
        """Emit the signed preparation notice, then begin awaiting a receipt.

        The pending flag flips before the event is written so the consume
        command can never arrive before the slot it satisfies exists.
        """
        self._receipt_queue = asyncio.Queue(maxsize=1)
        self._receipt_pending = True
        notice = self._sign_gateway(
            "preparation-notice",
            {
                "session_id": packet.session_id,
                "case_id": case.case_id,
                "order": case.order,
                "dispatch_sha256": permit.record_sha256,
                "prepared_utc_ns": permit.prepared_utc_ns,
                "prepared_uncertainty_ns": permit.prepared_uncertainty_ns,
            },
        )
        await self._emit("dispatch-prepared", notice, {"case_id": case.case_id})

    async def _await_receipt(self) -> bytes:
        try:
            return await asyncio.wait_for(self._receipt_queue.get(), RECEIPT_WAIT_SECONDS)
        except TimeoutError as exc:
            raise ClosedError("pre-dispatch receipt was not delivered in time") from exc

    def _render_upstream_request(self, packet: Packet, body: bytes, case_id: str) -> bytes:
        request_id = secrets.token_urlsafe(18)
        rendered_id = f"{case_id}-{request_id}"[:REQUEST_ID_MAX_BYTES]
        connection = h11.Connection(h11.CLIENT)
        output = connection.send(
            h11.Request(
                method=b"POST",
                target=RESPONSES_TARGET,
                headers=[
                    ("Host", packet.origin_host),
                    ("Content-Type", "application/json"),
                    ("Content-Length", str(len(body))),
                    ("Connection", "close"),
                    ("x-request-id", rendered_id),
                ],
            )
        )
        for offset in range(0, len(body), CASE_BODY_CHUNK_BYTES):
            output += connection.send(h11.Data(data=body[offset : offset + CASE_BODY_CHUNK_BYTES]))
        return output + connection.send(h11.EndOfMessage())

    async def _stream_origin_response(
        self,
        packet: Packet,
        case: CaseSpec,
        permit: DispatchPermit,
        origin_reader: StreamReader,
        runner_writer: StreamWriter,
    ) -> None:
        """Inspect and pass through the origin response; sign the witness.

        A failed or stalling downstream runner never stops the inspection:
        the certificate dispatch already committed its liability, so the
        exact upstream evidence is still produced for the verifier.
        """
        origin_connection = h11.Connection(h11.CLIENT)
        runner_connection = _runner_response_connection()
        inspector: ResponseInspector | None = None
        runner_failed = False
        pending_flush = 0
        while True:
            event = await _next_origin_event(
                origin_connection, origin_reader, ORIGIN_READ_TIMEOUT_SECONDS
            )
            if isinstance(event, h11.Response):
                if event.status_code != HTTP_OK:
                    await self._forward_denial_response(
                        runner_connection, runner_writer, origin_connection, origin_reader, event
                    )
                    # The dispatch already committed its liability: no
                    # witness, no settlement, no second attempt.
                    self.close()
                    return
                inspector = _case_inspector(case, event)
                if not await _write_response_head(
                    runner_connection, runner_writer, event, streaming=case.stream
                ):
                    runner_failed = True
            elif isinstance(event, h11.Data):
                if inspector is None:
                    raise ProtocolError("origin data arrived before a response head")
                passthrough = inspector.feed(bytes(event.data))
                if not runner_failed:
                    try:
                        framed = runner_connection.send(h11.Data(data=passthrough))
                        runner_writer.write(framed)
                    except (OSError, RuntimeError, h11.LocalProtocolError):
                        runner_failed = True
                    else:
                        pending_flush += len(framed)
                        if pending_flush >= RUNNER_FLUSH_THRESHOLD_BYTES:
                            if not await _bounded_flush(runner_writer):
                                runner_failed = True
                            pending_flush = 0
            elif isinstance(event, h11.EndOfMessage):
                if inspector is None:
                    raise ProtocolError("origin response ended before a response head")
                evidence = inspector.finish(issued_utc_ns=self._trusted_sample().utc_ns)
                if not runner_failed:
                    try:
                        runner_writer.write(runner_connection.send(h11.EndOfMessage()))
                    except (OSError, RuntimeError, h11.LocalProtocolError):
                        runner_failed = True
                    else:
                        if not await _bounded_flush(runner_writer):
                            runner_failed = True
                witness = self._gateway_witness(packet, case, permit, evidence)
                await self._emit("case-completed", witness, {"case_id": case.case_id})
                return
            else:
                raise ProtocolError("origin response stream ended unexpectedly")

    async def _forward_denial_response(
        self,
        runner_connection: h11.Connection,
        runner_writer: StreamWriter,
        origin_connection: h11.Connection,
        origin_reader: StreamReader,
        origin_response: h11.Response,
    ) -> None:
        """Boundedly pass the origin's non-200 response before closing."""
        body = bytearray()
        while True:
            event = await _next_origin_event(
                origin_connection, origin_reader, ORIGIN_READ_TIMEOUT_SECONDS
            )
            if isinstance(event, h11.Data):
                body.extend(event.data)
                if len(body) > MAX_FORWARD_RESPONSE_BYTES:
                    raise ProtocolError("origin denial response exceeds the bounded buffer")
            elif isinstance(event, h11.EndOfMessage):
                break
            else:
                raise ProtocolError("origin denial response stream ended unexpectedly")
        headers: list[tuple[bytes, bytes]] = [(b"content-length", str(len(body)).encode("ascii"))]
        content_type = _header_value(origin_response.headers, b"content-type")
        if content_type is not None:
            headers.append((b"content-type", content_type))
        try:
            runner_writer.write(
                runner_connection.send(
                    h11.Response(
                        status_code=origin_response.status_code,
                        reason=origin_response.reason,
                        headers=headers,
                    )
                )
            )
            runner_writer.write(runner_connection.send(h11.Data(data=bytes(body))))
            runner_writer.write(runner_connection.send(h11.EndOfMessage()))
            await _bounded_flush(runner_writer)
        except (OSError, RuntimeError, h11.LocalProtocolError):
            pass

    def _gateway_witness(
        self,
        packet: Packet,
        case: CaseSpec,
        permit: DispatchPermit,
        evidence: ResponseEvidence,
    ) -> bytes:
        return self._sign_gateway(
            "response-witness",
            {
                "session_id": packet.session_id,
                "case_id": case.case_id,
                "dispatch_sha256": permit.record_sha256,
                "response_sha256": evidence.response_sha256,
                "issued_utc_ns": evidence.issued_utc_ns,
                "status_code": evidence.status_code,
                "completed": evidence.completed,
                "clean_eof": evidence.clean_eof,
                "input_tokens": evidence.input_tokens,
                "output_tokens": evidence.output_tokens,
                "total_tokens": evidence.total_tokens,
            },
        )

    async def _default_origin_connector(
        self, origin_host: str
    ) -> tuple[StreamReader, StreamWriter]:
        """Bind the packet origin with the process-owned pinned TLS context."""
        context = self._origin_context
        if context is None or self._closing:
            raise ClosedError("gateway origin forwarding is closed")
        return await open_fixed_origin(
            origin_host,
            ssl_context=context,
            expected_certificate_sha256=self._config.origin_certificate_fingerprint_sha256,
            timeout_seconds=ORIGIN_CONNECT_TIMEOUT_SECONDS,
        )

    async def _open_origin(self) -> tuple[StreamReader, StreamWriter]:
        packet = self._packet
        if packet is None or self._origin_context is None or self._closing:
            raise ClosedError("gateway origin forwarding is closed")
        return await self._origin_connector(packet.origin_host)

    # -- health / admin ----------------------------------------------------

    async def _origin_get(
        self, *, target: bytes, request_id: str, max_response_bytes: int
    ) -> tuple[h11.Response, bytes]:
        """One bounded pinned-origin GET with a unique request id, never cached."""
        packet = self._packet
        if packet is None:
            raise ClosedError("gateway is not armed")
        origin_reader, origin_writer = await self._open_origin()
        try:
            connection = h11.Connection(h11.CLIENT)
            head = connection.send(
                h11.Request(
                    method=b"GET",
                    target=target,
                    headers=[
                        ("Host", packet.origin_host),
                        ("Connection", "close"),
                        ("x-request-id", request_id),
                    ],
                )
            )
            origin_writer.write(head + connection.send(h11.EndOfMessage()))
            if not await _bounded_flush(origin_writer):
                raise ProtocolError("origin request could not be delivered")
            response_connection = h11.Connection(h11.CLIENT)
            event = await _next_origin_event(
                response_connection, origin_reader, ORIGIN_READ_TIMEOUT_SECONDS
            )
            if not isinstance(event, h11.Response):
                raise ProtocolError("origin response head was missing")
            response_head: h11.Response = event
            body = bytearray()
            while True:
                event = await _next_origin_event(
                    response_connection, origin_reader, ORIGIN_READ_TIMEOUT_SECONDS
                )
                if isinstance(event, h11.Data):
                    body.extend(event.data)
                    if len(body) > max_response_bytes:
                        raise ProtocolError("origin response exceeds the bounded buffer")
                elif isinstance(event, h11.EndOfMessage):
                    return response_head, bytes(body)
                else:
                    raise ProtocolError("origin response stream ended unexpectedly")
        finally:
            if not origin_writer.is_closing():
                origin_writer.close()
            with contextlib.suppress(OSError, RuntimeError):
                await origin_writer.wait_closed()

    async def _forward_health(self, writer: StreamWriter) -> None:
        """Pass a readiness GET through to the pinned origin, never cached."""
        event, body = await self._origin_get(
            target=HEALTH_TARGET,
            request_id=secrets.token_urlsafe(18),
            max_response_bytes=MAX_FORWARD_RESPONSE_BYTES,
        )
        headers: list[tuple[bytes, bytes]] = [(b"content-length", str(len(body)).encode("ascii"))]
        content_type = _header_value(event.headers, b"content-type")
        if content_type is not None:
            headers.append((b"content-type", content_type))
        connection = h11.Connection(h11.SERVER)
        writer.write(
            connection.send(
                h11.Response(status_code=event.status_code, reason=event.reason, headers=headers)
            )
        )
        writer.write(connection.send(h11.Data(data=body)))
        writer.write(connection.send(h11.EndOfMessage()))
        await _bounded_flush(writer)

    async def _respond_admin(self, writer: StreamWriter) -> None:
        """Audit-only status from the additive read-only accessor."""
        status = await self._state.describe()
        encoded = json.dumps(status, separators=(",", ":"), sort_keys=True).encode("ascii")
        connection = h11.Connection(h11.SERVER)
        writer.write(
            connection.send(
                h11.Response(
                    status_code=HTTP_OK,
                    reason=b"OK",
                    headers=[
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(encoded)).encode("ascii")),
                    ],
                )
            )
        )
        writer.write(connection.send(h11.Data(data=encoded)))
        writer.write(connection.send(h11.EndOfMessage()))
        await _bounded_flush(writer)

    # -- control command handlers ------------------------------------------

    async def _execute_command(self, command: str, params: dict[str, object]) -> dict[str, object]:
        handler = _PROXY_COMMAND_DISPATCH.get(command)
        if handler is None:
            raise ProtocolError("relay command is unknown")
        require_exact_keys(
            params, set(_COMMAND_PARAM_KEYS[command]), label="relay command parameters"
        )
        return await handler(self, params)

    async def _cmd_arm(self, params: dict[str, object]) -> dict[str, object]:
        signed_packet = _signed_param(params, "signed_packet", "signed packet")
        signed_allocation = _signed_param(params, "signed_allocation", "signed allocation")
        packet = await self._state.arm(signed_packet, signed_allocation)
        if packet.runner_identity_sha256 == self._config.verifier_fingerprint_sha256:
            # The durable arm record already exists; both roles cannot share
            # one identity, so refuse and close the whole process regardless.
            self.close()
            raise AuthorizationError("runner and verifier identities must be distinct")
        self._packet = packet
        self._roles[_RUNNER_ROLE] = packet.runner_identity_sha256
        attestation = self._sign_gateway(
            "armed",
            {
                "session_id": packet.session_id,
                "origin_host": packet.origin_host,
                "not_after_utc_ns": packet.not_after_utc_ns,
            },
        )
        await self._emit("armed", attestation, {"session_id": packet.session_id})
        return {"session_id": packet.session_id}

    async def _cmd_challenge(self, _params: dict[str, object]) -> dict[str, object]:
        return {"nonce": await self._state.issue_challenge()}

    async def _cmd_renew(self, params: dict[str, object]) -> dict[str, object]:
        signed_heartbeat = _signed_param(params, "signed_heartbeat", "signed heartbeat")
        deadline = await self._state.renew(signed_heartbeat)
        await self._emit("heartbeat-accepted", None, {"lease_expires_boottime_ns": deadline})
        return {"lease_expires_boottime_ns": deadline}

    async def _cmd_status(self, _params: dict[str, object]) -> dict[str, object]:
        return await self._state.describe()

    async def _cmd_consume_receipt(self, params: dict[str, object]) -> dict[str, object]:
        signed_receipt = _signed_param(params, "signed_receipt", "signed receipt")
        if not self._receipt_pending:
            raise ProtocolError("no dispatch is awaiting a pre-dispatch receipt")
        try:
            self._receipt_queue.put_nowait(signed_receipt)
        except asyncio.QueueFull as exc:
            raise ProtocolError("a receipt is already pending") from exc
        return {}

    async def _cmd_settlement(self, params: dict[str, object]) -> dict[str, object]:
        witness = self._session_witness
        if witness is None:
            raise ProtocolError("no completed case is awaiting settlement")
        signed_settlement = _signed_param(params, "signed_settlement", "signed settlement")
        await self._state.advance(witness, signed_settlement)
        self._session_witness = None
        await self._emit("case-advanced", None, {})
        return {}

    async def _cmd_close(self, params: dict[str, object]) -> dict[str, object]:
        packet = self._packet
        fingerprint = _fingerprint_text(
            params.get("client_fingerprint_sha256"), "close client fingerprint"
        )
        if packet is None or fingerprint != packet.runner_identity_sha256:
            raise AuthorizationError("close command attribution failed")
        close_hash = await self._pre_deny_close()
        return {"close_sha256": close_hash}

    async def _pre_deny_close(self) -> str:
        """One-way close: challenge, pinned-origin health 200, record, close."""
        packet = self._packet
        if packet is None:
            raise ClosedError("gateway is not armed")
        try:
            challenge = await self._state.issue_pre_deny_health_challenge()
            request_id = secrets.token_urlsafe(18)
            response, _body = await self._origin_get(
                target=HEALTH_TARGET,
                request_id=request_id,
                max_response_bytes=MAX_FORWARD_RESPONSE_BYTES,
            )
            _demand(response.status_code == HTTP_OK, "pre-DENY health did not return HTTP 200")
            issued = self._trusted_sample()
            attestation = self._sign_gateway(
                "pre-deny-health",
                {
                    "session_id": packet.session_id,
                    "origin_host": packet.origin_host,
                    "status_code": response.status_code,
                    "tls_valid": True,
                    "request_id": request_id,
                    "challenge": challenge,
                    "issued_utc_ns": issued.utc_ns,
                },
            )
            await self._state.record_pre_deny_health(attestation)
            close_hash = await self._state.close_for_deny()
        except ClosedError:
            raise
        except (
            WatchdogError,
            OSError,
            RuntimeError,
            h11.LocalProtocolError,
            ssl_module.SSLError,
        ) as exc:
            raise ClosedError("one-way close could not complete deterministically") from exc
        await self._emit("closed-for-deny", None, {"close_record_sha256": close_hash})
        return close_hash

    async def _cmd_deny_authorization(self, params: dict[str, object]) -> dict[str, object]:
        signed = _signed_param(params, "signed_authorization", "signed authorization")
        marker = await self._state.authorize_deny(signed)
        await self._emit("deny-authorized", None, {"deny_marker_sha256": marker})
        return {"deny_marker_sha256": marker}

    async def _cmd_probe(self, params: dict[str, object]) -> dict[str, object]:
        packet = self._packet
        if packet is None:
            raise ClosedError("gateway is not armed")
        phase = _identifier_text(params.get("phase"), "probe phase")
        signed_authorization = _signed_param(params, "signed_authorization", "signed authorization")
        # Untrusted read of the verifier's request id happens before the
        # state consumes the marker, so a corrupt command never strands one;
        # ``record_probe_result`` independently cross-checks the binding.
        request_id = _probe_request_id(signed_authorization)
        marker = await self._state.consume_probe(phase, signed_authorization)
        # The probe must conservatively start after the freshly created
        # marker's own sample; a bounded pacing wait outruns both clock
        # uncertainties before the GET.
        started = await self._paced_sample()
        event, body = await self._origin_get(
            target=HEALTH_TARGET,
            request_id=request_id,
            max_response_bytes=MAX_FORWARD_RESPONSE_BYTES,
        )
        if event.status_code != HTTP_DENIED:
            raise ClosedError("diagnostic probe observed an unexpected origin status")
        observed = self._trusted_sample()
        # The attestation issue time must conservatively postdate the
        # observed response by the combined clock uncertainties, or the
        # state machine's monotonicity checks refuse the evidence.
        issued = await self._attestation_time(observed, started.uncertainty_ns)
        attestation = self._sign_gateway(
            "origin-probe-attestation",
            {
                "session_id": packet.session_id,
                "phase": phase,
                "origin_host": packet.origin_host,
                "status_code": event.status_code,
                "tls_valid": True,
                "request_id": request_id,
                "probe_marker_sha256": marker,
                "probe_started_utc_ns": started.utc_ns,
                "probe_uncertainty_ns": started.uncertainty_ns,
                "response_observed_utc_ns": observed.utc_ns,
                "response_uncertainty_ns": observed.uncertainty_ns,
                "response_sha256": hashlib.sha256(body).hexdigest(),
                "issued_utc_ns": issued,
            },
        )
        self._probe_attestations[phase] = attestation
        await self._emit("probe-attested", attestation, {"phase": phase})
        return {
            "phase": phase,
            "probe_marker_sha256": marker,
            "gateway_attestation_b64": b64_object(attestation),
        }

    async def _cmd_probe_proof(self, params: dict[str, object]) -> dict[str, object]:
        phase = _identifier_text(params.get("phase"), "probe phase")
        signed_proof = _signed_param(params, "signed_proof", "verifier probe proof")
        attestation = self._probe_attestations.get(phase)
        if attestation is None:
            raise ProtocolError("no pending gateway attestation for the requested phase")
        await self._state.record_probe_result(attestation, signed_proof)
        self._probe_attestations.pop(phase, None)
        await self._emit("probe-proof-recorded", None, {"phase": phase})
        return {}

    async def _cmd_restart_authorization(self, params: dict[str, object]) -> dict[str, object]:
        signed = _signed_param(params, "signed_authorization", "signed authorization")
        marker = await self._state.authorize_restart(signed)
        self._restart_marker = marker
        await self._emit("restart-authorized", None, {"restart_marker_sha256": marker})
        return {"restart_marker_sha256": marker}

    async def _cmd_restart_gate(self, _params: dict[str, object]) -> dict[str, object]:
        marker = self._restart_marker
        if marker is None:
            raise ProtocolError("no recorded restart authorization is ready for the gate")
        initiator = self._restart_mutation_initiator or _refusing_initiator
        nonce = await self._state.initiate_restart(marker, initiator)
        await self._emit("restart-gated", None, {})
        return {"restart_nonce": nonce}

    async def _cmd_restart_record(self, params: dict[str, object]) -> dict[str, object]:
        signed_attestation = _signed_param(params, "signed_attestation", "signed attestation")
        signed_start_proof = _signed_param(params, "signed_start_proof", "signed start proof")
        await self._state.record_restart(signed_attestation, signed_start_proof)
        self._restart_marker = None
        await self._emit("restart-recorded", None, {})
        return {}


# -- module-level helpers --------------------------------------------------


# One dispatch entry per relay command; the table lives after ProxyProcess
# because it binds the command handler methods.
_PROXY_COMMAND_DISPATCH: Mapping[str, ProxyCommandMethod] = {
    "arm": ProxyProcess._cmd_arm,
    "challenge": ProxyProcess._cmd_challenge,
    "renew": ProxyProcess._cmd_renew,
    "status": ProxyProcess._cmd_status,
    "consume-receipt": ProxyProcess._cmd_consume_receipt,
    "settlement": ProxyProcess._cmd_settlement,
    "close": ProxyProcess._cmd_close,
    "deny-authorization": ProxyProcess._cmd_deny_authorization,
    "probe": ProxyProcess._cmd_probe,
    "probe-proof": ProxyProcess._cmd_probe_proof,
    "restart-authorization": ProxyProcess._cmd_restart_authorization,
    "restart-gate": ProxyProcess._cmd_restart_gate,
    "restart-record": ProxyProcess._cmd_restart_record,
}


def require_command_request(
    payload: dict[str, object],
) -> tuple[str, str, dict[str, object]]:
    """Validate one control request frame exactly; return its three parts."""
    request = require_exact_keys(
        payload, {"request_id", "command", "params"}, label="control request"
    )
    request_id = _identifier_text(request["request_id"], "control request ID")
    command = _identifier_text(request["command"], "control command")
    params = request["params"]
    if not isinstance(params, dict):
        raise ProtocolError("control command parameters must be an object")
    return request_id, command, params


def _signed_param(payload: dict[str, object], key: str, label: str) -> bytes:
    return b64_decode_object(payload.get(key), label)


def _fingerprint_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.isascii():
        raise ProtocolError(f"{label} must be an ASCII string")
    if len(value) != SHA256_HEX_LENGTH or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ProtocolError(f"{label} is not a lower-case sha256 hex digest")
    return value


def _identifier_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.isascii() or len(value) > REQUEST_ID_MAX_BYTES:
        raise ProtocolError(f"{label} must be a bounded ASCII identifier")
    return value


def _demand(condition: bool, message: str) -> None:
    """Raise a fail-closed error from a single shared point."""
    if not condition:
        raise ClosedError(message)


def _expiry_sample(
    status: dict[str, object],
) -> tuple[int, int, int, int, int | None] | None:
    """Narrow the five expiry fields of describe(); None when unmodelled."""
    sample_boottime = status["sample_boottime_ns"]
    lease_expires = status["lease_expires_boottime_ns"]
    sample_utc = status["sample_utc_ns"]
    sample_uncertainty = status["sample_uncertainty_ns"]
    deadline: object = status["not_after_utc_ns"]
    if (
        not isinstance(sample_boottime, int)
        or not isinstance(lease_expires, int)
        or not isinstance(sample_utc, int)
        or not isinstance(sample_uncertainty, int)
        or (deadline is not None and not isinstance(deadline, int))
    ):
        return None
    return (sample_boottime, lease_expires, sample_utc, sample_uncertainty, deadline)


def _refusing_initiator(_nonce: str) -> bool:
    """Local default: refuse the gate; real restart initiation is injectable."""
    return False


def _peer_role(role: str) -> Literal["runner", "verifier"]:
    if role == _RUNNER_ROLE:
        return "runner"
    if role == _VERIFIER_ROLE:
        return "verifier"
    raise AuthorizationError("TLS peer identity is not an approved role")


def _case_by_id(packet: Packet | None, case_id: str | None) -> CaseSpec | None:
    if packet is None or case_id is None:
        return None
    for case in packet.cases:
        if case.case_id == case_id:
            return case
    return None


def _case_inspector(case: CaseSpec, _origin_response: h11.Response) -> ResponseInspector:
    return ResponseInspector(
        case_id=case.case_id,
        status_code=HTTP_OK,
        streaming=case.stream,
        limits=ResponseLimits(
            max_input_tokens=case.max_input_tokens,
            max_output_tokens=case.max_output_tokens,
        ),
    )


def _probe_request_id(signed_authorization: bytes) -> str:
    """Read the verifier's request id without authorizing anything.

    The signed object is verified inside the state machine; this untrusted
    read is only used to mirror the verifier's request id into the gateway
    attestation, and ``record_probe_result`` cross-checks both bindings.
    """
    envelope = parse_canonical_json(signed_authorization)
    if not isinstance(envelope, dict):
        raise ProtocolError("signed authorization envelope must be an object")
    require_exact_keys(
        envelope, {"kind", "key_id", "payload", "signature"}, label="signed authorization"
    )
    payload = envelope["payload"]
    if not isinstance(payload, dict):
        raise ProtocolError("signed authorization payload must be an object")
    return _identifier_text(payload.get("request_id"), "authorization request ID")


def _header_value(headers: Iterable[_OriginHeaderPair], name: bytes) -> bytes | None:
    for raw_name, raw_value in headers:
        decoded_name = raw_name if isinstance(raw_name, bytes) else raw_name.encode("ascii")
        if decoded_name.lower() == name:
            return raw_value if isinstance(raw_value, bytes) else raw_value.encode("ascii")
    return None


async def _next_origin_event(
    connection: h11.Connection, reader: StreamReader, timeout_seconds: float
) -> object:
    """Return the next bounded origin HTTP event or fail closed."""
    while True:
        try:
            event = connection.next_event()
        except h11.LocalProtocolError as exc:
            raise ProtocolError("origin HTTP framing is invalid") from exc
        if event is not h11.NEED_DATA:
            return event
        try:
            data = await asyncio.wait_for(reader.read(READ_CHUNK_BYTES), timeout_seconds)
        except TimeoutError as exc:
            raise ProtocolError("origin response read timed out") from exc
        except OSError as exc:
            raise ProtocolError("origin connection failed during a response") from exc
        connection.receive_data(data)


def _runner_response_connection() -> h11.Connection:
    """Initialize framing for the already validated HTTP/1.1 POST request.

    The ingress parser owns the actual request bytes. This fresh output serializer
    needs only its validated method/version to select HTTP/1.1 chunk framing;
    the empty request below is local state initialization, never network output.
    """
    connection = h11.Connection(h11.SERVER)
    connection.receive_data(
        b"POST "
        + RESPONSES_TARGET
        + b" HTTP/1.1\r\nHost: gateway.invalid\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
    )
    if not isinstance(connection.next_event(), h11.Request) or not isinstance(
        connection.next_event(), h11.EndOfMessage
    ):
        raise ProtocolError("validated runner framing could not be initialized")
    return connection


async def _write_response_head(
    runner_connection: h11.Connection,
    runner_writer: StreamWriter,
    origin_response: h11.Response,
    *,
    streaming: bool,
) -> bool:
    """Forward the mapped head; only body-framing headers are forwarded."""
    headers: list[tuple[bytes, bytes]] = []
    content_type = _header_value(origin_response.headers, b"content-type")
    if content_type is not None:
        headers.append((b"content-type", content_type))
    content_length = _header_value(origin_response.headers, b"content-length")
    if streaming or content_length is None:
        headers.append((b"transfer-encoding", b"chunked"))
    else:
        headers.append((b"content-length", content_length))
    try:
        runner_writer.write(
            runner_connection.send(
                h11.Response(
                    status_code=origin_response.status_code,
                    reason=origin_response.reason,
                    headers=headers,
                )
            )
        )
    except (OSError, RuntimeError, h11.LocalProtocolError):
        return False
    return True


async def _bounded_flush(writer: StreamWriter) -> bool:
    """Drain one bounded writer; False marks the peer stream as failed."""
    try:
        await asyncio.wait_for(writer.drain(), RUNNER_FLUSH_TIMEOUT_SECONDS)
    except (TimeoutError, OSError, RuntimeError):
        return False
    return True
