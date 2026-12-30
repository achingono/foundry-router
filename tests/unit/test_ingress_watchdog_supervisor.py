"""Supervisor unit tests: launch-boundary refusals and the heartbeat loop."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/quality"))

from ingress_watchdog import supervisor as supervisor_mod
from ingress_watchdog.clock import FakeClock
from ingress_watchdog.config import SupervisorConfig
from ingress_watchdog.errors import ClosedError, ProtocolError

if TYPE_CHECKING:
    from collections.abc import Callable

_HEARTBEAT_KEYS = {
    "session_id",
    "challenge",
    "checked_at_utc_ns",
    "process_id",
    "process_start_id",
}


def make_config(
    tmp_path: Path,
    *,
    runner_executable: Path | None = None,
    runner_arguments: list[str] | None = None,
) -> SupervisorConfig:
    return SupervisorConfig(
        control_host="127.0.0.1",
        control_port=1,
        control_ca_file=tmp_path / "ca.pem",
        client_certificate_file=tmp_path / "client.pem",
        client_private_key_file=tmp_path / "client.key",
        supervisor_key_id="supervisor-test",
        supervisor_private_key_file=tmp_path / "supervisor.key",
        runner_executable=runner_executable or tmp_path / "runner",
        runner_arguments=runner_arguments or [],
        runner_uid=1234,
        runner_gid=1234,
        heartbeat_interval_seconds=0.005,
    )


class FakeProcess:
    """A child stand-in with scripted poll results and a final exit code."""

    def __init__(self, poll_results: list[int | None], final_code: int) -> None:
        self.pid = 4711
        self._poll_results = list(poll_results)
        self._final_code = final_code
        self.returncode: int | None = None
        self.wait_calls = 0

    def poll(self) -> int | None:
        if self.returncode is not None:
            return self.returncode
        if self._poll_results:
            self.returncode = self._poll_results.pop(0)
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        if self.returncode is None:
            self.returncode = self._final_code
        return self.returncode


class FakeLaunch:
    def __init__(self, process: FakeProcess, start_id: str) -> None:
        self.process = process
        self.start_id = start_id

    @property
    def pid(self) -> int:
        return self.process.pid


class FakeChannel:
    """Scripted ControlChannel: events for arming, answers for commands."""

    def __init__(
        self,
        events: list[tuple[str, str | None, dict[str, object]]],
        *,
        renew_answers: list[dict[str, object]] | None = None,
        renew_error: Exception | None = None,
        challenge_answer: dict[str, object] | None = None,
        challenge_error: Exception | None = None,
    ) -> None:
        self.events = list(events)
        self.renew_answers = list(renew_answers or [])
        self.renew_error = renew_error
        self.challenge_answer = challenge_answer
        self.challenge_error = challenge_error
        self.requests: list[tuple[str, dict[str, object]]] = []
        self.heartbeats: list[dict[str, object]] = []
        self.nonces: list[str] = []
        self.closed = False
        self.renew_count = 0

    async def next_event(
        self,
    ) -> tuple[str, str | None, dict[str, object]] | None:
        if self.events:
            return self.events.pop(0)
        return None

    async def request(self, command: str, params: dict[str, object]) -> dict[str, object]:
        self.requests.append((command, params))
        if command == "challenge":
            if self.challenge_error is not None:
                raise self.challenge_error
            if self.challenge_answer is not None:
                return self.challenge_answer
            nonce = f"nonce-{len(self.nonces) + 1}"
            self.nonces.append(nonce)
            return {"nonce": nonce}
        if command == "renew":
            self.renew_count += 1
            encoded = base64.b64decode(str(params["signed_heartbeat"]))
            heartbeat = json.loads(encoded.decode("utf-8"))
            self.heartbeats.append(heartbeat)
            if self.renew_error is not None:
                raise self.renew_error
            if self.renew_answers:
                return self.renew_answers.pop(0)
            return {"lease_expires_boottime_ns": 10_000_000_000 + 6_000_000_000}
        raise ClosedError(f"fake channel has no answer for {command}")

    def close(self) -> None:
        self.closed = True


async def _run_supervisor(  # noqa: PLR0913 -- one seam per injected dependency
    tmp_path: Path,
    *,
    channel: FakeChannel,
    process: FakeProcess,
    start_id: str = "start-99",
    clock: FakeClock | None = None,
    identity: Callable[[int], tuple[bool, str]] | None = None,
) -> int:
    if clock is None:
        clock = FakeClock()

    def default_identity(_pid: int) -> tuple[bool, str]:
        return (True, start_id)

    factory_calls: list[int] = []
    config = make_config(tmp_path)
    supervisor = supervisor_mod.SupervisorProcess(
        config=config,
        clock=clock,
        supervisor_private_key=Ed25519PrivateKey.generate(),
        channel_factory=lambda: (factory_calls.append(1), channel)[1],
        child_identity=identity or default_identity,
        launcher=lambda _config, _identity: FakeLaunch(process, start_id),
    )
    # Loop behavior is platform-independent and injection-tested; the launch
    # boundary itself is covered by the dedicated boundary tests above.
    original_boundary = supervisor_mod.assert_linux_launch_boundary
    supervisor_mod.assert_linux_launch_boundary = lambda: None
    try:
        return await supervisor.run()
    finally:
        supervisor_mod.assert_linux_launch_boundary = original_boundary


# -- launch boundary --------------------------------------------------------


async def test_run_refuses_on_non_linux_hosts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    factory_calls: list[int] = []
    channel = FakeChannel([])

    def launch(_config: object, _identity: object) -> FakeLaunch:
        raise AssertionError("launcher must not run outside Linux")

    supervisor = supervisor_mod.SupervisorProcess(
        config=make_config(tmp_path),
        clock=FakeClock(),
        supervisor_private_key=Ed25519PrivateKey.generate(),
        channel_factory=lambda: (factory_calls.append(1), channel)[1],
        child_identity=lambda _pid: (True, "start-1"),
        launcher=launch,
    )
    with pytest.raises(ClosedError, match="Linux boundary"):
        await supervisor.run()
    assert factory_calls == []
    assert not channel.closed


async def test_launch_boundary_requires_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(supervisor_mod.os, "geteuid", lambda: 1000)
    with pytest.raises(ClosedError, match="root privileges"):
        supervisor_mod.assert_linux_launch_boundary()


async def test_launch_boundary_requires_each_proc_hardening(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(supervisor_mod.os, "geteuid", lambda: 0)
    readings = {"yama ptrace scope": 1, "kernel pointer restriction": 1}

    def fake_read(_path: Path, *, label: str) -> int:
        return readings.get(label, 0)

    monkeypatch.setattr(supervisor_mod, "_read_proc_int", fake_read)
    with pytest.raises(ClosedError, match="kernel message restriction"):
        supervisor_mod.assert_linux_launch_boundary()
    readings["kernel message restriction"] = 1
    supervisor_mod.assert_linux_launch_boundary()  # all hardening present


async def test_launch_boundary_refuses_missing_proc_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The bounded-sysctl reader runs against real paths: outside Linux those
    # files are missing, and the boundary must refuse rather than guess.
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(supervisor_mod.os, "geteuid", lambda: 0)
    with pytest.raises(ClosedError, match="cannot read"):
        supervisor_mod.assert_linux_launch_boundary()


@pytest.mark.skipif(
    sys.platform != "linux",
    reason="real /proc boundary only on Linux",
)
def test_real_launch_boundary_passes_on_hardened_linux() -> None:
    try:
        supervisor_mod.assert_linux_launch_boundary()
    except ClosedError as exc:
        pytest.skip(f"CI host is not within the hardened boundary: {exc}")


# -- child identity ---------------------------------------------------------


def test_child_identity_requires_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(ClosedError, match="Linux /proc"):
        supervisor_mod.linux_child_identity(1)


@pytest.mark.skipif(sys.platform != "linux", reason="/proc stat only on Linux")
class TestLinuxChildIdentity:
    def test_reads_start_identity_of_a_live_child(self) -> None:
        process = subprocess.Popen(["/bin/sleep", "3"])
        try:
            alive, start_id = supervisor_mod.linux_child_identity(process.pid)
        finally:
            process.terminate()
            process.wait()
        assert alive is True
        assert start_id.isdigit()
        assert len(start_id) <= 128

    def test_reports_dead_children_via_oserror(self) -> None:
        with pytest.raises(ClosedError, match="observation failed"):
            supervisor_mod.linux_child_identity(2**31 - 1)


# -- real launch-drop boundary ----------------------------------------------


@pytest.mark.skipif(
    sys.platform == "linux" and os.geteuid() == 0,
    reason="as root on Linux the identity drop is not refusable",
)
async def test_launch_runner_fails_closed_without_root(tmp_path: Path) -> None:
    """On macOS the setuid drop is unenforceable, so the launch fails closed."""
    config = make_config(tmp_path)
    with pytest.raises(ClosedError, match="launch failed"):
        supervisor_mod._launch_runner(config, lambda _pid: (True, "start-1"))


@pytest.mark.skipif(
    sys.platform != "linux" or os.geteuid() != 0,
    reason="real identity drop requires Linux root",
)
async def test_real_launch_pins_child_identity(tmp_path: Path) -> None:
    runner = tmp_path / "runner"
    runner.write_text("#!/bin/sh\nexec sleep 5\n")
    runner.chmod(0o755)
    config = make_config(tmp_path, runner_executable=runner)
    launch = supervisor_mod._launch_runner(config, supervisor_mod.linux_child_identity)
    try:
        alive, start_id = supervisor_mod.linux_child_identity(launch.pid)
        assert alive is True
        assert start_id == launch.start_id
    finally:
        launch.process.terminate()
        launch.process.wait()


# -- supervisor run loop ----------------------------------------------------


async def test_run_returns_child_exit_code_with_heartbeats(tmp_path: Path) -> None:
    events = [("armed", None, {"session_id": "sess-1"})]
    channel = FakeChannel(events)
    process = FakeProcess(poll_results=[None, 7], final_code=7)
    code = await _run_supervisor(tmp_path, channel=channel, process=process)
    assert code == 7
    assert channel.renew_count == 2
    assert channel.nonces == ["nonce-1", "nonce-2"]
    assert process.wait_calls == 0  # the exit was observed by poll, not reap
    assert channel.closed


async def test_heartbeat_payload_is_signed_and_bound_to_child(tmp_path: Path) -> None:
    channel = FakeChannel([("armed", None, {"session_id": "sess-9"})])
    clock = FakeClock()
    await _run_supervisor(
        tmp_path,
        channel=channel,
        process=FakeProcess(poll_results=[None, 0], final_code=0),
        start_id="start-42",
        clock=clock,
    )
    assert channel.heartbeats, "no heartbeat was signed"
    heartbeat = channel.heartbeats[0]
    assert heartbeat["kind"] == "heartbeat"
    assert heartbeat["key_id"] == "supervisor-test"
    payload = heartbeat["payload"]
    assert set(payload) == _HEARTBEAT_KEYS
    assert payload["session_id"] == "sess-9"
    assert payload["challenge"] == channel.nonces[0]
    assert payload["checked_at_utc_ns"] == clock.utc_ns
    assert payload["process_id"] == 4711
    assert payload["process_start_id"] == "start-42"


async def test_renewal_answer_must_extend_the_lease(tmp_path: Path) -> None:
    channel = FakeChannel(
        [("armed", None, {"session_id": "sess-1"})],
        renew_answers=[{"lease_expires_boottime_ns": 10_000_000_000}],
    )
    process = FakeProcess(poll_results=[], final_code=0)
    with pytest.raises(ClosedError, match="bounded future expiry"):
        await _run_supervisor(tmp_path, channel=channel, process=process)
    assert channel.closed


async def test_untrusted_clock_stops_renewal(tmp_path: Path) -> None:
    channel = FakeChannel([("armed", None, {"session_id": "sess-1"})])
    process = FakeProcess(poll_results=[], final_code=0)
    with pytest.raises(ClosedError, match="trusted time"):
        await _run_supervisor(
            tmp_path,
            channel=channel,
            process=process,
            clock=FakeClock(trusted=False),
        )


async def test_dead_child_ends_renewal_and_returns_its_code(tmp_path: Path) -> None:
    channel = FakeChannel([("armed", None, {"session_id": "sess-1"})])
    process = FakeProcess(poll_results=[], final_code=5)

    def identity(_pid: int) -> tuple[bool, str]:
        return (False, "start-1")

    code = await _run_supervisor(tmp_path, channel=channel, process=process, identity=identity)
    assert code == 5
    assert channel.renew_count == 0


async def test_pid_reuse_identity_mismatch_closes(tmp_path: Path) -> None:
    channel = FakeChannel([("armed", None, {"session_id": "sess-1"})])
    process = FakeProcess(poll_results=[], final_code=0)
    identities = [(True, "start-99"), (True, "start-changed")]

    def identity(_pid: int) -> tuple[bool, str]:
        return identities.pop(0)

    with pytest.raises(ClosedError, match="supervisor closed before the runner finished"):
        await _run_supervisor(tmp_path, channel=channel, process=process, identity=identity)
    assert channel.renew_count == 1
    assert channel.closed


async def test_ended_control_link_before_armed_closes(tmp_path: Path) -> None:
    channel = FakeChannel([])
    process = FakeProcess(poll_results=[], final_code=0)
    with pytest.raises(ClosedError, match="control link ended before the gateway armed"):
        await _run_supervisor(tmp_path, channel=channel, process=process)


async def test_malformed_armed_session_refuses(tmp_path: Path) -> None:
    channel = FakeChannel([("armed", None, {"session_id": ""})])
    process = FakeProcess(poll_results=[], final_code=0)
    with pytest.raises(ProtocolError, match="session identity"):
        await _run_supervisor(tmp_path, channel=channel, process=process)


async def test_malformed_challenge_answer_closes(tmp_path: Path) -> None:
    channel = FakeChannel(
        [("armed", None, {"session_id": "sess-1"})],
        challenge_answer={"nonce": 12345},
    )
    process = FakeProcess(poll_results=[], final_code=0)
    with pytest.raises(ClosedError, match="supervisor closed"):
        await _run_supervisor(tmp_path, channel=channel, process=process)


async def test_relay_refusal_closes_the_supervisor(tmp_path: Path) -> None:
    channel = FakeChannel(
        [("armed", None, {"session_id": "sess-1"})],
        renew_error=ClosedError("control relay refused a supervisor command"),
    )
    process = FakeProcess(poll_results=[], final_code=0)
    with pytest.raises(ClosedError, match="supervisor closed"):
        await _run_supervisor(tmp_path, channel=channel, process=process)


async def test_launcher_failure_refuses_before_any_link(tmp_path: Path) -> None:
    factory_calls: list[int] = []
    channel = FakeChannel([])
    supervisor = supervisor_mod.SupervisorProcess(
        config=make_config(tmp_path),
        clock=FakeClock(),
        supervisor_private_key=Ed25519PrivateKey.generate(),
        channel_factory=lambda: (factory_calls.append(1), channel)[1],
        child_identity=lambda _pid: (True, "start-1"),
        launcher=lambda _config, _identity: (_ for _ in ()).throw(ClosedError("no launcher")),
    )
    # The boundary check is a dedicated seam tested elsewhere; here the
    # launcher's own refusal must precede any channel creation.
    original_boundary = supervisor_mod.assert_linux_launch_boundary
    supervisor_mod.assert_linux_launch_boundary = lambda: None
    try:
        with pytest.raises(ClosedError, match="no launcher"):
            await supervisor.run()
    finally:
        supervisor_mod.assert_linux_launch_boundary = original_boundary
    assert factory_calls == []
    assert not channel.closed


async def test_non_armed_events_are_skipped_until_armed(tmp_path: Path) -> None:
    events = [
        ("heartbeat-accepted", None, {}),
        ("armed", "c2ln", {"session_id": "sess-2"}),
    ]
    channel = FakeChannel(events)
    code = await _run_supervisor(
        tmp_path,
        channel=channel,
        process=FakeProcess(poll_results=[0], final_code=0),
    )
    assert code == 0
    assert channel.heartbeats
    assert channel.heartbeats[0]["payload"]["session_id"] == "sess-2"
