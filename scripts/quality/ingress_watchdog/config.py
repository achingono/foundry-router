"""Strict owner-only configuration loading shared by operator processes.

Configuration files are canonical JSON with exact per-role key sets and no
credential defaults. Files and their directories must not be readable by
other users. No endpoint, resource ID, credential, or model ID has a default.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .errors import WatchdogError

MAX_CONFIG_BYTES = 65_536
MAX_PATH_BYTES = 4_096
UID_MAX = 2**31 - 1
DNS_NAME_MAX_LENGTH = 253
RUNNER_ARGUMENT_MAX_COUNT = 32
# One watchdog packet carries exactly four ordered cases (state.MAX_CASES).
MAX_CASE_COUNT = 4
SHA256_HEX_LENGTH = 64
_PORT_MIN = 1
_PORT_MAX = 65_535
_SHA256 = "0123456789abcdef"


class ConfigError(WatchdogError):
    """A configuration file is missing, unsafe, or not exactly valid."""


def require_owner_only(path: Path, *, label: str) -> None:
    """Refuse configuration outside an operator-owned directory."""
    raw = str(path)
    if not raw.isascii() or len(raw.encode("utf-8")) > MAX_PATH_BYTES:
        raise ConfigError(f"{label} path is unsafe")
    file_stats = path.stat()
    if path.is_symlink():
        raise ConfigError(f"{label} path must not be a symbolic link")
    if file_stats.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ConfigError(f"{label} file must be owner-only")
    parent_stats = path.parent.stat()
    if parent_stats.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ConfigError(f"{label} directory must deny other-user writes")
    if parent_stats.st_uid != os.getuid():
        raise ConfigError(f"{label} directory must be owned by this operator")


def _integer(value: object, label: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ConfigError(f"configuration {label} is out of bounds")
    return value


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.isascii() or not value:
        raise ConfigError(f"configuration {label} must be a nonempty ASCII string")
    return value


def _path(value: object, label: str) -> Path:
    text = _text(value, label)
    candidate = Path(text)
    if not candidate.is_absolute() or len(text.encode("utf-8")) > MAX_PATH_BYTES:
        raise ConfigError(f"configuration {label} must be an absolute bounded path")
    require_owner_only(candidate, label=label)
    return candidate


def _fingerprint(value: object, label: str) -> str:
    digest = _text(value, label)
    if len(digest) != SHA256_HEX_LENGTH or any(character not in _SHA256 for character in digest):
        raise ConfigError(f"configuration {label} must be a hex sha256 fingerprint")
    return digest


def _load_exact_json(path: Path, *, label: str, required_keys: set[str]) -> dict[str, object]:
    require_owner_only(path, label=label)
    try:
        encoded = path.read_bytes()
    except OSError as exc:
        raise ConfigError(f"{label} configuration file is unreadable") from exc
    if len(encoded) > MAX_CONFIG_BYTES:
        raise ConfigError(f"{label} configuration file exceeds the bounded size")
    try:
        parsed = json.loads(encoded.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ConfigError(f"{label} configuration is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise ConfigError(f"{label} configuration must be a JSON object")
    extras = set(parsed) - required_keys
    missing = required_keys - set(parsed)
    if extras or missing:
        raise ConfigError(
            f"{label} configuration keys are not exactly {sorted(required_keys)}"
            + (f"; unexpected: {sorted(extras)}" if extras else "")
            + (f"; missing: {sorted(missing)}" if missing else "")
        )
    return parsed


def config_file_digest(path: Path) -> str:
    """Digest for recording the exact reviewed configuration provenance."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ConfigError("configuration file is unreadable") from exc


@dataclass(frozen=True, slots=True)
class ProxyTlsFiles:
    """TLS material for the ingress listener; paths only, never contents."""

    certificate_file: Path
    private_key_file: Path
    client_ca_file: Path


