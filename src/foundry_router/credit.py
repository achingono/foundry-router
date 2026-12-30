"""Credit estimation, cycle math, and in-memory reservations."""

from __future__ import annotations

import asyncio
import json
import math
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from foundry_router.api.adapters.google_audio_request import (
    audio_output_request,
    validate_audio_output_request,
)
from foundry_router.api.adapters.google_image_request import image_output_request
from foundry_router.credit_groups import (
    CreditStoreError,
    credit_membership,
    metered_credit_groups,
    normalize_reconciliation,
    resolve_credit_group,
)
from foundry_router.currency import accounting_currency
from foundry_router.service_tiers import response_tier_verified

if TYPE_CHECKING:
    from foundry_router.reconciliation.cost_types import CostCeilingBatch

DEFAULT_MAX_OUTPUT_TOKENS = 4096
CHARS_PER_TOKEN_DIVISOR = 3
MIN_SCORE_DENOMINATOR = 0.0001
MAX_TEXT_WALK_DEPTH = 32
MAX_TEXT_WALK_CHARS = 2_000_000
DEFAULT_RESERVATION_MAX_AGE_SECONDS = math.inf


class CreditState(StrEnum):
    """Credit suitability state for a backend candidate."""

    USABLE = "USABLE"
    CONSERVATION = "CONSERVATION"
    PROTECTED = "PROTECTED"
    INSUFFICIENT_CAPACITY = "INSUFFICIENT_CAPACITY"


@dataclass(frozen=True)
class CycleWindow:
    """UTC-aligned cycle boundaries for a backend."""

    current_cycle_start_utc: datetime
    next_reset_utc: datetime
    days_elapsed: int
    days_remaining: int


@dataclass(frozen=True)
class RequestEstimate:
    """Conservative local request estimate."""

    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


@dataclass(frozen=True)
class CreditAssessment:
    """Derived credit posture for candidate selection."""

    state: CreditState
    available_credit_usd: float
    projected_unused_credit_usd: float
    estimated_request_cost_usd: float
    cycle_allowance_usd: float


@dataclass(frozen=True)
class CreditReservePolicy:
    """Bundled reserve knobs to reduce parameter bloat (PLR0913).

    Groups the two settings that jointly define the safety reserve:
    ``max(min_credit_reserve_usd, cycle_allowance_usd * min_credit_reserve_percent/100)``.
    Use this at call sites that currently pass the two fields separately; future
    ``CreditStore`` revisions may accept this object directly to keep signatures
    concise when additional policy flags are added.
    """

    min_credit_reserve_usd: float
    min_credit_reserve_percent: float


@dataclass(frozen=True)
class CreditAssessmentContext:
    """Bundled context for assessment/reservation decisions.

    Combines reserve policy with clock and aging knobs so call sites can pass a
    single object instead of 4+ scalar args. This is the intended direction for
    reducing PLR0913 bloat; the current ``CreditStore`` Protocol retains explicit
    scalar args for backward compatibility. ``InMemoryCreditStore`` and
    ``AzureTableCreditStore`` now expose ``assess_with_context`` /
    ``try_assign_with_context`` that delegate through this object, and new code
    should prefer constructing
    it via ``CreditAssessmentContext.from_settings(settings, now_utc=...)`` when
    available.
    """

    reserve_policy: CreditReservePolicy
    now_utc: datetime | None = None
    reservation_max_age_seconds: float = DEFAULT_RESERVATION_MAX_AGE_SECONDS

    @classmethod
    def from_settings(
        cls,
        settings: Any,
        *,
        now_utc: datetime | None = None,
        reservation_max_age_seconds: float | None = None,
    ) -> CreditAssessmentContext:
        return cls(
            reserve_policy=CreditReservePolicy(
                min_credit_reserve_usd=float(settings.min_credit_reserve_usd),
                min_credit_reserve_percent=float(settings.min_credit_reserve_percent),
            ),
            now_utc=now_utc,
            reservation_max_age_seconds=(
                float(settings.reservation_max_age_seconds)
                if reservation_max_age_seconds is None
                else float(reservation_max_age_seconds)
            ),
        )


@dataclass(frozen=True)
class BackendCreditLiveSnapshot:
    """Live per-backend credit diagnostics for admin and metrics surfaces."""

    state: CreditState
    available_credit_usd: float
    reserved_inflight_usd: float
    estimated_remaining_usd: float
    cycle_allowance_usd: float
    current_cycle_start_utc: datetime
    next_reset_utc: datetime
    active_reservations: int
    oldest_reservation_age_seconds: float | None = None
    debited_usd_total: float = 0.0
    recovered_debit_usd_total: float = 0.0


@runtime_checkable
class CreditStore(Protocol):
    """Abstract credit-store interface for swappable state backends."""

    async def sync_from_settings(self, settings: Any) -> None: ...

    async def assess(
        self,
        backend_id: str,
        estimated_request_cost_usd: float,
        *,
        min_credit_reserve_usd: float,
        min_credit_reserve_percent: float,
        now_utc: datetime | None = None,
        reservation_max_age_seconds: float = DEFAULT_RESERVATION_MAX_AGE_SECONDS,
    ) -> CreditAssessment: ...

    async def try_assign_reservation(
        self,
        request_id: str,
        backend_id: str,
        estimated_request_cost_usd: float,
        *,
        min_credit_reserve_usd: float,
        min_credit_reserve_percent: float,
        now_utc: datetime | None = None,
        reservation_max_age_seconds: float = DEFAULT_RESERVATION_MAX_AGE_SECONDS,
    ) -> bool: ...

    async def finalize_request(
        self,
        request_id: str,
        *,
        backend_id: str | None = None,
        charge_reserved: bool,
        charged_cost_usd: float | None,
    ) -> None: ...

    async def reset(self) -> None: ...

    async def apply_reconciled_remaining(
        self,
        authoritative_remaining_usd: dict[str, float],
        *,
        now_utc: datetime | None = None,
    ) -> int: ...

    async def apply_cost_ceilings(
        self, batch: CostCeilingBatch, *, now_utc: datetime | None = None
    ) -> int: ...

    async def live_snapshot(
        self,
        backend_ids: list[str],
        *,
        min_credit_reserve_usd: float,
        min_credit_reserve_percent: float,
        now_utc: datetime | None = None,
    ) -> dict[str, BackendCreditLiveSnapshot]: ...


