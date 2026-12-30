"""Operator-process wiring: config loading, relay framing, and status access."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/quality"))

from ingress_watchdog.config import (
    ConfigError,
    ControlConfig,
    ProxyConfig,
    SupervisorConfig,
    config_file_digest,
    require_owner_only,
)
from ingress_watchdog.errors import AuthorizationError, ProtocolError
from ingress_watchdog.relay import (
    HELLO_KIND,
    PULSE_KIND,
    RelayClient,
    RelayServer,
    b64_decode_object,
    b64_object,
    peer_credentials,
)
from ingress_watchdog.schema import canonical_json

RESULT_KIND = "result"
CURRENT_UID = os.getuid()


def write_config(tmp_path: Path, name: str, value: object, *, mode: int = 0o600) -> Path:
    path = tmp_path / name
    encoded = (
        json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        if isinstance(value, (dict, list))
        else str(value).encode()
    )
    path.write_bytes(encoded)
    path.chmod(mode)
    return path


def stub_tls_files(tmp_path: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for name in (
        "ingress_certificate_file",
        "ingress_private_key_file",
        "client_ca_file",
        "origin_ca_file",
        "gateway_private_key_file",
    ):
        files[name] = write_config(tmp_path, f"{name}.stub", "material")
    return files


def proxy_config(files: dict[str, Path]) -> dict[str, object]:
    return {
        "control_socket_path": "/tmp/foundry-watchdog-proxy-test.sock",
        "ingress_host": "127.0.0.1",
        "ingress_port": 8443,
        "ingress_certificate_file": str(files["ingress_certificate_file"]),
        "ingress_private_key_file": str(files["ingress_private_key_file"]),
        "client_ca_file": str(files["client_ca_file"]),
        "verifier_fingerprint_sha256": "a" * 64,
        "origin_ca_file": str(files["origin_ca_file"]),
        "origin_certificate_fingerprint_sha256": "b" * 64,
        "gateway_key_id": "gateway",
        "gateway_private_key_file": str(files["gateway_private_key_file"]),
        "expiry_sample_interval_ms": 250,
    }


def supervisor_config(tmp_path: Path, files: dict[str, Path]) -> dict[str, object]:
    runner = write_config(tmp_path, "runner.stag", "binary")
    return {
        "control_host": "gateway-host",
        "control_port": 9443,
        "control_ca_file": str(files["client_ca_file"]),
        "client_certificate_file": str(files["ingress_certificate_file"]),
        "client_private_key_file": str(files["ingress_private_key_file"]),
        "supervisor_key_id": "supervisor",
        "supervisor_private_key_file": str(files["gateway_private_key_file"]),
        "runner_executable": str(runner),
        "runner_arguments": [str(tmp_path / "g1.cfg")],
        "runner_uid": 101,
        "runner_gid": 101,
        "heartbeat_interval_ms": 1_000,
    }


class TestOwnerOnlyConfig:
    def test_rejects_loose_file_mode(self, tmp_path: Path) -> None:
        path = write_config(tmp_path, "loose.cfg", {"kind": "x"}, mode=0o644)
        with pytest.raises(ConfigError, match="owner-only"):
            require_owner_only(path, label="config")

    def test_rejects_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(OSError):
            require_owner_only(tmp_path / "absent.cfg", label="config")

    def test_accepts_owner_only_file_in_safe_directory(self, tmp_path: Path) -> None:
        path = write_config(tmp_path, "safe.cfg", {"kind": "x"})
        require_owner_only(path, label="config")
        assert len(config_file_digest(path)) == 64

    def test_digest_of_unreadable_file(self) -> None:
        with pytest.raises(ConfigError, match="unreadable"):
            config_file_digest(Path("/definitely/not/a/real/file/here.cfg"))


class TestProxyConfig:
    def test_loads_valid_configuration(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        path = write_config(tmp_path, "proxy.cfg", proxy_config(files))
        loaded = ProxyConfig.load(path)
        assert loaded.ingress_port == 8443
        assert loaded.origin_certificate_fingerprint_sha256 == "b" * 64
        assert 0.01 <= loaded.expiry_sample_interval_seconds <= 1.0

    def test_rejects_extra_keys(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        value = proxy_config(files)
        value["surprise"] = 1
        path = write_config(tmp_path, "proxy.cfg", value)
        with pytest.raises(ConfigError, match="surprise"):
            ProxyConfig.load(path)

    def test_rejects_missing_keys(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        value = proxy_config(files)
        del value["gateway_key_id"]
        path = write_config(tmp_path, "proxy.cfg", value)
        with pytest.raises(ConfigError, match="missing"):
            ProxyConfig.load(path)

    def test_rejects_loose_mode(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        path = write_config(tmp_path, "proxy.cfg", proxy_config(files), mode=0o644)
        with pytest.raises(ConfigError, match="owner-only"):
            ProxyConfig.load(path)

    def test_rejects_relative_tls_path(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        value = proxy_config(files)
        value["origin_ca_file"] = "relative/ca.pem"
        path = write_config(tmp_path, "proxy.cfg", value)
        with pytest.raises(ConfigError, match="absolute"):
            ProxyConfig.load(path)

    def test_rejects_bad_fingerprints(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        value = proxy_config(files)
        value["verifier_fingerprint_sha256"] = "zz" * 32
        path = write_config(tmp_path, "proxy.cfg", value)
        with pytest.raises(ConfigError, match="fingerprint"):
            ProxyConfig.load(path)


class TestControlConfig:
    def control_config(
        self, tmp_path: Path, files: dict[str, Path], pins: list[dict[str, str]]
    ) -> dict[str, object]:
        return {
            "control_socket_path": "/tmp/foundry-watchdog-proxy-test.sock",
            "proxy_uids": [0, CURRENT_UID],
            "listen_host": "127.0.0.1",
            "listen_port": 9443,
            "ingress_certificate_file": str(files["ingress_certificate_file"]),
            "ingress_private_key_file": str(files["ingress_private_key_file"]),
            "client_ca_file": str(files["client_ca_file"]),
            "role_fingerprints_sha256": pins,
            "event_sink_file": str(write_config(tmp_path, "events.jsonl", "")),
        }

    def all_pins(self) -> list[dict[str, str]]:
        return [
            {"role": "verifier", "fingerprint_sha256": "a" * 64},
            {"role": "_supervisor", "fingerprint_sha256": "b" * 64},
            {"role": "operator", "fingerprint_sha256": "c" * 64},
            {"role": "runner", "fingerprint_sha256": "d" * 64},
        ]

    def test_loads_valid_configuration(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        path = write_config(
            tmp_path, "control.cfg", self.control_config(tmp_path, files, self.all_pins())
        )
        loaded = ControlConfig.load(path)
        assert loaded.proxy_uids == (0, CURRENT_UID)
        assert {role for role, _ in loaded.role_fingerprints_sha256} == {
            "_supervisor",
            "verifier",
            "operator",
            "runner",
        }

    def test_requires_every_external_role_pin(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        value = self.control_config(
            tmp_path, files, [{"role": "verifier", "fingerprint_sha256": "a" * 64}]
        )
        path = write_config(tmp_path, "control.cfg", value)
        with pytest.raises(ConfigError, match="every external role"):
            ControlConfig.load(path)

    def test_rejects_unknown_role(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        pins = self.all_pins()
        pins[0]["role"] = "surprise"
        value = self.control_config(tmp_path, files, pins)
        path = write_config(tmp_path, "control.cfg", value)
        with pytest.raises(ConfigError, match="recognized external sender"):
            ControlConfig.load(path)

    def test_rejects_wrong_pin_keys(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        pins = [{"role": "verifier", "digest": "a" * 64}]
        value = self.control_config(tmp_path, files, pins)
        path = write_config(tmp_path, "control.cfg", value)
        with pytest.raises(ConfigError, match="exactly role and fingerprint"):
            ControlConfig.load(path)


class TestSupervisorConfig:
    def test_loads_valid_configuration(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        path = write_config(tmp_path, "supervisor.cfg", supervisor_config(tmp_path, files))
        loaded = SupervisorConfig.load(path)
        assert loaded.heartbeat_interval_seconds == 1.0
        assert loaded.runner_arguments == [str(tmp_path / "g1.cfg")]

    def test_rejects_non_ascii_arguments(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        value = supervisor_config(tmp_path, files)
        value["runner_arguments"] = [str(tmp_path / "g1.cfg"), "\u00e9x"]
        path = write_config(tmp_path, "supervisor.cfg", value)
        with pytest.raises(ConfigError, match="ASCII"):
            SupervisorConfig.load(path)

    def test_rejects_oversized_arguments(self, tmp_path: Path) -> None:
        files = stub_tls_files(tmp_path)
        value = supervisor_config(tmp_path, files)
        value["runner_arguments"] = ["x"] * 40
        path = write_config(tmp_path, "supervisor.cfg", value)
        with pytest.raises(ConfigError, match="count exceeds"):
            SupervisorConfig.load(path)


class TestRelayFraming:
    async def _pair(self) -> tuple[RelayClient, RelayServer]:
        pair = socket.socketpair()
        reader_a, writer_a = await asyncio.open_connection(sock=pair[0])
        reader_b, writer_b = await asyncio.open_connection(sock=pair[1])
        client = RelayClient(reader_a, writer_a, kinds=frozenset({PULSE_KIND}))
        server = RelayServer(reader_b, writer_b, kinds=frozenset({PULSE_KIND, HELLO_KIND}))
        return client, server

    async def test_round_trip_exact_payload(self) -> None:
        client, server = await self._pair()
        payload = {"sequence": 1, "note": "ok"}
        await server.send(kind=PULSE_KIND, payload=payload)
        kind, received = await client.recv()
        assert (kind, received) == (PULSE_KIND, payload)
        hello = {"pid": os.getpid()}
        await client.send(kind=HELLO_KIND, payload=hello)
        kind, received = await server.recv()
        assert (kind, received) == (HELLO_KIND, hello)

    async def test_oversize_frame_refused(self) -> None:
        client, server = await self._pair()
        oversize = b"x" * 300_000
        client._writer.write(len(oversize).to_bytes(4, "big") + oversize)
        with pytest.raises(ProtocolError, match="bounded size"):
            await server.recv()

    async def test_unknown_kind_refused(self) -> None:
        client, server = await self._pair()
        frame = canonical_json({"kind": "surprise", "payload": {}})
        client._writer.write(len(frame).to_bytes(4, "big") + frame)
        with pytest.raises(ProtocolError, match="unknown or unexpected"):
            await server.recv()

    async def test_extra_frame_keys_refused(self) -> None:
        client, server = await self._pair()
        frame = canonical_json({"kind": PULSE_KIND, "payload": {}, "extra": 1})
        client._writer.write(len(frame).to_bytes(4, "big") + frame)
        with pytest.raises(ProtocolError, match="exactly kind and payload"):
            await server.recv()

    async def test_non_object_payload_refused(self) -> None:
        client, server = await self._pair()
        frame = canonical_json({"kind": PULSE_KIND, "payload": [1, 2]})
        client._writer.write(len(frame).to_bytes(4, "big") + frame)
        with pytest.raises(ProtocolError, match="payload must be an object"):
            await server.recv()

    async def test_truncated_frame_refused(self) -> None:
        client, server = await self._pair()
        frame = canonical_json({"kind": PULSE_KIND, "payload": {}})[:-4]
        client._writer.write(len(frame).to_bytes(4, "big") + frame)
        with pytest.raises(ProtocolError, match="not valid JSON"):
            await server.recv()


class TestSignedObjectEmbedding:
    def test_b64_exact_round_trip(self) -> None:
        encoded = b64_object(b"foundry-watchdog/case/v1\0{}")
        assert encoded.isascii()
        assert b64_decode_object(encoded, "case object") == b"foundry-watchdog/case/v1\0{}"

    def test_rejects_empty(self) -> None:
        with pytest.raises(ProtocolError, match="empty"):
            b64_object(b"")

    def test_rejects_bad_value(self) -> None:
        with pytest.raises(ProtocolError, match="base64"):
            b64_decode_object("not base64!", "case object")


class TestPeerCredentials:
    async def test_unix_socketpair_uid_allowlisted(self) -> None:
        pair = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        uid, gid = peer_credentials(pair[1], allowed_uids=frozenset({CURRENT_UID}))
        assert uid == CURRENT_UID and gid == os.getgid()

    async def test_unix_socketpair_uid_denied(self) -> None:
        pair = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        with pytest.raises(AuthorizationError, match="allowlisted"):
            peer_credentials(pair[1], allowed_uids=frozenset({2_147_483_000}))
