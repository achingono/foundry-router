"""Runner-host supervisor: launch boundaries, child liveness, heartbeat renewal.

One process per watchdog session on the runner host. It launches exactly one
runner child with an irreversibly dropped identity, observes that exact child
synchronously, and renews the gateway lease with supervisor-signed heartbeats
only while the exact child PID and its start identity are alive. On child exit,
controller loss, or any uncertainty it stops renewal and exits closed. It never
administers the gateway and never receives provider credentials. On any host
where a required launch boundary cannot be enforced it refuses to launch.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import ctypes.util
import errno
import os
import resource
import secrets
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from .errors import AuthorizationError, ClosedError, ProtocolError, WatchdogError
from .relay import (
    EVENT_KIND,
    REQUEST_KIND,
    RESULT_KIND,
    RelayClient,
    b64_object,
    client_context,
)
from .schema import require_exact_keys
from .signing import sign_object

if TYPE_CHECKING:
    from collections.abc import Callable
    from subprocess import Popen

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from .clock import Clock
    from .config import SupervisorConfig

CAPABILITY_DROP_BOUND = 64
MAX_CHILD_FD_COUNT = 65_536
MAX_SESSION_ID_LENGTH = 128
MAX_SYSCTL_DIGITS = 8
STAT_MIN_FIELDS = 20
STAT_START_TIME_INDEX = 19
STAT_SPLIT_COUNT = 2
PR_SET_NO_NEW_PRIVS = 38
PR_CAPBSET_DROP = 40
REAP_GRACE_SECONDS = 10.0

_RESULT_FRAME_KEYS = {"request_id", "ok", "value"}
_CONTROL_FRAME_KEYS = {"name", "signed_object", "fields"}

type ChildIdentityProbe = Callable[[int], tuple[bool, str]]
type ControlChannelFactory = Callable[[], "ControlChannel"]


class ControlEndpointConfig(Protocol):
    """Fields required of any per-role config to open one mTLS sender link."""

    @property
    def control_host(self) -> str: ...

    @property
    def control_port(self) -> int: ...

    @property
    def control_ca_file(self) -> Path: ...

    @property
    def client_certificate_file(self) -> Path: ...

    @property
    def client_private_key_file(self) -> Path: ...


@runtime_checkable
class ControlChannel(Protocol):
    """One authenticated sender link to the control relay.

    `next_event` returns authenticated proxy events (armed first) and None
    once the link has ended. `request` relays exactly one command and returns
    the proxy's own answer only for a confirmed success; every refusal raises
    instead of fabricating or substituting a value.
    """

    async def next_event(
        self,
    ) -> tuple[str, str | None, dict[str, object]] | None: ...

    async def request(self, command: str, params: dict[str, object]) -> dict[str, object]: ...

    def close(self) -> None: ...


def _read_proc_int(path: Path, *, label: str) -> int:
    """Read a bounded integer sysctl value; a missing file refuses the check."""
    try:
        raw = path.read_text("ascii").strip()
    except (OSError, UnicodeError) as exc:
        raise ClosedError(f"supervisor cannot read the {label} hardening signal") from exc
    if not raw.isdigit() or len(raw) > MAX_SYSCTL_DIGITS:
        raise ClosedError(f"supervisor {label} hardening value is not bounded")
    return int(raw)


def assert_linux_launch_boundary() -> None:
    """Refuse to launch unless every required child boundary is enforceable.

    The supervisor must run as root to commit the identity drop, the runner
    identity must be a real drop from the superuser, ptrace must not permit
    the child to reach the supervisor, and kernel information exposure under
    /proc policy must be restricted. Missing signals refuse the launch rather
    than falling back to an unguarded mode.
    """
    if sys.platform != "linux":
        raise ClosedError("supervisor launch requires an enforceable Linux boundary")
    if os.geteuid() != 0:
        raise ClosedError("supervisor must run with root privileges to drop the child identity")
    for path, label in (
        (Path("/proc/sys/kernel/yama/ptrace_scope"), "yama ptrace scope"),
        (Path("/proc/sys/kernel/kptr_restrict"), "kernel pointer restriction"),
        (Path("/proc/sys/kernel/dmesg_restrict"), "kernel message restriction"),
    ):
        if _read_proc_int(path, label=label) < 1:
            raise ClosedError(f"supervisor launch requires {label} hardening")


def _prctl_call(  # noqa: PLR0913, PLR0917 -- one positional slot per raw syscall argument
    prctl: Callable[..., int], operation: int, arg1: int, arg2: int, arg3: int, arg4: int
) -> int:
    ctypes.set_errno(0)
    return int(prctl(operation, arg1, arg2, arg3, arg4))


def _prctl_required(  # noqa: PLR0913, PLR0917 -- one positional slot per raw syscall argument
    prctl: Callable[..., int], operation: int, arg1: int, arg2: int, arg3: int, arg4: int
) -> None:
    if _prctl_call(prctl, operation, arg1, arg2, arg3, arg4) != 0:
        raise ClosedError(
            f"supervisor child hardening prctl({operation}) failed (errno {ctypes.get_errno()})"
        )


def _child_preconfigure(runner_gid: int, runner_uid: int) -> None:
    """In-child irreversibility: harden, then drop the identity for good."""
    if sys.platform != "linux":
        raise ClosedError("child hardening requires an enforceable Linux boundary")
    soft_limit, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
    os.closerange(3, min(soft_limit, MAX_CHILD_FD_COUNT))
    libc = ctypes.CDLL(ctypes.util.find_library("c") or None, use_errno=True)
    # ctypes resolves the prctl symbol on the loaded library at runtime.
    prctl = libc.prctl
    prctl.argtypes = (
        ctypes.c_int,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
    )
    prctl.restype = ctypes.c_int
    _prctl_required(prctl, PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
    # The bounding set must be dropped while the process still holds it; after
    # the identity drop the calls below become impossible to enforce.
    for capability in range(CAPABILITY_DROP_BOUND):
        if _prctl_call(prctl, PR_CAPBSET_DROP, capability, 0, 0, 0) == 0:
            continue
        if ctypes.get_errno() == errno.EINVAL:
            # Kernels report EINVAL for slots above CAP_LAST_CAP; no such
            # capability exists to drop, so only this one errno is tolerated.
            continue
        raise ClosedError(f"supervisor child could not drop capability {capability}")
    os.setgroups([])
    os.setgid(runner_gid)
    os.setuid(runner_uid)
    os.umask(0o077)


def linux_child_identity(pid: int) -> tuple[bool, str]:
    """True-with-start-identity while the process is alive and not a zombie.

    The start identity is the kernel process start time (field 22 of
    `/proc/<pid>/stat`), which binds the renewal to the exact launched process
    and survives PID reuse. Any host that cannot observe that identity refuses
    renewal rather than guessing.
    """
    if sys.platform != "linux":
        raise ClosedError("child identity observation requires Linux /proc")
    try:
        raw = Path(f"/proc/{pid}/stat").read_text("ascii")
    except (OSError, UnicodeError) as exc:
        raise ClosedError("child identity observation failed") from exc
    parts = raw.rsplit(")", STAT_SPLIT_COUNT - 1)
    if len(parts) != STAT_SPLIT_COUNT:
        raise ClosedError("child identity observation is malformed")
    fields = parts[1].split()
    if len(fields) < STAT_MIN_FIELDS:
        raise ClosedError("child identity observation is truncated")
    state = fields[0]
    start_id = fields[STAT_START_TIME_INDEX]
    if not start_id.isascii() or not start_id or len(start_id) > MAX_SESSION_ID_LENGTH:
        raise ClosedError("child start identity is not a bounded identifier")
    return (state not in {"Z", "X", "x"}, start_id)


class RunnerLaunch:
    """A committed launch result: pid plus the pinned kernel start identity."""

    def __init__(self, process: Popen[bytes], start_id: str) -> None:
        self.process = process
        self.start_id = start_id

    @property
    def pid(self) -> int:
        return self.process.pid


def _launch_runner(config: SupervisorConfig, identity: ChildIdentityProbe) -> RunnerLaunch:
    """Spawn exactly one runner child with all boundaries committed first."""
    try:
        process = subprocess.Popen(
            [str(config.runner_executable), *config.runner_arguments],
            cwd=str(config.runner_executable.parent),
            env={},
            # The supervisor starts no worker threads on its run loop.
            preexec_fn=lambda: _child_preconfigure(  # noqa: PLW1509
                config.runner_gid, config.runner_uid
            ),
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError, WatchdogError) as exc:
        raise ClosedError("supervisor child launch failed") from exc
    try:
        alive, start_id = identity(process.pid)
    except WatchdogError as exc:
        # Fail-stop: a launch whose identity cannot be pinned leaves nothing
        # behind under the supervisor.
        with contextlib.suppress(OSError):
            process.kill()
        with contextlib.suppress(OSError):
            process.wait()
        raise ClosedError("launched child identity could not be pinned") from exc
    if not alive:
        raise ClosedError("launched child vanished before its identity was pinned")
    return RunnerLaunch(process, start_id)


class ControlTlsChannel:
    """Default channel: one mTLS sender link; events and answers are muxed.

    The link is single-flight: one command may be outstanding at a time. Event
    frames are buffered for `next_event` and consumed only by the reader task,
    so peer closure is always observed read-side; the buffer receives a final
    None marker when the link ends.
    """

    def __init__(self, config: ControlEndpointConfig) -> None:
        self._config = config
        self._opened = False
        self._relay: RelayClient | None = None
        self._events: asyncio.Queue[dict[str, object] | None] | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._pending: asyncio.Future[dict[str, object]] | None = None

    async def _ensure_open(self) -> None:
        if self._opened:
            return
        self._opened = True
        try:
            context = client_context(
                ca_file=str(self._config.control_ca_file),
                client_certificate_file=str(self._config.client_certificate_file),
                client_private_key_file=str(self._config.client_private_key_file),
            )
            reader, writer = await asyncio.open_connection(
                self._config.control_host,
                self._config.control_port,
                ssl=context,
                server_hostname=self._config.control_host,
            )
            relay = RelayClient(reader, writer, kinds=frozenset({RESULT_KIND, EVENT_KIND}))
        except (OSError, WatchdogError) as exc:
            raise ClosedError("supervisor cannot open its control link") from exc
        self._relay = relay
        self._events = asyncio.Queue(maxsize=128)
        self._reader_task = asyncio.create_task(
            self._read_frames(), name="watchdog-supervisor-link"
        )

    async def _read_frames(self) -> None:
        relay = self._relay
        queue = self._events
        if relay is None or queue is None:
            return
        try:
            while True:
                kind, payload = await relay.recv()
                if kind == EVENT_KIND:
                    queue.put_nowait(payload)
                elif kind == RESULT_KIND:
                    self._consume_result(payload)
                else:
                    raise ProtocolError("supervisor control frame is not a session kind")
        except (WatchdogError, OSError):
            self._release_pending_result()
        finally:
            self._events = None
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(None)  # end-of-events marker after the link ends

    def _consume_result(self, payload: dict[str, object]) -> None:
        frame = require_exact_keys(payload, _RESULT_FRAME_KEYS, label="supervisor result")
        future = self._pending
        if future is None or future.done():
            raise ProtocolError("supervisor received an answer without a request")
        self._pending = None
        ok = frame["ok"]
        value = frame["value"]
        if not isinstance(ok, bool) or not isinstance(value, dict):
            raise ProtocolError("supervisor result is not a bounded answer pair")
        if not ok:
            raise ClosedError("control relay refused a supervisor command")
        future.set_result(value)

    def _release_pending_result(self) -> None:
        future = self._pending
        self._pending = None
        if future is not None and not future.done():
            future.set_exception(ClosedError("supervisor control link ended"))

    async def next_event(
        self,
    ) -> tuple[str, str | None, dict[str, object]] | None:
        """Return one authenticated proxy event, or None when the link ends."""
        await self._ensure_open()
        queue = self._events
        if queue is None:
            return None
        payload = await queue.get()
        if payload is None:
            return None
        event = require_exact_keys(payload, _CONTROL_FRAME_KEYS, label="supervisor event")
        name = event["name"]
        if not isinstance(name, str):
            raise ProtocolError("supervisor event frame is malformed")
        signed_object = event["signed_object"]
        if signed_object is not None and not isinstance(signed_object, str):
            raise ProtocolError("supervisor event signed object must be text or null")
        fields = event["fields"]
        if not isinstance(fields, dict):
            raise ProtocolError("supervisor event fields must be an object")
        return name, signed_object, fields

    async def request(self, command: str, params: dict[str, object]) -> dict[str, object]:
        """Relay exactly one command; the answer is the proxy's own value."""
        await self._ensure_open()
        relay = self._relay
        if relay is None or self._events is None:
            raise ClosedError("supervisor control channel is closed")
        if self._pending is not None:
            raise ClosedError("supervisor has one command in flight")
        future: asyncio.Future[dict[str, object]] = asyncio.get_running_loop().create_future()
        self._pending = future
        request_id = secrets.token_hex(8)
        try:
            await relay.send(
                kind=REQUEST_KIND,
                payload={"request_id": request_id, "command": command, "params": params},
            )
        except WatchdogError as exc:
            self.close()
            raise ClosedError("supervisor cannot reach the control relay") from exc
        try:
            return await future
        finally:
            if self._pending is future and not future.done():
                self._pending = None
                future.cancel()

    def close(self) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            self._reader_task = None
        if self._relay is not None:
            self._relay.close()
            self._relay = None
        self._release_pending_result()


