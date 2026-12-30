"""Exact signed-object schemas and pure evidence checks for the verifier.

Every watchdog signature is a canonical JSON envelope with the exact keys
``kind``, ``key_id``, ``payload``, ``signature``. This module holds the
per-kind payload key sets and the pure time/binding checks so the verifier
(operating tool side) refuses stale, mismatched, duplicated, or reordered
evidence without holding any provider credential. The checks mirror the
gateway's own validation in ``state.py``; deviations here are refusal-only:
no local state transition is trusted without an attested snapshot source.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Final

from .errors import ProtocolError
from .schema import parse_canonical_json, require_exact_keys

_SIGNING_DOMAIN: Final[str] = "foundry-watchdog/"
_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")
_IDENTIFIER: Final = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
MAX_CLOCK_UNCERTAINTY_NS: Final[int] = 2_000_000_000
MAX_RECEIPT_AGE_NS: Final[int] = 5 * 1_000_000_000
HTTP_OK: Final[int] = 200

ENVELOPE_KEYS: Final[frozenset[str]] = frozenset({"kind", "key_id", "payload", "signature"})

# -- signed-object payload schemas (exact key sets, no extras) ----------------

VERIFIER_SIGNED_KINDS: Final[dict[str, frozenset[str]]] = {
    "pre-dispatch-receipt": frozenset(
        {
            "session_id",
            "case_id",
            "dispatch_sha256",
            "config_sha256",
            "snapshot_sha256",
            "prior_state_sha256",
            "snapshot_observed_utc_ns",
            "snapshot_uncertainty_ns",
            "input_upper_bound_tokens",
            "cost_ceiling_microusd",
            "cost_proof_sha256",
            "issued_utc_ns",
            "expires_utc_ns",
        }
    ),
    "settlement": frozenset(
        {
            "session_id",
            "case_id",
            "dispatch_sha256",
            "response_witness_sha256",
            "post_snapshot_sha256",
            "post_state_sha256",
            "accounts_sha256",
            "process_id",
            "issued_utc_ns",
        }
    ),
    "origin-probe-proof": frozenset(
        {
            "session_id",
            "phase",
            "gateway_attestation_sha256",
            "request_id",
            "probe_marker_sha256",
            "authorization_sha256",
            "diagnostic_calibration_sha256",
            "response_code_details",
            "upstream_request_attempt_count",
            "app_log_absent",
            "app_logs_complete",
            "diagnostics_sha256",
            "arm_state_sha256",
            "diagnostics_observed_utc_ns",
            "arm_observed_utc_ns",
            "ingress_started_utc_ns",
            "ingress_uncertainty_ns",
            "issued_utc_ns",
        }
    ),
    "restart-start-proof": frozenset(
        {
            "session_id",
            "restart_marker_sha256",
            "restart_target_sha256",
            "initiation_nonce",
            "operation_started_utc_ns",
            "operation_uncertainty_ns",
            "evidence_sha256",
            "issued_utc_ns",
        }
    ),
}

GATEWAY_SIGNED_KINDS: Final[dict[str, frozenset[str]]] = {
    "preparation-notice": frozenset(
        {
            "session_id",
            "case_id",
            "order",
            "dispatch_sha256",
            "prepared_utc_ns",
            "prepared_uncertainty_ns",
        }
    ),
    "response-witness": frozenset(
        {
            "session_id",
            "case_id",
            "dispatch_sha256",
            "response_sha256",
            "issued_utc_ns",
            "status_code",
            "completed",
            "clean_eof",
            "input_tokens",
            "output_tokens",
            "total_tokens",
        }
    ),
    "pre-deny-health": frozenset(
        {
            "session_id",
            "origin_host",
            "status_code",
            "tls_valid",
            "request_id",
            "challenge",
            "issued_utc_ns",
        }
    ),
    "origin-probe-attestation": frozenset(
        {
            "session_id",
            "phase",
            "origin_host",
            "status_code",
            "tls_valid",
            "request_id",
            "probe_marker_sha256",
            "probe_started_utc_ns",
            "probe_uncertainty_ns",
            "response_observed_utc_ns",
            "response_uncertainty_ns",
            "response_sha256",
            "issued_utc_ns",
        }
    ),
}

OPERATOR_SIGNED_KINDS: Final[dict[str, frozenset[str]]] = {
    "deny-authorization": frozenset(
        {"session_id", "close_sha256", "deny_config_sha256", "issued_utc_ns"}
    ),
    "restart-authorization": frozenset(
        {
            "session_id",
            "target_config_sha256",
            "restart_target_sha256",
            "pre_probe_proof_sha256",
            "process_before",
            "accounts_sha256",
            "issued_utc_ns",
            "expires_utc_ns",
        }
    ),
    "restart-attestation": frozenset(
        {
            "session_id",
            "process_before",
            "process_after",
            "restart_marker_sha256",
            "pre_probe_proof_sha256",
            "target_config_sha256",
            "restart_target_sha256",
            "start_proof_sha256",
            "ready",
            "sole_worker",
            "accounts_sha256",
            "issued_utc_ns",
        }
    ),
}

ALL_SIGNED_KINDS: Final[dict[str, frozenset[str]]] = {
    **VERIFIER_SIGNED_KINDS,
    **GATEWAY_SIGNED_KINDS,
    **OPERATOR_SIGNED_KINDS,
}


def signed_bytes_sha256(encoded: bytes) -> str:
    """Canonical digest helper used for witness/proof cross-bindings."""
    return hashlib.sha256(encoded).hexdigest()


def decode_signed_object(encoded: bytes, *, kind: str) -> dict[str, object]:
    """Parse one envelope; kind must match, keys must be exact."""
    if kind not in ALL_SIGNED_KINDS:
        raise ProtocolError("unknown signed-object kind")
    envelope = require_exact_keys(
        parse_canonical_json(encoded), set(ENVELOPE_KEYS), label="signed envelope"
    )
    if envelope["kind"] != kind:
        raise ProtocolError(f"signed object kind is not {kind}")
    payload = envelope["payload"]
    if not isinstance(payload, dict):
        raise ProtocolError("signed payload must be an object")
    return payload


@dataclass(frozen=True, slots=True)
class SnapshotEvidence:
    """What an attested SnapshotSource observed for a pre/post snapshot."""

    snapshot_sha256: str
    observed_utc_ns: int
    uncertainty_ns: int
    process_id: str
    accounts_sha256: str
    state_sha256: str
    config_sha256: str
    pricing_sha256: str
    sole_app_writer: bool
    no_external_revision: bool
    pending_reservations: int
    inflight_ownership: int
    reconciliation_quiescent: bool
    reconciliation_overrides: int
    reaper_quiescent: bool
    reaper_overrides: int
    outside_rollover_window: bool

    def carries_pinned_identities(self, *, config_sha256: str, pricing_sha256: str) -> bool:
        return self.config_sha256 == config_sha256 and self.pricing_sha256 == pricing_sha256


def validate_snapshot_evidence(
    evidence: SnapshotEvidence,
    *,
    expected_config_sha256: str | None = None,
    expected_pricing_sha256: str | None = None,
) -> None:
    """Refuse any drift between observed snapshot predicates and the packet.

    Pure check: the snapshot must be taken by the sole app writer with no
    competing revision, no pending reservations or inflight ownership, no
    reconciliation or reaper work in flight and no overrides, and must lie
    outside any credit-cycle rollover window. Identifiers must be bounded;
    the resolved digests must be exact lowercase sha256 hex.
    """
    if not _SHA256.fullmatch(evidence.snapshot_sha256):
        raise ProtocolError("snapshot digest is not a sha256 hex string")
    if not _SHA256.fullmatch(evidence.state_sha256):
        raise ProtocolError("snapshot state digest is not a sha256 hex string")
    if not _SHA256.fullmatch(evidence.accounts_sha256):
        raise ProtocolError("snapshot accounts digest is not a sha256 hex string")
    if not _IDENTIFIER.fullmatch(evidence.process_id):
        raise ProtocolError("snapshot process identity is not a bounded identifier")
    if not 0 <= evidence.uncertainty_ns <= MAX_CLOCK_UNCERTAINTY_NS:
        raise ProtocolError("snapshot uncertainty is outside the approved bound")
    if not evidence.observed_utc_ns >= 0 and evidence.uncertainty_ns >= 0:
        raise ProtocolError("snapshot observed time is not a bounded timestamp")
    if (
        not evidence.sole_app_writer
        or not evidence.no_external_revision
        or evidence.pending_reservations != 0
        or evidence.inflight_ownership != 0
        or not evidence.reconciliation_quiescent
        or evidence.reconciliation_overrides != 0
        or not evidence.reaper_quiescent
        or evidence.reaper_overrides != 0
        or not evidence.outside_rollover_window
    ):
        raise ProtocolError("snapshot source predicates are not satisfied")
    if expected_config_sha256 is not None and evidence.config_sha256 != expected_config_sha256:
        raise ProtocolError("snapshot config identity drifted from the pinned value")
    if expected_pricing_sha256 is not None and evidence.pricing_sha256 != expected_pricing_sha256:
        raise ProtocolError("snapshot pricing identity drifted from the pinned value")


def validate_preparation_notice(  # noqa: PLR0913 -- one binding per parameter
    payload: dict[str, object],
    *,
    session_id: str,
    order: int,
    dispatch_sha256: str,
    now_utc_ns: int,
    now_uncertainty_ns: int,
) -> str:
    """Validate a fresh, session-and-order-bound preparation notice.

    Returns the notice's ``case_id`` for the subsequent receipt binding.
    Time checks mirror the gateway: the prepared timestamp must predate the
    verifier's current uncertainty-adjusted time by no more than the receipt
    age bound.
    """
    require_exact_keys(
        payload, set(GATEWAY_SIGNED_KINDS["preparation-notice"]), label="preparation notice"
    )
    case_id = payload.get("case_id")
    prepared = _bounded_int(payload.get("prepared_utc_ns"), "prepared time")
    uncertainty = _bounded_int(payload.get("prepared_uncertainty_ns"), "prepared uncertainty")
    if (
        _bounded_int(payload.get("order"), "notice order", minimum=0) != order
        or not isinstance(case_id, str)
        or not _IDENTIFIER.fullmatch(case_id)
        or not _sha256(payload.get("dispatch_sha256"))
        or payload.get("dispatch_sha256") != dispatch_sha256
        or not isinstance(payload.get("session_id"), str)
        or payload.get("session_id") != session_id
        or now_utc_ns + now_uncertainty_ns < prepared + uncertainty
        or now_utc_ns + now_uncertainty_ns - (prepared - uncertainty) > MAX_RECEIPT_AGE_NS
    ):
        raise ProtocolError("preparation notice is stale, mismatched, or out of order")
    return case_id


def validate_response_witness(  # noqa: PLR0913 -- one binding per parameter
    payload: dict[str, object],
    *,
    session_id: str,
    case_id: str,
    dispatch_sha256: str,
    now_utc_ns: int,
    now_uncertainty_ns: int,
) -> tuple[int, int, int]:
    """Validate gateway response evidence before the settlement one-use sign.

    Requires HTTP 200, ``(completed, clean_eof) is True``, and exact terminal
    accounting: ``total_tokens == input_tokens + output_tokens`` within the
    bounded usage envelope.
    """
    require_exact_keys(
        payload, set(GATEWAY_SIGNED_KINDS["response-witness"]), label="response witness"
    )
    issued = _bounded_int(payload.get("issued_utc_ns"), "witness issued time")
    status_code = _bounded_int(payload.get("status_code"), "status code", minimum=100, maximum=599)
    input_tokens = _bounded_int(
        payload.get("input_tokens"), "input tokens", minimum=0, maximum=1_000_000_000
    )
    output_tokens = _bounded_int(
        payload.get("output_tokens"), "output tokens", minimum=0, maximum=1_000_000_000
    )
    total_tokens = _bounded_int(
        payload.get("total_tokens"), "total tokens", minimum=0, maximum=2_000_000_000
    )
    if (
        payload.get("session_id") != session_id
        or not isinstance(payload.get("case_id"), str)
        or payload.get("case_id") != case_id
        or not _sha256(payload.get("dispatch_sha256"))
        or payload.get("dispatch_sha256") != dispatch_sha256
        or not _sha256(payload.get("response_sha256"))
        or status_code != HTTP_OK
        or payload.get("completed") is not True
        or payload.get("clean_eof") is not True
        or total_tokens != input_tokens + output_tokens
        or issued > now_utc_ns + now_uncertainty_ns
        or now_utc_ns + now_uncertainty_ns - issued > MAX_RECEIPT_AGE_NS
    ):
        raise ProtocolError("response witness does not prove a successful case")
    return input_tokens, output_tokens, total_tokens


def validate_pre_deny_health(  # noqa: PLR0913 -- one binding per parameter
    payload: dict[str, object],
    *,
    session_id: str,
    origin_host: str,
    challenge: str,
    now_utc_ns: int,
    now_uncertainty_ns: int,
) -> None:
    """Validate the packet-bound, successful pre-DENY health attestation."""
    require_exact_keys(
        payload, set(GATEWAY_SIGNED_KINDS["pre-deny-health"]), label="pre-DENY health"
    )
    issued = _bounded_int(payload.get("issued_utc_ns"), "health issue time")
    request_id = payload.get("request_id")
    status_code = _bounded_int(payload.get("status_code"), "status code", minimum=100, maximum=599)
    if (
        payload.get("session_id") != session_id
        or not isinstance(payload.get("origin_host"), str)
        or payload.get("origin_host") != origin_host
        or status_code != HTTP_OK
        or payload.get("tls_valid") is not True
        or not isinstance(request_id, str)
        or not _IDENTIFIER.fullmatch(request_id)
        or not isinstance(payload.get("challenge"), str)
        or payload.get("challenge") != challenge
        or issued > now_utc_ns + now_uncertainty_ns
        or now_utc_ns + now_uncertainty_ns - issued > MAX_RECEIPT_AGE_NS
    ):
        raise ProtocolError("pre-DENY health attestation is invalid")


def validate_receipt_payload(payload: dict[str, object], *, session_id: str, case_id: str) -> None:
    """Validate the verifier's own outgoing receipt before signing it once."""
    require_exact_keys(
        payload, set(VERIFIER_SIGNED_KINDS["pre-dispatch-receipt"]), label="pre-dispatch receipt"
    )
    observed = _bounded_int(payload.get("snapshot_observed_utc_ns"), "snapshot time", minimum=1)
    uncertainty = _bounded_int(payload.get("snapshot_uncertainty_ns"), "snapshot uncertainty")
    issued = _bounded_int(payload.get("issued_utc_ns"), "issued time", minimum=1)
    expires = _bounded_int(payload.get("expires_utc_ns"), "expiry", minimum=1)
    if (
        payload.get("session_id") != session_id
        or not isinstance(payload.get("case_id"), str)
        or payload.get("case_id") != case_id
        or not _sha256(payload.get("dispatch_sha256"))
        or not _sha256(payload.get("config_sha256"))
        or not _sha256(payload.get("snapshot_sha256"))
        or not _sha256(payload.get("prior_state_sha256"))
        or not _sha256(payload.get("cost_proof_sha256"))
        or _bounded_int(payload.get("input_upper_bound_tokens"), "input bound", minimum=1) <= 1
        or _bounded_int(payload.get("cost_ceiling_microusd"), "cost ceiling", minimum=1) <= 1
        or not 0 <= uncertainty <= MAX_CLOCK_UNCERTAINTY_NS
        or observed > issued
        or issued > expires
    ):
        raise ProtocolError("prepared receipt payload is not internally consistent")


