"""Opt-in Azure service-tier admission and settlement evidence.

Policies belong to canonical model pools. Normalization creates a copy so a
retry/failover never rewrites the caller's explicit tier or other request fields.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from foundry_router.api.adapters.base import AdapterRejection
from foundry_router.logging import get_logger

AzureServiceTier = Literal["default", "priority"]
_logger = get_logger(__name__)


class ServiceTierError(ValueError):
    """An unpriced service tier must not reach provider egress."""


def model_service_tiers(
    settings: Any, model: str, operation: str = "responses"
) -> tuple[str, ...] | None:
    if operation != "responses":
        return None
    canonical = getattr(settings, "model_aliases", {}).get(model, model)
    pool = getattr(settings, "models", {}).get(canonical)
    allowed = getattr(pool, "azure_service_tiers", None)
    return tuple(allowed) if allowed is not None else None


def service_tier_rejection(
    body: dict[str, Any], allowed: tuple[str, ...] | None
) -> AdapterRejection | None:
    if allowed is None:
        return None
    value = body.get("service_tier", "auto")
    normalized = "default" if value == "auto" else value
    if not isinstance(normalized, str) or normalized not in allowed:
        return AdapterRejection(
            422, "unsupported_service_tier", "Service tier is not priced for this model"
        )
    return None


def normalized_service_tier_body(
    body: dict[str, Any], allowed: tuple[str, ...] | None
) -> dict[str, Any]:
    rejection = service_tier_rejection(body, allowed)
    if rejection is not None:
        raise ServiceTierError(rejection.message)
    out = dict(body)
    if allowed is not None:
        value = out.get("service_tier", "auto")
        out["service_tier"] = "default" if value == "auto" else value
    return out


def tier_evidence_verified(payload: Any, allowed: tuple[str, ...] | None, *, model: str) -> bool:
    if allowed is None:
        return True
    if not isinstance(payload, dict) or "service_tier" not in payload:
        reason = "missing"
    else:
        value = payload["service_tier"]
        if isinstance(value, str) and value in allowed:
            return True
        reason = "unsupported"
    # No provider-controlled tier text, payload or output is logged.
    _logger.warning("service_tier_unverified", model=model, reason=reason)
    return False


def response_tier_verified(response: Any, allowed: tuple[str, ...] | None, *, model: str) -> bool:
    if allowed is None:
        return True
    try:
        payload = json.loads(response.body)
    except (AttributeError, TypeError, ValueError):
        payload = None
    return tier_evidence_verified(payload, allowed, model=model)