class SupervisorProcess:
    """Fail-stop supervisor; renews only for its exact, live child."""

    def __init__(  # noqa: PLR0913 -- every dependency is an independently configured seam
        self,
        *,
        config: SupervisorConfig,
        clock: Clock,
        supervisor_private_key: Ed25519PrivateKey,
        channel_factory: ControlChannelFactory | None = None,
        child_identity: ChildIdentityProbe | None = None,
        launcher: Callable[[SupervisorConfig, ChildIdentityProbe], RunnerLaunch] | None = None,
    ) -> None:
        self._config = config
        self._clock = clock
        self._private_key = supervisor_private_key
        self._channel_factory: ControlChannelFactory = channel_factory or (
            lambda: ControlTlsChannel(config)
        )
        self._child_identity: ChildIdentityProbe = child_identity or linux_child_identity
        self._launcher = launcher or _launch_runner
        self._session_id: str | None = None
        self._child_start_id: str | None = None
        self._child_pid: int | None = None
        self._launch: RunnerLaunch | None = None
        self._closed = False
        self._closure_reason: str | None = None
        self._runner_returncode: int | None = None

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def runner_returncode(self) -> int | None:
        return self._runner_returncode

    @property
    def child_pid(self) -> int | None:
        return self._child_pid

    def close(self) -> None:
        """Stop renewal; the failure is one-way and never reset."""
        self._closed = True

    async def run(self) -> int:
        """Launch the child, renew while it lives, exit with its exit code.

        Raises when the supervisor must instead exit closed: an unenforceable
        launch boundary, an unpinable child identity, or any renewal
        uncertainty. The healthy end path returns the child's own exit code.
        """
        assert_linux_launch_boundary()
        launch = self._launcher(self._config, self._child_identity)
        self._launch = launch
        self._child_pid = launch.pid
        self._child_start_id = launch.start_id
        channel = self._channel_factory()
        try:
            session_id = await self._await_armed(channel)
            await self._renew_until_child_exits(channel, session_id)
        finally:
            channel.close()
        if self._closed:
            reason = self._closure_reason
            raise ClosedError(
                f"supervisor closed before the runner finished{f' ({reason})' if reason else ''}"
            )
        returncode = self._runner_returncode
        if returncode is None:
            raise ClosedError("supervisor child exit is unobserved")
        return returncode

    async def _await_armed(self, channel: ControlChannel) -> str:
        """Subscribe first; the first armed event binds the session identity."""
        while not self._closed:
            event = await channel.next_event()
            if event is None:
                raise ClosedError("control link ended before the gateway armed")
            name, signed_object, fields = event
            del signed_object  # events carry the gateway's own attestations
            if name != "armed":
                continue
            session_id = fields.get("session_id")
            if (
                not isinstance(session_id, str)
                or not session_id.isascii()
                or not session_id
                or len(session_id) > MAX_SESSION_ID_LENGTH
            ):
                raise ProtocolError("armed event carries no bounded session identity")
            self._session_id = session_id
            return session_id
        raise ClosedError("supervisor closed before the gateway armed")

    async def _renew_until_child_exits(self, channel: ControlChannel, session_id: str) -> None:
        """Renew until the child exits; every uncertainty closes the session."""
        while not self._closed and self._child_pid is not None:
            await asyncio.sleep(self._config.heartbeat_interval_seconds)
            if self._closed or self._child_pid is None:
                break
            try:
                renewed = await self._heartbeat_once(channel, session_id)
            except WatchdogError as exc:
                self._closure_reason = str(exc)
                self.close()
                break
            if not renewed:
                break  # clean child exit, already observed
            if self._child_had_exited():
                break
        await self._reap_child()

    def _child_had_exited(self) -> bool:
        """Synchronous child observation immediately after each renewal."""
        if self._launch is None:
            raise ClosedError("supervisor launch record is missing")
        try:
            returncode = self._launch.process.poll()
        except (OSError, ValueError) as exc:
            raise ClosedError("child process observation failed") from exc
        if returncode is not None:
            self._runner_returncode = returncode
            return True
        return False

    async def _reap_child(self) -> None:
        """Synchronous final wait so no runner child outlives the supervisor."""
        if self._runner_returncode is not None or self._launch is None:
            return
        process = self._launch.process
        try:
            self._runner_returncode = await asyncio.to_thread(process.wait, REAP_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            self.close()
            with contextlib.suppress(OSError):
                process.kill()
            self._runner_returncode = await asyncio.to_thread(process.wait)
        except (OSError, ValueError) as exc:
            raise ClosedError("child reap failed") from exc

    async def _heartbeat_once(self, channel: ControlChannel, session_id: str) -> bool:
        """One qualifying renewal: sample, check, challenge, sign, renew."""
        # The trusted timestamp is sampled before the synchronous check so the
        # gateway can bind this heartbeat to a moment that predates liveness.
        sample = self._clock.sample()
        if not sample.trusted:
            raise ClosedError("trusted time status is unavailable for renewal")
        pid = self._child_pid
        if pid is None:
            raise ClosedError("supervisor lost its child identity")
        alive, start_id = self._child_identity(pid)
        if not alive:
            self._child_had_exited()
            return False  # clean child exit; the loop reaps and returns the code
        if self._child_start_id is not None and start_id != self._child_start_id:
            raise AuthorizationError("child identity indicates PID reuse")
        challenge = await self._fresh_nonce(channel)
        signed_heartbeat = sign_object(
            "heartbeat",
            {
                "session_id": session_id,
                "challenge": challenge,
                "checked_at_utc_ns": sample.utc_ns,
                "process_id": pid,
                "process_start_id": start_id,
            },
            key_id=self._config.supervisor_key_id,
            private_key=self._private_key,
        )
        value = await channel.request("renew", {"signed_heartbeat": b64_object(signed_heartbeat)})
        answer = require_exact_keys(value, {"lease_expires_boottime_ns"}, label="renewal answer")
        expires = answer["lease_expires_boottime_ns"]
        if (
            isinstance(expires, bool)
            or not isinstance(expires, int)
            or expires <= sample.boottime_ns
        ):
            raise ProtocolError("renewal answer is not a bounded future expiry")
        return True

    async def _fresh_nonce(self, channel: ControlChannel) -> str:
        """One fresh gateway nonce per renewal; stale or replayed ones abort."""
        value = await channel.request("challenge", {})
        answer = require_exact_keys(value, {"nonce"}, label="challenge answer")
        nonce = answer["nonce"]
        if (
            not isinstance(nonce, str)
            or not nonce.isascii()
            or not nonce
            or len(nonce) > MAX_SESSION_ID_LENGTH
        ):
            raise ProtocolError("challenge answer is not a bounded nonce")
        return nonce