@dataclass
class _BackendCreditSnapshot:
    cycle_start_day: int
    cycle_allowance_usd: float
    estimated_remaining_usd: float
    cycle_start_utc: datetime
    reserved_inflight_usd: float = 0.0
    debited_usd_total: float = 0.0
    recovered_debit_usd_total: float = 0.0


@dataclass
class _Reservation:
    request_id: str
    backend_id: str
    estimated_cost_usd: float
    created_at_monotonic: float = field(default_factory=time.monotonic)
    settlement_charge_usd: float | None = None


def calculate_cycle_window(now_utc: datetime, cycle_start_day: int) -> CycleWindow:
    """Calculate cycle boundaries in UTC with month and leap-year handling."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=UTC)
    else:
        now_utc = now_utc.astimezone(UTC)

    if now_utc.day >= cycle_start_day:
        start_year = now_utc.year
        start_month = now_utc.month
    else:
        if now_utc.month == 1:
            start_year = now_utc.year - 1
            start_month = 12
        else:
            start_year = now_utc.year
            start_month = now_utc.month - 1

    start = datetime(start_year, start_month, cycle_start_day, tzinfo=UTC)

    if start_month == 12:
        next_start = datetime(start_year + 1, 1, cycle_start_day, tzinfo=UTC)
    else:
        next_start = datetime(start_year, start_month + 1, cycle_start_day, tzinfo=UTC)

    elapsed_seconds = max(0.0, (now_utc - start).total_seconds())
    days_elapsed = int(elapsed_seconds // 86400)
    days_remaining = max(1, math.ceil((next_start - now_utc).total_seconds() / 86400))
    return CycleWindow(
        current_cycle_start_utc=start,
        next_reset_utc=next_start,
        days_elapsed=days_elapsed,
        days_remaining=days_remaining,
    )


class RequestEstimationError(ValueError):
    """Known request shape/bound failure, independent of configured pricing."""


def estimate_request_cost(
    *,
    model: str,
    operation: str,
    body: dict[str, Any],
    pricing: dict[str, Any],
    settings: Any | None = None,
) -> RequestEstimate | None:
    """Compatibility estimator: every unestimable request fails closed with None."""
    try:
        return estimate_request_cost_checked(
            model=model, operation=operation, body=body, pricing=pricing, settings=settings
        )
    except RequestEstimationError:
        return None


def estimate_request_cost_checked(
    *,
    model: str,
    operation: str,
    body: dict[str, Any],
    pricing: dict[str, Any],
    settings: Any | None = None,
) -> RequestEstimate | None:
    """Keep pricing failures closed; distinguish known invalid Responses inputs."""
    model_pricing = pricing.get(model)
    if model_pricing is None:
        return None

    input_price = float(getattr(model_pricing, "input_per_million", float("nan")))
    output_price = float(getattr(model_pricing, "output_per_million", float("nan")))
    if not _valid_non_negative_finite(input_price) or not _valid_non_negative_finite(output_price):
        return None

    signature_bound = thinking_budget = 0
    pools = getattr(settings, "models", {})
    pool = pools.get(model)
    if (
        settings is not None
        and pool is not None
        and any(
            getattr(settings.backends[name], "provider", "azure_foundry") == "azure_mai"
            for name in pool.backends
        )
    ):
        price = getattr(model_pricing, "image_output_per_image", None)
        if (
            operation != "responses"
            or not image_output_request(body)
            or any(
                getattr(settings.backends[name], "provider", "azure_foundry") != "azure_mai"
                for name in pool.backends
            )
            or not isinstance(price, (int, float))
            or isinstance(price, bool)
            or not _valid_non_negative_finite(price)
            or price <= 0
        ):
            return None
        return RequestEstimate(input_tokens=0, output_tokens=0, estimated_cost_usd=float(price))
    if (
        operation == "responses"
        and settings is not None
        and pool is not None
        and audio_output_request(body)
        and any(
            "audio_output" in settings.backends[name].google_features.features
            for name in pool.backends
        )
    ):
        return _estimate_audio_pool(body, model_pricing, settings, pool)
    if (
        operation == "responses"
        and settings is not None
        and pool is not None
        and image_output_request(body)
        and any(
            "image_output" in settings.backends[name].google_features.features
            for name in pool.backends
        )
    ):
        return _estimate_image_pool(body, model_pricing, settings, pool)
    if (
        settings is not None
        and pool is not None
        and operation == "responses"
        and getattr(pool, "continuation_policy", None) == "bound_history_required"
    ):
        backends = settings.backends
        profiles = [backends[name].google_features for name in pool.backends]
        signature_bound = max(profile.signature_input_token_bound or 0 for profile in profiles)
        thinking_budget = max(profile.native_thinking_budget or 0 for profile in profiles)
        # Only protocol-owned root carriers disappear. Nested schema/argument/result
        # fields remain ordinary billable content. Intake has already validated shapes.
        history = body.get("input")
        if not isinstance(history, list):
            return None
        body = {
            **{key: value for key, value in body.items() if key != "foundry_provider_state"},
            "input": [
                {key: value for key, value in item.items() if key != "foundry_provider_state"}
                if isinstance(item, dict)
                and (item.get("role") == "assistant" or item.get("type") == "function_call")
                else item
                for item in history
            ],
        }
    input_tokens = 0
    output_tokens = 0
    if operation == "responses":
        configured_bound = getattr(settings, "max_request_body_bytes", MAX_TEXT_WALK_CHARS)
        max_chars = max(MAX_TEXT_WALK_CHARS, configured_bound)
        input_tokens = _estimate_response_input(
            body,
            model_pricing,
            force_bytes=bool(signature_bound),
            max_chars=max_chars,
            max_wire_bytes=2 * max_chars if settings is not None else MAX_TEXT_WALK_CHARS,
        )
        if input_tokens < 0:
            raise RequestEstimationError(
                "Request input exceeds supported cost-estimation size, depth or shape bounds"
            )
        instructions = body.get("instructions")
        if isinstance(instructions, str):
            instruction_tokens = (
                len(instructions.encode())
                if signature_bound or _feature_estimate_required(body, model_pricing)
                else _chars_to_tokens(instructions)
            )
            if instruction_tokens < 0:
                return None
            input_tokens += instruction_tokens
        # Conservative per-message framing overhead for translated history.
        history_input = body.get("input")
        if isinstance(history_input, list):
            input_tokens += 4 * len(history_input)
        if input_tokens < 0:
            return None
        output_tokens = _estimate_max_output_tokens(body)
    elif operation == "embeddings":
        input_tokens = _estimate_embeddings_tokens(body.get("input"))
    else:
        return None

    input_tokens += signature_bound
    output_tokens += thinking_budget
    estimated_cost = ((input_tokens * input_price) + (output_tokens * output_price)) / 1_000_000
    if not _valid_non_negative_finite(estimated_cost):
        return None
    return RequestEstimate(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=estimated_cost,
    )


def _estimate_max_output_tokens(body: dict[str, Any]) -> int:
    value = body.get("max_output_tokens")
    if value is None:
        return DEFAULT_MAX_OUTPUT_TOKENS
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RequestEstimationError("max_output_tokens must be a non-negative integer")
    return int(value)


def _estimate_image_pool(
    body: dict[str, Any], model_pricing: Any, settings: Any, pool: Any
) -> RequestEstimate | None:
    profiles = [settings.backends[name].google_features for name in pool.backends]
    if not profiles or any("image_output" not in p.features for p in profiles):
        return None
    bounds = {p.generated_output_tokens_bound for p in profiles}
    ceilings = {p.image_output_price_ceiling_usd for p in profiles}
    if len(bounds) != 1 or len(ceilings) != 1:
        return None
    bound = profiles[0].generated_output_tokens_bound
    ceiling = profiles[0].image_output_price_ceiling_usd
    price = getattr(model_pricing, "image_output_per_image", None)
    if bound is None or ceiling is None or price != ceiling:
        return None
    return estimate_generated_image_request(
        body=body,
        model_pricing=model_pricing,
        total_output_tokens=bound,
        image_price_ceiling_usd=ceiling,
    )


def _estimate_audio_pool(
    body: dict[str, Any], model_pricing: Any, settings: Any, pool: Any
) -> RequestEstimate | None:
    profiles = [settings.backends[name].google_features for name in pool.backends]
    if not profiles or any(p != profiles[0] or "audio_output" not in p.features for p in profiles):
        return None
    profile = profiles[0]
    try:
        validate_audio_output_request(body, profile)
    except ValueError:
        return None
    price = getattr(model_pricing, "audio_output_per_second", None)
    if (
        not isinstance(price, (int, float))
        or isinstance(price, bool)
        or not _valid_non_negative_finite(price)
        or price != profile.audio_output_price_ceiling_usd_per_second
    ):
        return None
    inputs = len(body["input"].encode()) + len(body.get("instructions", "").encode()) + 64
    outputs = profile.generated_output_tokens_bound
    input_price = getattr(model_pricing, "input_per_million", None)
    output_price = getattr(model_pricing, "output_per_million", None)
    if (
        outputs is None
        or not isinstance(input_price, (int, float))
        or isinstance(input_price, bool)
        or not isinstance(output_price, (int, float))
        or isinstance(output_price, bool)
        or not _valid_non_negative_finite(input_price)
        or not _valid_non_negative_finite(output_price)
    ):
        return None
    cost = ((inputs * input_price) + (outputs * output_price)) / 1000000 + 10 * price
    if not _valid_non_negative_finite(cost):
        return None
    return RequestEstimate(inputs, outputs, cost)


def estimate_generated_image_request(
    *,
    body: dict[str, Any],
    model_pricing: Any,
    total_output_tokens: int,
    image_price_ceiling_usd: float,
) -> RequestEstimate | None:
    """Full conservative image reserve; multimodal usage must not reduce this cost.

    This helper owns no enablement or provider conversion. Call only after exact
    output profile and pricing/quota validation. Auto text-only output still reserves
    one possible image; every billable outcome retains this entire estimate.
    """
    if (
        type(total_output_tokens) is not int
        or not 2048 <= total_output_tokens <= 32768
        or type(image_price_ceiling_usd) not in (int, float)
        or not _valid_non_negative_finite(image_price_ceiling_usd)
    ):
        return None
    if (
        type(body.get("max_output_tokens", total_output_tokens)) is not int
        or body.get("max_output_tokens", total_output_tokens) != total_output_tokens
    ):
        return None
    input_price = getattr(model_pricing, "input_per_million", None)
    output_price = getattr(model_pricing, "output_per_million", None)
    if (
        not isinstance(input_price, (int, float))
        or isinstance(input_price, bool)
        or not isinstance(output_price, (int, float))
        or isinstance(output_price, bool)
        or not _valid_non_negative_finite(input_price)
        or not _valid_non_negative_finite(output_price)
    ):
        return None
    input_tokens = _estimate_response_input(body, model_pricing, force_bytes=True)
    if input_tokens < 0:
        return None
    instructions = body.get("instructions")
    if instructions is not None:
        if not isinstance(instructions, str):
            return None
        input_tokens += len(instructions.encode())
    if input_tokens < 0:
        return None
    cost = ((input_tokens * input_price) + (total_output_tokens * output_price)) / 1000000
    cost += image_price_ceiling_usd
    if not _valid_non_negative_finite(cost):
        return None
    return RequestEstimate(input_tokens, total_output_tokens, cost)


def generated_image_billable_cost(estimate: RequestEstimate) -> float:
    """Return the full typed reserve for every billable generated-image outcome."""
    return estimate.estimated_cost_usd


def _estimate_response_input(
    body: dict[str, Any],
    model_pricing: Any,
    *,
    force_bytes: bool = False,
    max_chars: int = MAX_TEXT_WALK_CHARS,
    max_wire_bytes: int = MAX_TEXT_WALK_CHARS,
) -> int:
    value = body.get("input")
    media_tokens = 0
    if isinstance(value, list):
        # Media is metered from a server-owned profile bound, never encoded characters.
        copied: list[Any] = []
        for item in value:
            if not isinstance(item, dict) or not isinstance(item.get("content"), list):
                copied.append(item)
                continue
            parts: list[Any] = []
            for part in item["content"]:
                if isinstance(part, dict) and part.get("type") == "input_file":
                    uri = part.get("file_data")
                    is_audio = isinstance(uri, str) and uri.startswith("data:audio/wav;base64,")
                    is_video = isinstance(uri, str) and uri.startswith("data:video/avi;base64,")
                    bound = getattr(
                        model_pricing,
                        "audio_file_tokens"
                        if is_audio
                        else "video_file_tokens"
                        if is_video
                        else "pdf_document_tokens",
                        None,
                    )
                    if not isinstance(bound, int) or isinstance(bound, bool) or bound < 96:
                        parts.append(part)
                        continue
                    media_tokens += bound
                    continue
                if isinstance(part, dict) and part.get("type") == "input_image":
                    bound = getattr(model_pricing, "image_input_tokens", None)
                    if not isinstance(bound, int) or isinstance(bound, bool) or bound < 258:
                        parts.append(part)
                        continue
                    media_tokens += bound + 16
                else:
                    parts.append(part)
            copied.append({**item, "content": parts})
        value = copied
    text_tokens = _estimate_text_tokens(value, max_chars=max_chars)
    if text_tokens < 0:
        return -1
    # Existing text-only estimates retain their behavior. Tool/schema requests use
    # UTF-8 serialized bytes as a conservative token ceiling including keys/overhead.
    if force_bytes or _feature_estimate_required(body, model_pricing):
        try:
            projection = {key: body[key] for key in ("input", "tools", "text") if key in body}
            if "input" in projection:
                projection["input"] = value
            wire = json.dumps(
                projection,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode()
        except (ValueError, TypeError, RecursionError):
            return -1
        # Normalized JSON can expand numeric spellings; input was independently
        # intake-bounded. Keep scratch serialization bounded and charge every byte.
        if len(wire) > max_wire_bytes:
            return -1
        text_tokens = len(wire) + 64
    return text_tokens + media_tokens


def _feature_estimate_required(body: dict[str, Any], model_pricing: Any) -> bool:
    if any(key in body for key in ("tools", "text")):
        return True
    value = body.get("input")
    return isinstance(value, list) and any(
        isinstance(item, dict)
        and (
            item.get("type") in {"function_call", "function_call_output"}
            or (
                (
                    getattr(model_pricing, "image_input_tokens", None) is not None
                    or getattr(model_pricing, "pdf_document_tokens", None) is not None
                    or getattr(model_pricing, "audio_file_tokens", None) is not None
                    or getattr(model_pricing, "video_file_tokens", None) is not None
                )
                and isinstance(item.get("content"), list)
                and any(
                    isinstance(part, dict) and part.get("type") in {"input_image", "input_file"}
                    for part in item["content"]
                )
            )
        )
        for item in value
    )


def estimate_response_usage_cost(
    response: Any,
    model: str,
    pricing: dict[str, Any],
    *,
    allowed_service_tiers: tuple[str, ...] | None = None,
) -> float | None:
    """Extract usage fields only when configured service-tier evidence is priced."""
    if not response_tier_verified(response, allowed_service_tiers, model=model):
        return None
    model_pricing = pricing.get(model)
    if model_pricing is None:
        return None
    input_price = float(getattr(model_pricing, "input_per_million", float("nan")))
    output_price = float(getattr(model_pricing, "output_per_million", float("nan")))
    if not _valid_non_negative_finite(input_price) or not _valid_non_negative_finite(output_price):
        return None
    if input_price == 0.0 and output_price == 0.0:
        return 0.0

    usage_tokens = extract_response_usage_tokens(response)
    if usage_tokens is None:
        return None
    input_tokens, output_tokens = usage_tokens
    cached_price = getattr(model_pricing, "cached_input_per_million", None)
    cached_tokens = 0
    if (
        isinstance(cached_price, (int, float))
        and not isinstance(cached_price, bool)
        and _valid_non_negative_finite(cached_price)
        and cached_price <= input_price
    ):
        cached_tokens = _cached_response_input_tokens(response)
    else:
        cached_price = input_price
    cost = (
        ((input_tokens - cached_tokens) * input_price)
        + (cached_tokens * cached_price)
        + (output_tokens * output_price)
    ) / 1_000_000
    return cost if _valid_non_negative_finite(cost) else None


def _cached_response_input_tokens(response: Any) -> int:
    """Discount only a valid, explicit, unambiguous cached subset of input usage."""
    try:
        payload = json.loads(response.body)
    except (AttributeError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return 0
    usage = payload.get("usage") if isinstance(payload, dict) else None
    if not isinstance(usage, dict):
        return 0
    pairs = (
        ("input_tokens", "input_tokens_details"),
        ("prompt_tokens", "prompt_tokens_details"),
    )
    counts = []
    for count_key, details_key in pairs:
        if count_key not in usage and details_key not in usage:
            continue
        count = _usage_int(usage, count_key)
        details = usage.get(details_key)
        if count is None or not isinstance(details, dict):
            return 0
        cached = _usage_int(details, "cached_tokens")
        if cached is None or cached > count:
            return 0
        counts.append((count, cached))
    if not counts or any(pair != counts[0] for pair in counts):
        return 0
    return counts[0][1]


def accumulate_credit_debit(
    remaining: float, total: float, recovered_total: float, charge: float, *, recovered: bool
) -> tuple[float, float, float]:
    """Compute an actual ledger reduction and its counters before mutating financial state."""
    if (
        any(
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not _valid_non_negative_finite(value)
            for value in (remaining, total, recovered_total, charge)
        )
        or recovered_total > total
    ):
        raise CreditStoreError("Invalid credit debit accounting state")
    new_remaining = max(0.0, remaining - charge)
    debit = remaining - new_remaining
    new_total = total + debit
    new_recovered = recovered_total + (debit if recovered else 0.0)
    if not math.isfinite(new_total) or not math.isfinite(new_recovered):
        raise CreditStoreError("Credit debit accounting capacity exceeded")
    return new_remaining, new_total, new_recovered


def extract_response_usage_tokens(response: Any) -> tuple[int, int] | None:
    """Extract input and output token counts from a JSON response, if present."""
    content_type = response.headers.get("content-type", "") if hasattr(response, "headers") else ""
    if "application/json" not in content_type.lower():
        return None
    payload: Any
    body = getattr(response, "body", None)
    if isinstance(body, bytes):
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
    else:
        return None
    if not isinstance(payload, dict):
        return None
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return None

    input_tokens = _usage_int(usage, "input_tokens")
    output_tokens = _usage_int(usage, "output_tokens")
    if input_tokens is None:
        input_tokens = _usage_int(usage, "prompt_tokens")
    if output_tokens is None:
        output_tokens = _usage_int(usage, "completion_tokens")
    if input_tokens is None:
        total_tokens = _usage_int(usage, "total_tokens")
        if total_tokens is not None:
            input_tokens = total_tokens
    if input_tokens is None:
        return None
    if output_tokens is None:
        output_tokens = 0
    return input_tokens, output_tokens


def _usage_int(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _estimate_embeddings_tokens(value: Any) -> int:
    if isinstance(value, str):
        return _chars_to_tokens(value)
    if isinstance(value, list):
        total = 0
        for item in value:
            if not isinstance(item, str):
                return -1
            total += _chars_to_tokens(item)
        return total
    return -1


def _estimate_text_tokens(value: Any, *, max_chars: int = MAX_TEXT_WALK_CHARS) -> int:
    if value is None:
        return 0
    total_chars = _walk_text_chars(value, max_chars=max_chars)
    return _chars_to_tokens_from_count(total_chars)


def _walk_text_chars(value: Any, *, depth: int = 0, max_chars: int = MAX_TEXT_WALK_CHARS) -> int:
    if depth > MAX_TEXT_WALK_DEPTH:
        return -1
    if value is None:
        return 0
    if isinstance(value, str):
        return len(value) if len(value) <= max_chars else -1
    if isinstance(value, (int, float, bool)):
        return 0
    if isinstance(value, (bytes, bytearray, memoryview)):
        return -1
    if isinstance(value, list):
        total = 0
        for item in value:
            chars = _walk_text_chars(item, depth=depth + 1, max_chars=max_chars)
            if chars < 0:
                return -1
            total += chars
            if total > max_chars:
                return -1
        return total
    if isinstance(value, dict):
        total = 0
        for item in value.values():
            chars = _walk_text_chars(item, depth=depth + 1, max_chars=max_chars)
            if chars < 0:
                return -1
            total += chars
            if total > max_chars:
                return -1
        return total
    return -1


def _chars_to_tokens(text: str) -> int:
    return _chars_to_tokens_from_count(len(text))


def _chars_to_tokens_from_count(count: int) -> int:
    if count < 0:
        return -1
    return math.ceil(count / CHARS_PER_TOKEN_DIVISOR)


def _valid_non_negative_finite(value: float) -> bool:
    return math.isfinite(value) and value >= 0.0


class InMemoryCreditStore:
    """Single-replica in-memory credit and reservation state."""

    def __init__(self) -> None:
        self._accounting_currency: str | None = None
        self._lock = asyncio.Lock()
        self._snapshots: dict[str, _BackendCreditSnapshot] = {}
        self._reservations: dict[str, _Reservation] = {}
        self._last_synced_settings: Any = None
        self._credit_aliases: dict[str, str] = {}
        self._metered_groups: set[str] = set()

    async def sync_from_settings(self, settings: Any) -> None:
        # `load_settings` is an lru_cache singleton, so the common production case
        # is repeated calls with the identical settings object; skip redundant work.
        currency = accounting_currency(settings)
        now = datetime.now(UTC)
        async with self._lock:
            if self._accounting_currency is not None and self._accounting_currency != currency:
                raise CreditStoreError("Credit store currency mismatch")
            self._accounting_currency = currency
            aliases = credit_membership(settings)
            groups = metered_credit_groups(settings)
            if (
                settings is self._last_synced_settings
                and aliases == self._credit_aliases
                and groups == self._metered_groups
            ):
                return
            if (
                aliases != self._credit_aliases or groups != self._metered_groups
            ) and self._reservations:
                raise CreditStoreError(
                    "Drain pending reservations before changing credit membership"
                )
            sync_complete = True
            for backend_id in groups:
                allowance = settings.backend_cycle_allowance_usd.get(backend_id)
                remaining = settings.backend_initial_estimated_remaining_usd.get(backend_id)
                cycle_start_day = settings.backend_cycle_start_day.get(backend_id)
                if allowance is None or remaining is None or cycle_start_day is None:
                    sync_complete = False
                    continue
                if not _valid_non_negative_finite(allowance) or not _valid_non_negative_finite(
                    remaining
                ):
                    sync_complete = False
                    continue
                existing = self._snapshots.get(backend_id)
                if existing is None:
                    cycle = calculate_cycle_window(now, cycle_start_day)
                    self._snapshots[backend_id] = _BackendCreditSnapshot(
                        cycle_start_day=cycle_start_day,
                        cycle_allowance_usd=allowance,
                        estimated_remaining_usd=min(remaining, allowance),
                        cycle_start_utc=cycle.current_cycle_start_utc,
                    )
                else:
                    existing.cycle_start_day = cycle_start_day
                    existing.cycle_allowance_usd = allowance
            if sync_complete:
                self._credit_aliases = aliases
                self._metered_groups = groups
                self._last_synced_settings = settings

    async def assess_with_context(
        self,
        backend_id: str,
        estimated_request_cost_usd: float,
        context: CreditAssessmentContext,
    ) -> CreditAssessment:
        """Context-based assess that bundles reserve policy + clock + aging."""
        now = context.now_utc or datetime.now(UTC)
        async with self._lock:
            backend_id = resolve_credit_group(self._credit_aliases, backend_id)
            self._sweep_expired_reservations_locked(context.reservation_max_age_seconds)
            snapshot = (
                self._snapshots.get(backend_id) if backend_id in self._metered_groups else None
            )
            if snapshot is None:
                return CreditAssessment(
                    state=CreditState.INSUFFICIENT_CAPACITY,
                    available_credit_usd=0.0,
                    projected_unused_credit_usd=0.0,
                    estimated_request_cost_usd=estimated_request_cost_usd,
                    cycle_allowance_usd=0.0,
                )
            self._rollover_if_needed(snapshot, now)
            return self._assessment(
                snapshot,
                estimated_request_cost_usd,
                context.reserve_policy.min_credit_reserve_usd,
                context.reserve_policy.min_credit_reserve_percent,
                now,
            )

    async def assess(
        self,
        backend_id: str,
        estimated_request_cost_usd: float,
        *,
        min_credit_reserve_usd: float,
        min_credit_reserve_percent: float,
        now_utc: datetime | None = None,
        reservation_max_age_seconds: float = DEFAULT_RESERVATION_MAX_AGE_SECONDS,
    ) -> CreditAssessment:
        # Scalar Protocol path retained for backward compat; delegates via bundled context.
        context = CreditAssessmentContext(
            reserve_policy=CreditReservePolicy(
                min_credit_reserve_usd=min_credit_reserve_usd,
                min_credit_reserve_percent=min_credit_reserve_percent,
            ),
            now_utc=now_utc,
            reservation_max_age_seconds=reservation_max_age_seconds,
        )
        return await self.assess_with_context(backend_id, estimated_request_cost_usd, context)

    async def try_assign_with_context(
        self,
        request_id: str,
        backend_id: str,
        estimated_request_cost_usd: float,
        context: CreditAssessmentContext,
    ) -> bool:
        """Context-based reservation that bundles policy + clock + aging."""
        now = context.now_utc or datetime.now(UTC)
        async with self._lock:
            backend_id = resolve_credit_group(self._credit_aliases, backend_id)
            self._sweep_expired_reservations_locked(context.reservation_max_age_seconds)
            existing = self._reservations.get(request_id)
            if existing is not None:
                if existing.backend_id != backend_id:
                    raise CreditStoreError("Release reservation before changing credit account")
                return True
            snapshot = (
                self._snapshots.get(backend_id) if backend_id in self._metered_groups else None
            )
            if snapshot is None:
                return False
            self._rollover_if_needed(snapshot, now)

            assessment = self._assessment(
                snapshot,
                estimated_request_cost_usd,
                context.reserve_policy.min_credit_reserve_usd,
                context.reserve_policy.min_credit_reserve_percent,
                now,
            )
            if assessment.state not in {CreditState.USABLE, CreditState.CONSERVATION}:
                return False

            snapshot.reserved_inflight_usd += estimated_request_cost_usd
            self._reservations[request_id] = _Reservation(
                request_id=request_id,
                backend_id=backend_id,
                estimated_cost_usd=estimated_request_cost_usd,
            )
            return True

    async def try_assign_reservation(
        self,
        request_id: str,
        backend_id: str,
        estimated_request_cost_usd: float,
        *,
        min_credit_reserve_usd: float,
        min_credit_reserve_percent: float,
        now_utc: datetime | None = None,
        reservation_max_age_seconds: float = DEFAULT_RESERVATION_MAX_AGE_SECONDS,
    ) -> bool:
        context = CreditAssessmentContext(
            reserve_policy=CreditReservePolicy(
                min_credit_reserve_usd=min_credit_reserve_usd,
                min_credit_reserve_percent=min_credit_reserve_percent,
            ),
            now_utc=now_utc,
            reservation_max_age_seconds=reservation_max_age_seconds,
        )
        return await self.try_assign_with_context(
            request_id, backend_id, estimated_request_cost_usd, context
        )

    async def finalize_request(
        self,
        request_id: str,
        *,
        backend_id: str | None = None,
        charge_reserved: bool,
        charged_cost_usd: float | None,
    ) -> None:
        _ = backend_id  # accepted for Protocol parity with AzureTableCreditStore; not needed for in-memory
        async with self._lock:
            reservation = self._reservations.get(request_id)
            if reservation is None:
                return
            if reservation.settlement_charge_usd is None:
                reservation.settlement_charge_usd = (
                    charged_cost_usd
                    if charged_cost_usd is not None and _valid_non_negative_finite(charged_cost_usd)
                    else reservation.estimated_cost_usd
                    if charge_reserved
                    else 0.0
                )
            self._release_locked(
                reservation,
                charge_reserved=charge_reserved,
                charged_cost_usd=reservation.settlement_charge_usd,
            )

    async def reset(self) -> None:
        async with self._lock:
            self._snapshots.clear()
            self._reservations.clear()
            self._last_synced_settings = None
            self._credit_aliases.clear()
            self._metered_groups.clear()

    async def apply_reconciled_remaining(
        self,
        authoritative_remaining_usd: dict[str, float],
        *,
        now_utc: datetime | None = None,
    ) -> int:
        """Apply authoritative remaining-credit updates for known backends.

        Returns the number of backend snapshots updated.
        """
        now = now_utc or datetime.now(UTC)
        updated = 0
        async with self._lock:
            amounts = normalize_reconciliation(self._credit_aliases, authoritative_remaining_usd)
            for backend_id, amount in amounts.items():
                snapshot = self._snapshots.get(backend_id)
                if snapshot is None:
                    continue
                if isinstance(amount, bool):
                    continue
                try:
                    amount_float = float(amount)
                except (TypeError, ValueError):
                    continue
                if not _valid_non_negative_finite(amount_float):
                    continue
                self._rollover_if_needed(snapshot, now)
                snapshot.estimated_remaining_usd = min(snapshot.cycle_allowance_usd, amount_float)
                updated += 1
        return updated

    async def apply_cost_ceilings(
        self, batch: CostCeilingBatch, *, now_utc: datetime | None = None
    ) -> int:
        """Atomically lower estimated credit without replacing concurrent spend."""
        updated = 0
        async with self._lock:
            for ceiling in batch.ceilings:
                snapshot = self._snapshots.get(ceiling.credit_group)
                if snapshot is None:
                    continue
                self._rollover_if_needed(snapshot, now_utc or datetime.now(UTC))
                if not ceiling.matches(self._last_synced_settings, snapshot):
                    continue
                snapshot.estimated_remaining_usd = min(
                    snapshot.estimated_remaining_usd, ceiling.remaining_usd
                )
                updated += 1
        return updated

    async def live_snapshot(
        self,
        backend_ids: list[str],
        *,
        min_credit_reserve_usd: float,
        min_credit_reserve_percent: float,
        now_utc: datetime | None = None,
    ) -> dict[str, BackendCreditLiveSnapshot]:
        """Return live per-backend credit diagnostics for known snapshots."""
        now = now_utc or datetime.now(UTC)
        snapshots: dict[str, BackendCreditLiveSnapshot] = {}
        async with self._lock:
            reservation_counts: dict[str, int] = {}
            oldest_reservation_monotonic: dict[str, float] = {}
            now_monotonic = time.monotonic()
            for reservation in self._reservations.values():
                reservation_counts[reservation.backend_id] = (
                    reservation_counts.get(reservation.backend_id, 0) + 1
                )
                existing_oldest = oldest_reservation_monotonic.get(reservation.backend_id)
                if existing_oldest is None or reservation.created_at_monotonic < existing_oldest:
                    oldest_reservation_monotonic[reservation.backend_id] = (
                        reservation.created_at_monotonic
                    )

            for backend_id in backend_ids:
                group = resolve_credit_group(self._credit_aliases, backend_id)
                snapshot = self._snapshots.get(group)
                if snapshot is None:
                    continue
                self._rollover_if_needed(snapshot, now)
                cycle = calculate_cycle_window(now, snapshot.cycle_start_day)
                assessment = self._assessment(
                    snapshot,
                    0.0,
                    min_credit_reserve_usd,
                    min_credit_reserve_percent,
                    now,
                )
                oldest_monotonic = oldest_reservation_monotonic.get(group)
                snapshots[backend_id] = BackendCreditLiveSnapshot(
                    state=assessment.state,
                    available_credit_usd=assessment.available_credit_usd,
                    reserved_inflight_usd=snapshot.reserved_inflight_usd,
                    estimated_remaining_usd=snapshot.estimated_remaining_usd,
                    cycle_allowance_usd=snapshot.cycle_allowance_usd,
                    current_cycle_start_utc=cycle.current_cycle_start_utc,
                    next_reset_utc=cycle.next_reset_utc,
                    active_reservations=reservation_counts.get(group, 0),
                    oldest_reservation_age_seconds=(
                        max(0.0, now_monotonic - oldest_monotonic)
                        if oldest_monotonic is not None
                        else None
                    ),
                    debited_usd_total=snapshot.debited_usd_total,
                    recovered_debit_usd_total=snapshot.recovered_debit_usd_total,
                )
        return snapshots

    def _sweep_expired_reservations_locked(self, reservation_max_age_seconds: float) -> None:
        """Conservatively settle expired reservations using retained intent or full reserve.

        Bounded to the current number of active reservations; must be called with
        `self._lock` already held.
        """
        if not math.isfinite(reservation_max_age_seconds):
            return
        now_monotonic = time.monotonic()
        expired = [
            reservation
            for reservation in self._reservations.values()
            if (now_monotonic - reservation.created_at_monotonic) > reservation_max_age_seconds
        ]
        for reservation in expired:
            self._release_locked(
                reservation,
                charge_reserved=True,
                charged_cost_usd=reservation.settlement_charge_usd,
                recovered=True,
            )

    def _release_locked(
        self,
        reservation: _Reservation,
        *,
        charge_reserved: bool,
        charged_cost_usd: float | None,
        recovered: bool = False,
    ) -> None:
        snapshot = self._snapshots.get(reservation.backend_id)
        if snapshot is not None:
            charge = 0.0
            if charged_cost_usd is not None and _valid_non_negative_finite(charged_cost_usd):
                charge = charged_cost_usd
            elif charge_reserved:
                charge = reservation.estimated_cost_usd
            remaining, total, recovered_total = accumulate_credit_debit(
                snapshot.estimated_remaining_usd,
                snapshot.debited_usd_total,
                snapshot.recovered_debit_usd_total,
                charge,
                recovered=recovered,
            )
            snapshot.reserved_inflight_usd = max(
                0.0,
                snapshot.reserved_inflight_usd - reservation.estimated_cost_usd,
            )
            snapshot.estimated_remaining_usd = remaining
            snapshot.debited_usd_total = total
            snapshot.recovered_debit_usd_total = recovered_total
        self._reservations.pop(reservation.request_id, None)

    def _rollover_if_needed(self, snapshot: _BackendCreditSnapshot, now_utc: datetime) -> None:
        cycle = calculate_cycle_window(now_utc, snapshot.cycle_start_day)
        if cycle.current_cycle_start_utc > snapshot.cycle_start_utc:
            snapshot.cycle_start_utc = cycle.current_cycle_start_utc
            snapshot.estimated_remaining_usd = snapshot.cycle_allowance_usd

    def _assessment(
        self,
        snapshot: _BackendCreditSnapshot,
        estimated_request_cost_usd: float,
        min_credit_reserve_usd: float,
        min_credit_reserve_percent: float,
        now_utc: datetime,
    ) -> CreditAssessment:
        cycle = calculate_cycle_window(now_utc, snapshot.cycle_start_day)
        safety_reserve = max(
            min_credit_reserve_usd,
            snapshot.cycle_allowance_usd * (min_credit_reserve_percent / 100.0),
        )
        available_credit = max(
            0.0,
            snapshot.estimated_remaining_usd - snapshot.reserved_inflight_usd - safety_reserve,
        )
        estimated_daily_burn = max(
            0.0,
            (snapshot.cycle_allowance_usd - snapshot.estimated_remaining_usd)
            / max(1, cycle.days_elapsed),
        )
        projected_unused = max(
            0.0,
            snapshot.estimated_remaining_usd - (estimated_daily_burn * cycle.days_remaining),
        )

        if available_credit <= 0:
            state = CreditState.PROTECTED
        elif estimated_request_cost_usd > available_credit:
            state = CreditState.INSUFFICIENT_CAPACITY
        elif cycle.days_remaining <= 3 and projected_unused > (snapshot.cycle_allowance_usd * 0.05):
            state = CreditState.CONSERVATION
        else:
            state = CreditState.USABLE

        return CreditAssessment(
            state=state,
            available_credit_usd=available_credit,
            projected_unused_credit_usd=projected_unused,
            estimated_request_cost_usd=estimated_request_cost_usd,
            cycle_allowance_usd=snapshot.cycle_allowance_usd,
        )


def score_credit_assessment(
    *,
    state: CreditState,
    is_health_active: bool,
    is_error_cooldown: bool,
    available_credit_usd: float,
    estimated_request_cost_usd: float,
    projected_unused_credit_usd: float,
    cycle_allowance_usd: float,
    quota_headroom: float | None = None,
    credit_metered: bool = True,
) -> float:
    """Compute ADR-006 composite score for candidate ranking."""
    availability = (
        1.0 if state == CreditState.USABLE else (0.5 if state == CreditState.CONSERVATION else 0.0)
    )
    quota_health = (
        (1.0 if is_health_active else 0.0)
        if quota_headroom is None
        else max(0.0, min(1.0, quota_headroom))
    )
    credit_health = (
        min(1.0, available_credit_usd / max(estimated_request_cost_usd, MIN_SCORE_DENOMINATOR))
        if credit_metered
        else 1.0
    )
    cycle_urgency = (
        max(
            0.0,
            min(
                1.0,
                projected_unused_credit_usd / max(cycle_allowance_usd, MIN_SCORE_DENOMINATOR),
            ),
        )
        if credit_metered
        else 1.0
    )
    error_health = 0.0 if is_error_cooldown else 1.0
    return (
        (0.3 * availability)
        + (0.2 * quota_health)
        + (0.2 * credit_health)
        + (0.2 * cycle_urgency)
        + (0.1 * error_health)
    )