@dataclass(frozen=True, slots=True)
class ProxyConfig:
    """Proxy process configuration; packet-bound pins arrive at arm time."""

    control_socket_path: str
    ingress_host: str
    ingress_port: int
    tls: ProxyTlsFiles
    verifier_fingerprint_sha256: str
    origin_ca_file: Path
    origin_certificate_fingerprint_sha256: str
    gateway_key_id: str
    gateway_private_key_file: Path
    expiry_sample_interval_seconds: float

    @classmethod
    def load(cls, path: Path) -> ProxyConfig:
        data = _load_exact_json(
            path,
            label="proxy",
            required_keys={
                "control_socket_path",
                "ingress_host",
                "ingress_port",
                "ingress_certificate_file",
                "ingress_private_key_file",
                "client_ca_file",
                "verifier_fingerprint_sha256",
                "origin_ca_file",
                "origin_certificate_fingerprint_sha256",
                "gateway_key_id",
                "gateway_private_key_file",
                "expiry_sample_interval_ms",
            },
        )
        ingress_host = _text(data["ingress_host"], "ingress host")
        if len(ingress_host) > DNS_NAME_MAX_LENGTH or "/" in ingress_host:
            raise ConfigError("ingress host is not a bounded DNS or loopback value")
        return cls(
            control_socket_path=_text(data["control_socket_path"], "control socket path"),
            ingress_host=ingress_host,
            ingress_port=_integer(
                data["ingress_port"], "ingress port", minimum=_PORT_MIN, maximum=_PORT_MAX
            ),
            tls=ProxyTlsFiles(
                certificate_file=_path(
                    data["ingress_certificate_file"], "ingress certificate file"
                ),
                private_key_file=_path(
                    data["ingress_private_key_file"], "ingress private key file"
                ),
                client_ca_file=_path(data["client_ca_file"], "client CA file"),
            ),
            verifier_fingerprint_sha256=_fingerprint(
                data["verifier_fingerprint_sha256"], "verifier fingerprint"
            ),
            origin_ca_file=_path(data["origin_ca_file"], "origin CA file"),
            origin_certificate_fingerprint_sha256=_fingerprint(
                data["origin_certificate_fingerprint_sha256"], "origin certificate fingerprint"
            ),
            gateway_key_id=_text(data["gateway_key_id"], "gateway key ID"),
            gateway_private_key_file=_path(
                data["gateway_private_key_file"], "gateway private key file"
            ),
            expiry_sample_interval_seconds=_integer(
                data["expiry_sample_interval_ms"],
                "expiry sample interval",
                minimum=100,
                maximum=1_000,
            )
            / 1_000,
        )


@dataclass(frozen=True, slots=True)
class ProxyAccountLedgerFiles:
    """Ledger account URLs are packet/operator attested, not free-form config."""

    session_account_url: str
    budget_account_url: str
    registry_account_url: str


@dataclass(frozen=True, slots=True)
class ControlConfig:
    """Control relay configuration; the proxy UID is the only UDS client."""

    control_socket_path: str
    proxy_uids: tuple[int, ...]
    listen_host: str
    listen_port: int
    tls: ProxyTlsFiles
    role_fingerprints_sha256: frozenset[tuple[str, str]]
    event_sink_file: Path | None

    @classmethod
    def load(cls, path: Path) -> ControlConfig:
        data = _load_exact_json(
            path,
            label="control",
            required_keys={
                "control_socket_path",
                "proxy_uids",
                "listen_host",
                "listen_port",
                "ingress_certificate_file",
                "ingress_private_key_file",
                "client_ca_file",
                "role_fingerprints_sha256",
                "event_sink_file",
            },
        )
        raw_uids = data["proxy_uids"]
        if not isinstance(raw_uids, list) or not raw_uids:
            raise ConfigError("proxy UID allowlist must be a nonempty list")
        proxy_uids = tuple(
            sorted({_integer(entry, "proxy uid", minimum=0, maximum=UID_MAX) for entry in raw_uids})
        )
        raw_roles = data["role_fingerprints_sha256"]
        if not isinstance(raw_roles, list):
            raise ConfigError("role fingerprints must be a list")
        pins: set[tuple[str, str]] = set()
        for entry in raw_roles:
            if not isinstance(entry, dict) or set(entry) != {"role", "fingerprint_sha256"}:
                raise ConfigError("each role pin needs exactly role and fingerprint")
            role = _text(entry["role"], "control role")
            if role not in {"_supervisor", "verifier", "operator", "runner"}:
                raise ConfigError("control role is not a recognized external sender")
            pins.add((role, _fingerprint(entry["fingerprint_sha256"], "control pin")))
        if {role for role, _ in pins} != {"_supervisor", "verifier", "operator", "runner"}:
            raise ConfigError("control requires pins for every external role")
        sink_value = data["event_sink_file"]
        event_sink_file: Path | None = None
        if sink_value is not None:
            if not isinstance(sink_value, str):
                raise ConfigError("event sink file must be a path or null")
            require_owner_only(Path(sink_value), label="event sink file")
            event_sink_file = Path(sink_value)
        return cls(
            control_socket_path=_text(data["control_socket_path"], "control socket path"),
            proxy_uids=proxy_uids,
            listen_host=_text(data["listen_host"], "control listen host"),
            listen_port=_integer(
                data["listen_port"], "control listen port", minimum=_PORT_MIN, maximum=_PORT_MAX
            ),
            tls=ProxyTlsFiles(
                certificate_file=_path(
                    data["ingress_certificate_file"], "control certificate file"
                ),
                private_key_file=_path(
                    data["ingress_private_key_file"], "control private key file"
                ),
                client_ca_file=_path(data["client_ca_file"], "control client CA file"),
            ),
            role_fingerprints_sha256=frozenset(pins),
            event_sink_file=event_sink_file,
        )