def validate_settlement_payload(
    payload: dict[str, object], *, session_id: str, case_id: str
) -> None:
    """Validate the verifier's own outgoing settlement before signing it once."""
    require_exact_keys(payload, set(VERIFIER_SIGNED_KINDS["settlement"]), label="settlement")
    if (
        payload.get("session_id") != session_id
        or not isinstance(payload.get("case_id"), str)
        or payload.get("case_id") != case_id
        or not _sha256(payload.get("dispatch_sha256"))
        or not _sha256(payload.get("response_witness_sha256"))
        or not _sha256(payload.get("post_snapshot_sha256"))
        or not _sha256(payload.get("post_state_sha256"))
        or not _sha256(payload.get("accounts_sha256"))
        or not _IDENTIFIER.fullmatch(str(payload.get("process_id")))
        or _bounded_int(payload.get("issued_utc_ns"), "issued time", minimum=1) <= 0
    ):
        raise ProtocolError("prepared settlement payload is not internally consistent")


def _sha256(value: object) -> bool:
    return isinstance(value, str) and bool(_SHA256.fullmatch(value))


def _bounded_int(value: object, label: str, *, minimum: int = 0, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ProtocolError(f"{label} is not a bounded integer")
    if maximum is not None and value > maximum:
        raise ProtocolError(f"{label} exceeds the approved maximum")
    return value