@dataclass(frozen=True, slots=True)
class SupervisorConfig:
    """Supervisor configuration; child identity is dropped, never inherited."""

    control_host: str
    control_port: int
    control_ca_file: Path
    client_certificate_file: Path
    client_private_key_file: Path
    supervisor_key_id: str
    supervisor_private_key_file: Path
    runner_executable: Path
    runner_arguments: list[str]
    runner_uid: int
    runner_gid: int
    heartbeat_interval_seconds: float

    @classmethod
    def load(cls, path: Path) -> SupervisorConfig:
        data = _load_exact_json(
            path,
            label="supervisor",
            required_keys={
                "control_host",
                "control_port",
                "control_ca_file",
                "client_certificate_file",
                "client_private_key_file",
                "supervisor_key_id",
                "supervisor_private_key_file",
                "runner_executable",
                "runner_arguments",
                "runner_uid",
                "runner_gid",
                "heartbeat_interval_ms",
            },
        )
        raw_arguments = data["runner_arguments"]
        if not isinstance(raw_arguments, list) or not all(
            isinstance(argument, str) and argument.isascii() and "\x00" not in argument
            for argument in raw_arguments
        ):
            raise ConfigError("runner arguments must be bounded ASCII strings")
        if len(raw_arguments) > RUNNER_ARGUMENT_MAX_COUNT:
            raise ConfigError("runner argument count exceeds the bound")
        return cls(
            control_host=_text(data["control_host"], "control host"),
            control_port=_integer(
                data["control_port"], "control port", minimum=_PORT_MIN, maximum=_PORT_MAX
            ),
            control_ca_file=_path(data["control_ca_file"], "control CA file"),
            client_certificate_file=_path(
                data["client_certificate_file"], "client certificate file"
            ),
            client_private_key_file=_path(
                data["client_private_key_file"], "client private key file"
            ),
            supervisor_key_id=_text(data["supervisor_key_id"], "supervisor key ID"),
            supervisor_private_key_file=_path(
                data["supervisor_private_key_file"], "supervisor private key"
            ),
            runner_executable=_path(data["runner_executable"], "runner executable"),
            runner_arguments=raw_arguments,
            runner_uid=_integer(data["runner_uid"], "runner uid", minimum=0, maximum=UID_MAX),
            runner_gid=_integer(data["runner_gid"], "runner gid", minimum=0, maximum=UID_MAX),
            heartbeat_interval_seconds=_integer(
                data["heartbeat_interval_ms"], "heartbeat interval", minimum=1_000, maximum=3_000
            )
            / 1_000,
        )


@dataclass(frozen=True, slots=True)
class VerifierConfig:
    """Verifier tool configuration; consumes notices, never provider traffic."""

    control_host: str
    control_port: int
    control_ca_file: Path
    client_certificate_file: Path
    client_private_key_file: Path
    verifier_key_id: str
    verifier_private_key_file: Path
    config_sha256: str
    pricing_sha256: str
    receipt_limits_file: Path

    @classmethod
    def load(cls, path: Path) -> VerifierConfig:
        data = _load_exact_json(
            path,
            label="verifier",
            required_keys={
                "control_host",
                "control_port",
                "control_ca_file",
                "client_certificate_file",
                "client_private_key_file",
                "verifier_key_id",
                "verifier_private_key_file",
                "config_sha256",
                "pricing_sha256",
                "receipt_limits_file",
            },
        )
        limits_file = _path(data["receipt_limits_file"], "receipt limits file")
        return cls(
            control_host=_text(data["control_host"], "control host"),
            control_port=_integer(
                data["control_port"], "control port", minimum=_PORT_MIN, maximum=_PORT_MAX
            ),
            control_ca_file=_path(data["control_ca_file"], "control CA file"),
            client_certificate_file=_path(
                data["client_certificate_file"], "client certificate file"
            ),
            client_private_key_file=_path(
                data["client_private_key_file"], "client private key file"
            ),
            verifier_key_id=_text(data["verifier_key_id"], "verifier key ID"),
            verifier_private_key_file=_path(
                data["verifier_private_key_file"], "verifier private key"
            ),
            config_sha256=_fingerprint(data["config_sha256"], "config sha256"),
            pricing_sha256=_fingerprint(data["pricing_sha256"], "pricing sha256"),
            receipt_limits_file=limits_file,
        )

    def load_receipt_limits(self) -> dict[str, dict[str, int]]:
        """Load the owner-only per-case economics bound to the packet."""
        data = _load_exact_json(
            self.receipt_limits_file,
            label="receipt limits",
            required_keys=set(),  # exact session case ids; count bounded below
        )
        if not isinstance(data, dict) or not data or len(data) > MAX_CASE_COUNT:
            raise ConfigError("receipt limits must bind one to sixteen cases")
        limits: dict[str, dict[str, int]] = {}
        for case_id, entry in data.items():
            identifier = _text(case_id, "case ID")
            if not isinstance(entry, dict):
                raise ConfigError("each receipt limit must be an object")
            parsed = {
                "input_upper_bound_tokens": _integer(
                    entry.get("input_upper_bound_tokens"),
                    "input upper bound tokens",
                    minimum=1,
                    maximum=1_000_000_000,
                ),
                "cost_ceiling_microusd": _integer(
                    entry.get("cost_ceiling_microusd"),
                    "cost ceiling microusd",
                    minimum=1,
                    maximum=1_000_000_000_000,
                ),
            }
            if len(entry) != len(parsed):
                raise ConfigError("receipt limit entries carry unexpected keys")
            limits[identifier] = parsed
        return limits


@dataclass(frozen=True, slots=True)
class OperatorConfig:
    """Operator tool configuration; one owner-only key per signable role."""

    control_host: str
    control_port: int
    control_ca_file: Path
    client_certificate_file: Path
    client_private_key_file: Path
    reviewer_key_id: str
    reviewer_private_key_file: Path
    budget_authority_key_id: str
    budget_authority_private_key_file: Path
    operator_key_id: str
    operator_private_key_file: Path
    packet_artifact_file: Path
    allocation_artifact_file: Path
    deny_marker_file: Path
    restart_marker_file: Path

    @classmethod
    def load(cls, path: Path) -> OperatorConfig:
        data = _load_exact_json(
            path,
            label="operator",
            required_keys={
                "control_host",
                "control_port",
                "control_ca_file",
                "client_certificate_file",
                "client_private_key_file",
                "reviewer_key_id",
                "reviewer_private_key_file",
                "budget_authority_key_id",
                "budget_authority_private_key_file",
                "operator_key_id",
                "operator_private_key_file",
                "packet_artifact_file",
                "allocation_artifact_file",
                "deny_marker_file",
                "restart_marker_file",
            },
        )
        return cls(
            control_host=_text(data["control_host"], "control host"),
            control_port=_integer(
                data["control_port"], "control port", minimum=_PORT_MIN, maximum=_PORT_MAX
            ),
            control_ca_file=_path(data["control_ca_file"], "control CA file"),
            client_certificate_file=_path(
                data["client_certificate_file"], "client certificate file"
            ),
            client_private_key_file=_path(
                data["client_private_key_file"], "client private key file"
            ),
            reviewer_key_id=_text(data["reviewer_key_id"], "reviewer key ID"),
            reviewer_private_key_file=_path(
                data["reviewer_private_key_file"], "reviewer private key"
            ),
            budget_authority_key_id=_text(
                data["budget_authority_key_id"], "budget authority key ID"
            ),
            budget_authority_private_key_file=_path(
                data["budget_authority_private_key_file"], "budget authority private key"
            ),
            operator_key_id=_text(data["operator_key_id"], "operator key ID"),
            operator_private_key_file=_path(
                data["operator_private_key_file"], "operator private key"
            ),
            packet_artifact_file=_path(data["packet_artifact_file"], "packet artifact file"),
            allocation_artifact_file=_path(
                data["allocation_artifact_file"], "allocation artifact file"
            ),
            deny_marker_file=_path(data["deny_marker_file"], "deny marker file"),
            restart_marker_file=_path(data["restart_marker_file"], "restart marker file"),
        )


@dataclass(frozen=True, slots=True)
class RunnerConfig:
    """G1 runner configuration; client-only TLS identity, no signing keys."""

    ingress_host: str
    ingress_port: int
    ingress_ca_file: Path
    client_certificate_file: Path
    client_private_key_file: Path
    case_bodies_file: Path
    case_timeout_seconds: float

    @classmethod
    def load(cls, path: Path) -> RunnerConfig:
        data = _load_exact_json(
            path,
            label="runner",
            required_keys={
                "ingress_host",
                "ingress_port",
                "ingress_ca_file",
                "client_certificate_file",
                "client_private_key_file",
                "case_bodies_file",
                "case_timeout_ms",
            },
        )
        return cls(
            ingress_host=_text(data["ingress_host"], "ingress host"),
            ingress_port=_integer(
                data["ingress_port"], "ingress port", minimum=_PORT_MIN, maximum=_PORT_MAX
            ),
            ingress_ca_file=_path(data["ingress_ca_file"], "ingress CA file"),
            client_certificate_file=_path(
                data["client_certificate_file"], "client certificate file"
            ),
            client_private_key_file=_path(
                data["client_private_key_file"], "client private key file"
            ),
            case_bodies_file=_path(data["case_bodies_file"], "case bodies file"),
            case_timeout_seconds=_integer(
                data["case_timeout_ms"], "case timeout", minimum=200, maximum=600_000
            )
            / 1_000,
        )

    def load_case_bodies(self) -> list[tuple[str, str, bool, bytes]]:
        """Load the ordered case list as (case_id, model, stream, body) tuples."""
        data = _load_exact_json(
            self.case_bodies_file,
            label="case bodies",
            required_keys={"cases"},
        )
        entries = data["cases"]
        if not isinstance(entries, list) or not entries or len(entries) > MAX_CASE_COUNT:
            raise ConfigError("case list must carry one to sixteen ordered cases")
        cases: list[tuple[str, str, bool, bytes]] = []
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {
                "case_id",
                "model",
                "stream",
                "body_b64",
            }:
                raise ConfigError("each case must bind exactly one id, model, stream, body")
            case_id = _text(entry["case_id"], "case ID")
            model = _text(entry["model"], "model")
            if not isinstance(entry["stream"], bool):
                raise ConfigError("case stream must be a boolean")
            encoded = entry["body_b64"]
            if not isinstance(encoded, str) or not encoded or len(encoded) > 1_048_576 * 2:
                raise ConfigError("case body is missing or oversized")
            try:
                body = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ConfigError("case body is not valid base64") from exc
            cases.append((case_id, model, entry["stream"], body))
        return cases
