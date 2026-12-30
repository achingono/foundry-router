"""Candidate ranking, credit-aware selection, and single failover orchestration."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

from fastapi import Response
from fastapi.responses import StreamingResponse

if TYPE_CHECKING:
    from foundry_router.api.google_continuation import PreparedContinuation
    from foundry_router.api.google_pdf import PreparedGoogleMedia
    from foundry_router.api.google_sealing import SealContext

from foundry_router.api.adapters import get_adapter
from foundry_router.api.adapters.base import AdapterRejection
from foundry_router.api.azure_intake import AzureIntakeError, AzureIntakeRequest
from foundry_router.api.google_work import SignedIntakeError, bounded_signed_work
from foundry_router.cleanup import DEFAULT_CLEANUP_TIMEOUT_SECONDS, protected_cleanup
from foundry_router.credit import (
    CreditAssessment,
    CreditAssessmentContext,
    CreditReservePolicy,
    CreditState,
    RequestEstimate,
    RequestEstimationError,
    estimate_request_cost,
    estimate_request_cost_checked,
    score_credit_assessment,
)
from foundry_router.credit_groups import CreditStoreError, credit_membership, resolve_credit_group
from foundry_router.forwarding import BackendRequestResult
from foundry_router.health import (
    COOLDOWN_STATES,
    BackendHealthState,
    cooldown_exhausted_response,
)
from foundry_router.ratelimit import QuotaStoreError, configured_quota_limits
from foundry_router.routing.exclusion import (
    classify_exclusion_event,
    exclusion_stream_mode,
)
from foundry_router.service_tiers import model_service_tiers, service_tier_rejection


@dataclass(frozen=True)
class BackendSelectionResult:
    backend_id: str | None
    candidates: list[str]
    snapshots: dict[str, Any]
    insufficient_credit_capacity: bool
    pricing_unavailable: bool = False
    rate_limit_unavailable: bool = False
    operation_unsupported: bool = False
    feature_rejection: Any | None = None
    admission_ticket: Any = None
    quota_attempt_id: str | None = None


def ranked_model_backends(
    settings: Any, model: str, *, excluded: set[str] | None = None
) -> list[str]:
    pool = settings.models.get(model)
    if pool is None:
        return []
    excluded_ids = excluded or set()
    ranked = [backend for backend in pool.backends if backend not in excluded_ids]
    return sorted(ranked, key=lambda backend: (-pool.backends[backend], backend))


def select_backend(settings: Any, model: str) -> str | None:
    ranked = ranked_model_backends(settings, model)
    if not ranked:
        return None
    return ranked[0]


def _backend_supports_operation(settings: Any, backend_id: str, operation: str) -> bool:
    backends = getattr(settings, "backends", None)
    if not isinstance(backends, dict) or backend_id not in backends:
        return True
    config = backends.get(backend_id)
    if config is None:
        return False
    declared = getattr(config, "supported_operations", None)
    if declared is None:
        # Test doubles without the new field keep the legacy allow-all behavior.
        return True
    return operation in declared


def _request_estimate(
    settings: Any,
    model: str,
    operation: str,
    body: dict[str, Any] | None,
    azure_intake: AzureIntakeRequest | None,
    *,
    checked: bool = False,
) -> RequestEstimate | None:
    if azure_intake is not None and azure_intake.prepared is not None:
        azure_intake.validate(settings, model, operation)
        return azure_intake.estimate
    if body is None:
        raise ValueError("Ordinary request body required")
    estimator = estimate_request_cost_checked if checked else estimate_request_cost
    return estimator(
        model=model,
        operation=operation,
        body=body,
        pricing=getattr(settings, "pricing", {}),
        settings=settings,
    )


def _backend_feature_rejection(
    settings: Any,
    backend_id: str,
    operation: str,
    body: dict[str, Any] | None,
    *,
    deadline_monotonic: float | None = None,
    azure_intake: AzureIntakeRequest | None = None,
    prepared_media: PreparedGoogleMedia | None = None,
    seal_context: SealContext | None = None,
    prepared_continuation: PreparedContinuation | None = None,
) -> Any | None:
    if azure_intake is not None and azure_intake.prepared is not None:
        if backend_id not in azure_intake.prepared.accepted_backends:
            return AdapterRejection(413, "invalid_request", "Native Azure pool required")
        return None
    assert body is not None
    backends = getattr(settings, "backends", None)
    if not isinstance(backends, dict) or backend_id not in backends:
        # Legacy test doubles without backend configs keep the legacy allow-all behavior.
        return None
    config = backends.get(backend_id)
    if config is None:
        return None
    provider = getattr(config, "provider", "azure_foundry")
    try:
        adapter = get_adapter(
            provider,
            google_features=getattr(config, "google_features", None),
            api_surface=getattr(config, "api_surface", "openai_compat"),
            seal_context=seal_context,
            backend_id=backend_id,
            prepared_continuation=prepared_continuation,
        )
    except ValueError:
        if (
            getattr(getattr(config, "google_features", None), "continuation_policy", None)
            == "sealed_native"
        ):
            return AdapterRejection(
                503, "provider_state_unavailable", "Provider state is unavailable"
            )
        return None
    try:
        return adapter.check_request(
            operation,
            body,
            deadline_monotonic=deadline_monotonic,
            **({"prepared_media": prepared_media} if prepared_media is not None else {}),
        )
    except Exception:
        # Fail closed: an adapter bug must not make an unvalidated request eligible.
        return AdapterRejection(
            status_code=422,
            code="unsupported_parameter",
            message="Request could not be validated for the configured backend",
        )


def _emit_routing_decision(
    logger: Any,
    *,
    model: str,
    operation: str,
    request_id: str,
    selected_backend: str | None,
    reason: str,
    estimated_request_cost_usd: float | None,
    candidates: list[dict[str, Any]],
    protected_quota_fallback: bool | None = None,
    requested_model: str | None = None,
    resolved_model: str | None = None,
    is_alias: bool = False,
    combination_excluded_probe: bool | None = None,
) -> None:
    """Emit a low-volume INFO summary plus a gated candidate-detail event.

    Production ``INFO`` carries only the decision (request id, model, backend,
    reason, estimate). The full per-backend candidate array is emitted at
    ``DEBUG`` on success and ``WARNING`` on failure, so per-request candidate
    detail never reaches production ``INFO`` output. No routing, credit,
    forwarding, or API behaviour changes.

    ``model`` is always the resolved canonical pool. ``requested_model``,
    ``resolved_model`` and ``alias`` preserve the client-facing identity for
    alias diagnostics without changing selection or accounting.
    """
    effective_requested = requested_model if requested_model is not None else model
    effective_resolved = resolved_model if resolved_model is not None else model
    summary: dict[str, Any] = {
        "model": model,
        "requested_model": effective_requested,
        "resolved_model": effective_resolved,
        "alias": bool(is_alias),
        "operation": operation,
        "request_id": request_id,
        "selected_backend": selected_backend,
        "reason": reason,
        "estimated_request_cost_usd": estimated_request_cost_usd,
    }
    if protected_quota_fallback is not None:
        summary["protected_quota_fallback"] = protected_quota_fallback
    if combination_excluded_probe is not None:
        summary["combination_excluded_probe"] = combination_excluded_probe
    logger.info("routing_decision", **summary)
    detail = {
        "request_id": request_id,
        "reason": reason,
        "candidates": candidates,
    }
    # Test doubles may only implement info(); prefer level-gated methods with fallback.
    if selected_backend is None:
        warn = getattr(logger, "warning", None)
        if callable(warn):
            warn("routing_decision_detail", **detail)
        else:
            logger.info("routing_decision_detail", **detail)
    else:
        debug = getattr(logger, "debug", None)
        if callable(debug):
            debug("routing_decision_detail", **detail)
        else:
            logger.info("routing_decision_detail", **detail)


async def _record_combination_attempt(
    exclusion_store: Any,
    metrics_store: Any,
    *,
    backend_id: str | None,
    operation: str,
    stream_mode: bool,
    result: Any,
    ticket: Any = None,
) -> None:
    """Record one terminal attempt outcome for per-combination exclusion.

    Streaming handoffs decay (dispatch succeeded; post-first-byte stalls never
    reach this hook, per the no-retry-after-meaningful-output rule). Only
    terminal ``BackendRequestResult`` values observed in the attempt loop are
    recorded, which is exactly the pre/post-first-byte boundary the design
    requires — no new result field needed.
    """
    if exclusion_store is None or backend_id is None or result is None:
        return
    response = getattr(result, "response", None)
    if isinstance(response, StreamingResponse):
        transition = await exclusion_store.record_attempt(
            backend_id,
            operation,
            stream_mode,
            success=True,
            countable_failure=False,
            ticket=ticket,
        )
    else:
        status_code = getattr(response, "status_code", None)
        countable = classify_exclusion_event(
            status_code,
            retryable_failure=bool(getattr(result, "retryable_failure", False)),
            confirmed_pre_dispatch=bool(getattr(result, "confirmed_pre_dispatch", False)),
        )
        success = (
            isinstance(status_code, int)
            and not isinstance(status_code, bool)
            and 200 <= status_code < 300
        )
        transition = await exclusion_store.record_attempt(
            backend_id,
            operation,
            stream_mode,
            success=success,
            countable_failure=countable,
            ticket=ticket,
        )
    if transition in ("entered", "decayed", "cleared") and metrics_store is not None:
        observe = getattr(metrics_store, "observe_combination_exclusion", None)
        if callable(observe):
            await observe(
                backend=backend_id,
                operation=operation,
                stream="stream" if stream_mode else "nonstream",
                cleared=transition != "entered",
            )


async def select_candidate_backend(
    settings: Any,
    model: str,
    *,
    operation: str,
    body: dict[str, Any] | None,
    request_id: str,
    health_store: Any,
    credit_store: Any,
    logger: Any,
    rate_limit_store: Any | None = None,
    excluded: set[str] | None = None,
    requested_model: str | None = None,
    is_alias: bool = False,
    intake_deadline_monotonic: float | None = None,
    validation_deadline_monotonic: float | None = None,
    prepared_media: PreparedGoogleMedia | None = None,
    seal_context: SealContext | None = None,
    prepared_continuation: PreparedContinuation | None = None,
    exclusion_store: Any = None,
    azure_intake: AzureIntakeRequest | None = None,
    _quota_attempts: list[str] | None = None,
) -> BackendSelectionResult:
    if azure_intake is not None and azure_intake.prepared is not None:
        try:
            azure_intake.validate(settings, model, operation)
        except AzureIntakeError:
            return BackendSelectionResult(
                None,
                [],
                {},
                False,
                feature_rejection=AdapterRejection(
                    503, "router_intake_unavailable", "Prepared input binding failed"
                ),
            )
    if _quota_attempts is None:
        _quota_attempts = []
    if intake_deadline_monotonic is not None:
        if time.monotonic() >= intake_deadline_monotonic:
            return BackendSelectionResult(
                None,
                [],
                {},
                False,
                feature_rejection=AdapterRejection(
                    408, "request_timeout", "Request intake deadline exceeded"
                ),
            )
        try:
            async with asyncio.timeout_at(intake_deadline_monotonic):
                result = await select_candidate_backend(
                    settings,
                    model,
                    operation=operation,
                    body=body,
                    request_id=request_id,
                    health_store=health_store,
                    credit_store=credit_store,
                    logger=logger,
                    rate_limit_store=rate_limit_store,
                    excluded=excluded,
                    requested_model=requested_model,
                    is_alias=is_alias,
                    validation_deadline_monotonic=intake_deadline_monotonic,
                    prepared_media=prepared_media,
                    seal_context=seal_context,
                    prepared_continuation=prepared_continuation,
                    azure_intake=azure_intake,
                    exclusion_store=exclusion_store,
                    _quota_attempts=_quota_attempts,
                )
        except TimeoutError:
            # Storage cancellation can race a committed admission. Always release
            # any possible reservation before returning a pre-dispatch timeout.
            operations = [
                lambda: credit_store.finalize_request(
                    request_id, backend_id=None, charge_reserved=False, charged_cost_usd=None
                )
            ]
            if rate_limit_store is not None:
                operations.extend(
                    partial(rate_limit_store.release_request, attempt)
                    for attempt in (_quota_attempts or [request_id])
                )
            try:
                await protected_cleanup(operations)
            except BaseException as cleanup_error:
                logger.warning("intake_cleanup_failed", error_type=type(cleanup_error).__name__)
            return BackendSelectionResult(
                None,
                [],
                {},
                False,
                feature_rejection=AdapterRejection(
                    408, "request_timeout", "Request intake deadline exceeded"
                ),
            )
        else:
            if time.monotonic() >= intake_deadline_monotonic:
                operations = [
                    partial(
                        credit_store.finalize_request,
                        request_id,
                        backend_id=result.backend_id,
                        charge_reserved=False,
                        charged_cost_usd=None,
                    )
                ]
                if exclusion_store is not None:
                    operations.append(partial(exclusion_store.release, result.admission_ticket))
                if rate_limit_store is not None:
                    operations.append(
                        partial(
                            rate_limit_store.release_request, result.quota_attempt_id or request_id
                        )
                    )
                try:
                    await protected_cleanup(operations)
                except BaseException as cleanup_error:
                    logger.warning("intake_cleanup_failed", error_type=type(cleanup_error).__name__)
                return BackendSelectionResult(
                    None,
                    [],
                    {},
                    False,
                    feature_rejection=AdapterRejection(
                        408, "request_timeout", "Request intake deadline exceeded"
                    ),
                )
            return result
    work_deadline = validation_deadline_monotonic or intake_deadline_monotonic

    def intake_expired() -> bool:
        return work_deadline is not None and time.monotonic() >= work_deadline

    def expired_selection() -> BackendSelectionResult:
        return BackendSelectionResult(
            None,
            [],
            {},
            False,
            feature_rejection=AdapterRejection(
                408, "request_timeout", "Request intake deadline exceeded"
            ),
        )

    if intake_expired():
        return expired_selection()
    effective_requested = requested_model if requested_model is not None else model
    effective_resolved = model
    effective_is_alias = bool(is_alias)
    ranked_candidates = ranked_model_backends(settings, model, excluded=excluded)
    if body is not None:
        rejection = service_tier_rejection(body, model_service_tiers(settings, model, operation))
        if rejection is not None:
            return BackendSelectionResult(
                None, ranked_candidates, {}, False, feature_rejection=rejection
            )
    if prepared_continuation is not None:
        assert body is not None
        try:
            if seal_context is None:
                prepared_continuation.validate(body)
            else:
                await bounded_signed_work(
                    partial(prepared_continuation.validate, body),
                    deadline=work_deadline or time.monotonic() + settings.intake_timeout_seconds,
                    lease=seal_context.work_lease,
                )
        except (ValueError, TimeoutError):
            return BackendSelectionResult(
                None,
                [],
                {},
                False,
                feature_rejection=AdapterRejection(
                    422, "invalid_provider_state", "Invalid provider state"
                ),
            )
        ranked_candidates = [
            name for name in ranked_candidates if name == prepared_continuation.backend
        ]
    if not ranked_candidates:
        return BackendSelectionResult(None, [], {}, False)

    # Operation-aware filtering happens before any reservation. Backends that
    # do not declare the requested operation are excluded; feature gates are
    # applied per provider so a capable Azure backend keeps a request alive
    # when Google rejects an unsupported field.
    operation_eligible = [
        backend_id
        for backend_id in ranked_candidates
        if _backend_supports_operation(settings, backend_id, operation)
    ]
    if not operation_eligible:
        return BackendSelectionResult(
            None, ranked_candidates, {}, False, operation_unsupported=True
        )
    feature_eligible: list[str] = []
    feature_rejection: Any | None = None
    for backend_id in operation_eligible:
        if intake_expired():
            return expired_selection()
        validate = partial(
            _backend_feature_rejection,
            settings,
            backend_id,
            operation,
            body,
            deadline_monotonic=work_deadline,
            prepared_media=prepared_media,
            seal_context=seal_context,
            prepared_continuation=prepared_continuation,
            azure_intake=azure_intake,
        )
        if seal_context is None:
            rejection = validate()
        else:
            try:
                rejection = await bounded_signed_work(
                    validate,
                    lease=seal_context.work_lease,
                    deadline=work_deadline or time.monotonic() + settings.intake_timeout_seconds,
                )
            except SignedIntakeError as exc:
                rejection = AdapterRejection(exc.status, exc.code, str(exc))
        if rejection is None:
            feature_eligible.append(backend_id)
        elif feature_rejection is None:
            feature_rejection = rejection
    if not feature_eligible:
        return BackendSelectionResult(
            None,
            ranked_candidates,
            {},
            False,
            feature_rejection=feature_rejection,
        )
    ranked_candidates = feature_eligible
    if intake_expired():
        return expired_selection()

    snapshots = await health_store.snapshot_backend_health(ranked_candidates)
    await credit_store.sync_from_settings(settings)

    try:
        estimate = _request_estimate(settings, model, operation, body, azure_intake, checked=True)
    except RequestEstimationError as exc:
        _emit_routing_decision(
            logger,
            model=model,
            requested_model=effective_requested,
            resolved_model=effective_resolved,
            is_alias=effective_is_alias,
            operation=operation,
            request_id=request_id,
            selected_backend=None,
            reason="request_estimation_unavailable",
            estimated_request_cost_usd=None,
            candidates=[],
        )
        return BackendSelectionResult(
            None,
            ranked_candidates,
            snapshots,
            False,
            feature_rejection=AdapterRejection(422, "request_estimation_unavailable", str(exc)),
        )
    if estimate is None:
        _emit_routing_decision(
            logger,
            model=model,
            requested_model=effective_requested,
            resolved_model=effective_resolved,
            is_alias=effective_is_alias,
            operation=operation,
            request_id=request_id,
            selected_backend=None,
            reason="pricing_unavailable",
            estimated_request_cost_usd=None,
            candidates=[
                {
                    "backend_id": backend_id,
                    "health_state": snapshots[backend_id].state,
                    "cooldown_remaining_seconds": round(
                        snapshots[backend_id].cooldown_remaining_seconds,
                        3,
                    ),
                }
                for backend_id in ranked_candidates
            ],
        )
        return BackendSelectionResult(None, ranked_candidates, snapshots, False, True)

    quota_limits = getattr(settings, "quota_group_rate_limits", {})
    quota_group_by_backend = {
        backend_id: (getattr(settings.backends[backend_id], "quota_group", None) or backend_id)
        for backend_id in ranked_candidates
    }
    # Resolve credit-group membership once per selection; every metered
    # candidate reuses it instead of recomputing the full backend map.
    credit_membership_map = credit_membership(settings)
    credit_group_by_backend = {
        backend_id: resolve_credit_group(credit_membership_map, backend_id)
        for backend_id in ranked_candidates
    }
    # D6 option B: routing evaluates the same per-replica effective limits the
    # store enforces, so the re-sync below cannot silently revert the share.
    effective_limits = configured_quota_limits(settings)
    configured_groups = sorted(
        {
            quota_group
            for quota_group in quota_group_by_backend.values()
            if quota_group in quota_limits
        }
    )
    quota_snapshots: dict[str, Any] = {}
    if (
        rate_limit_store is not None
        and hasattr(rate_limit_store, "sync_from_settings")
        and (
            getattr(rate_limit_store, "quota_limits", None) != effective_limits
            or getattr(rate_limit_store, "reservation_max_age_seconds", None)
            != settings.reservation_max_age_seconds
        )
    ):
        await rate_limit_store.sync_from_settings(settings)
    if rate_limit_store is not None and configured_groups:
        quota_snapshots = await rate_limit_store.snapshot_quota_groups(configured_groups)
        exhausted_groups = {
            quota_group
            for quota_group, quota_snapshot in quota_snapshots.items()
            if quota_snapshot.exhausted
        }
        for quota_group in exhausted_groups:
            quota_snapshot = quota_snapshots[quota_group]
            cooldown_seconds = getattr(quota_snapshot, "retry_after_seconds", None) or 1.0
            for backend_id, backend_config in settings.backends.items():
                backend_group = getattr(backend_config, "quota_group", None) or backend_id
                if backend_group == quota_group:
                    await health_store.set_backend_cooldown(
                        backend_id,
                        state=BackendHealthState.QUOTA_COOLDOWN,
                        cooldown_seconds=cooldown_seconds,
                    )
        if exhausted_groups:
            snapshots = await health_store.snapshot_backend_health(ranked_candidates)

    reservation_cost = estimate.estimated_cost_usd * (
        max(1, settings.retry_attempts)
        if azure_intake is not None and azure_intake.prepared is not None
        else 1
    )
    health_eligible = [
        backend_id
        for backend_id in ranked_candidates
        if snapshots[backend_id].state == BackendHealthState.ACTIVE
    ]
    if (
        not health_eligible
        and settings.protected_emergency_fallback
        and prepared_continuation is None
        and len(ranked_candidates) == 1
    ):
        fallback_candidate = ranked_candidates[0]
        if snapshots[fallback_candidate].state in COOLDOWN_STATES:
            health_eligible = [fallback_candidate]

    def quota_headroom(backend_id: str) -> float | None:
        quota_group = quota_group_by_backend[backend_id]
        limits = effective_limits.get(quota_group)
        quota_snapshot = quota_snapshots.get(quota_group)
        if not limits or quota_snapshot is None:
            return None

        headroom_ratios: list[float] = []
        if "rpm" in limits:
            headroom_ratios.append((quota_snapshot.remaining_rpm - 1) / limits["rpm"])
        if "tpm" in limits:
            headroom_ratios.append(
                (quota_snapshot.remaining_input_tpm - estimate.input_tokens) / limits["tpm"]
            )
        if "rpd" in limits:
            headroom_ratios.append((quota_snapshot.remaining_rpd - 1) / limits["rpd"])
        return max(0.0, min(1.0, *headroom_ratios)) if headroom_ratios else None

    def quota_can_fit(backend_id: str) -> bool:
        limits = effective_limits.get(quota_group_by_backend[backend_id])
        quota_snapshot = quota_snapshots.get(quota_group_by_backend[backend_id])
        if not limits or quota_snapshot is None:
            return True
        return (
            not quota_snapshot.exhausted
            and ("rpm" not in limits or quota_snapshot.remaining_rpm >= 1)
            and ("tpm" not in limits or quota_snapshot.remaining_input_tpm >= estimate.input_tokens)
            and ("rpd" not in limits or quota_snapshot.remaining_rpd >= 1)
        )

    quota_eligible = [backend_id for backend_id in health_eligible if quota_can_fit(backend_id)]
    protected_quota_fallback = (
        not quota_eligible
        and settings.protected_emergency_fallback
        and prepared_continuation is None
        and len(ranked_candidates) == 1
        and health_eligible == ranked_candidates
    )
    if protected_quota_fallback:
        quota_eligible = health_eligible

    # Persistent per-combination exclusion sits above transient cooldown: filter
    # after health/quota gating, before credit admission and ranking. A last-resort
    # probe keeps a fully excluded set routable exactly once, marked in telemetry.
    stream_mode = exclusion_stream_mode(body)
    exclusion_probe = False
    probe_candidates: tuple[str, ...] = ()
    exclusion_markers: list[dict[str, Any]] = []
    if exclusion_store is not None and quota_eligible:
        exclusion_filter = await exclusion_store.filter_candidates(
            quota_eligible, operation, stream_mode
        )
        for backend_id, info in exclusion_filter.excluded.items():
            exclusion_markers.append(
                {
                    "backend_id": backend_id,
                    "health_state": snapshots[backend_id].state,
                    "combination_excluded": True,
                    "consecutive_failures": info["consecutive_failures"],
                    "excluded_until_wall": info["excluded_until_wall"],
                    "stream_mode": "stream" if stream_mode else "nonstream",
                }
            )
        if exclusion_filter.probe_backend_id is not None:
            exclusion_probe = True
        probe_candidates = exclusion_filter.probe_candidates
        quota_eligible = exclusion_filter.eligible

    if not quota_eligible:
        _emit_routing_decision(
            logger,
            model=model,
            requested_model=effective_requested,
            resolved_model=effective_resolved,
            is_alias=effective_is_alias,
            operation=operation,
            request_id=request_id,
            selected_backend=None,
            reason=(
                "rate_limit_capacity_unavailable"
                if health_eligible
                else "all_candidates_in_cooldown_or_disabled"
            ),
            estimated_request_cost_usd=estimate.estimated_cost_usd,
            candidates=[
                {
                    "backend_id": backend_id,
                    "health_state": snapshots[backend_id].state,
                    "cooldown_remaining_seconds": round(
                        snapshots[backend_id].cooldown_remaining_seconds,
                        3,
                    ),
                    "quota_group": quota_group_by_backend[backend_id],
                    "quota_headroom": quota_headroom(backend_id),
                    "remaining_rpm": (
                        quota_snapshots[quota_group_by_backend[backend_id]].remaining_rpm
                        if quota_group_by_backend[backend_id] in quota_snapshots
                        else None
                    ),
                    "remaining_input_tpm": (
                        quota_snapshots[quota_group_by_backend[backend_id]].remaining_input_tpm
                        if quota_group_by_backend[backend_id] in quota_snapshots
                        else None
                    ),
                    "remaining_rpd": (
                        quota_snapshots[quota_group_by_backend[backend_id]].remaining_rpd
                        if quota_group_by_backend[backend_id] in quota_snapshots
                        else None
                    ),
                }
                for backend_id in ranked_candidates
            ],
        )
        return BackendSelectionResult(
            None,
            ranked_candidates,
            snapshots,
            False,
            rate_limit_unavailable=bool(health_eligible),
        )

    scored_candidates: list[tuple[float, float, str]] = []
    candidate_details: list[dict[str, Any]] = []
    candidate_details.extend(exclusion_markers)
    has_credit_capacity = False
    rate_limit_reservation_failed = False
    for backend_id in quota_eligible:
        if intake_expired():
            return expired_selection()
        credit_metered = settings.backends[backend_id].credit_metered
        if not credit_metered:
            assessment = CreditAssessment(
                state=CreditState.USABLE,
                available_credit_usd=0.0,
                projected_unused_credit_usd=0.0,
                estimated_request_cost_usd=0.0,
                cycle_allowance_usd=0.0,
            )
        elif hasattr(credit_store, "assess_with_context"):
            # Use bundled context when available; retain scalar args for test doubles.
            group_policy = settings.resolve_reserve_policy(credit_group_by_backend[backend_id])
            ctx = CreditAssessmentContext(
                reserve_policy=CreditReservePolicy(
                    min_credit_reserve_usd=group_policy.min_credit_reserve_usd,
                    min_credit_reserve_percent=group_policy.min_credit_reserve_percent,
                ),
                reservation_max_age_seconds=settings.reservation_max_age_seconds,
            )
            assessment = await credit_store.assess_with_context(backend_id, reservation_cost, ctx)
        else:
            group_policy = settings.resolve_reserve_policy(credit_group_by_backend[backend_id])
            assessment = await credit_store.assess(
                backend_id,
                reservation_cost,
                min_credit_reserve_usd=group_policy.min_credit_reserve_usd,
                min_credit_reserve_percent=group_policy.min_credit_reserve_percent,
                reservation_max_age_seconds=settings.reservation_max_age_seconds,
            )
        candidate_detail = {
            "backend_id": backend_id,
            "health_state": snapshots[backend_id].state,
            "cooldown_remaining_seconds": round(
                snapshots[backend_id].cooldown_remaining_seconds,
                3,
            ),
            "credit_state": assessment.state if credit_metered else "NOT_METERED",
            "available_credit_usd": assessment.available_credit_usd if credit_metered else None,
            "projected_unused_credit_usd": (
                assessment.projected_unused_credit_usd if credit_metered else None
            ),
            "estimated_request_cost_usd": assessment.estimated_request_cost_usd,
            "cycle_allowance_usd": assessment.cycle_allowance_usd if credit_metered else None,
        }
        if assessment.state not in {CreditState.USABLE, CreditState.CONSERVATION}:
            candidate_details.append(candidate_detail)
            continue
        has_credit_capacity = True
        score = score_credit_assessment(
            state=assessment.state,
            is_health_active=snapshots[backend_id].state == BackendHealthState.ACTIVE,
            is_error_cooldown=snapshots[backend_id].state == BackendHealthState.ERROR_COOLDOWN,
            available_credit_usd=assessment.available_credit_usd,
            estimated_request_cost_usd=assessment.estimated_request_cost_usd,
            projected_unused_credit_usd=assessment.projected_unused_credit_usd,
            cycle_allowance_usd=assessment.cycle_allowance_usd,
            quota_headroom=quota_headroom(backend_id),
            credit_metered=credit_metered,
        )
        candidate_detail["score"] = score
        candidate_detail["quota_group"] = quota_group_by_backend[backend_id]
        candidate_detail["quota_headroom"] = quota_headroom(backend_id)
        quota_snapshot = quota_snapshots.get(quota_group_by_backend[backend_id])
        if quota_snapshot is not None:
            candidate_detail["remaining_rpm"] = quota_snapshot.remaining_rpm
            candidate_detail["remaining_input_tpm"] = quota_snapshot.remaining_input_tpm
            candidate_detail["remaining_rpd"] = quota_snapshot.remaining_rpd
        scored_candidates.append((score, settings.models[model].backends[backend_id], backend_id))
        candidate_details.append(candidate_detail)

    if not scored_candidates:
        _emit_routing_decision(
            logger,
            model=model,
            requested_model=effective_requested,
            resolved_model=effective_resolved,
            is_alias=effective_is_alias,
            operation=operation,
            request_id=request_id,
            selected_backend=None,
            reason=(
                "insufficient_credit_capacity" if has_credit_capacity else "no_usable_credit_state"
            ),
            estimated_request_cost_usd=estimate.estimated_cost_usd,
            candidates=candidate_details,
        )
        return BackendSelectionResult(None, ranked_candidates, snapshots, not has_credit_capacity)

    scored_candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
    if probe_candidates:
        scored_candidates.sort(key=lambda item: probe_candidates.index(item[2]))
    for _score, _weight, backend_id in scored_candidates:
        if intake_expired():
            return expired_selection()
        credit_metered = settings.backends[backend_id].credit_metered
        if not credit_metered:
            reserved = True
            if hasattr(credit_store, "finalize_request"):
                try:
                    await credit_store.finalize_request(
                        request_id,
                        backend_id=None,
                        charge_reserved=False,
                        charged_cost_usd=None,
                    )
                except TypeError as exc:
                    if "backend_id" not in str(exc):
                        raise
                    await credit_store.finalize_request(
                        request_id,
                        charge_reserved=False,
                        charged_cost_usd=None,
                    )
        elif hasattr(credit_store, "try_assign_with_context"):
            group_policy = settings.resolve_reserve_policy(credit_group_by_backend[backend_id])
            ctx2 = CreditAssessmentContext(
                reserve_policy=CreditReservePolicy(
                    min_credit_reserve_usd=group_policy.min_credit_reserve_usd,
                    min_credit_reserve_percent=group_policy.min_credit_reserve_percent,
                ),
                reservation_max_age_seconds=settings.reservation_max_age_seconds,
            )
            reserved = await credit_store.try_assign_with_context(
                request_id, backend_id, reservation_cost, ctx2
            )
        else:
            group_policy = settings.resolve_reserve_policy(credit_group_by_backend[backend_id])
            reserved = await credit_store.try_assign_reservation(
                request_id,
                backend_id,
                reservation_cost,
                min_credit_reserve_usd=group_policy.min_credit_reserve_usd,
                min_credit_reserve_percent=group_policy.min_credit_reserve_percent,
                reservation_max_age_seconds=settings.reservation_max_age_seconds,
            )
        if reserved:
            quota_attempt_id = (
                str(uuid.uuid4())
                if getattr(settings, "rate_limit_backend", "memory") == "table"
                else request_id
            )
            _quota_attempts.append(quota_attempt_id)
            quota_group = quota_group_by_backend[backend_id]
            if rate_limit_store is not None and quota_group in effective_limits:
                try:
                    quota_reserved = await rate_limit_store.try_reserve_estimate(
                        quota_attempt_id,
                        quota_group,
                        estimated_input_tokens=estimate.input_tokens,
                        reservation_max_age_seconds=settings.reservation_max_age_seconds,
                        allow_over_limit=protected_quota_fallback,
                    )
                except BaseException:
                    # Preserve the original admission/cancellation error when cleanup fails.
                    try:
                        await protected_cleanup(
                            [
                                partial(
                                    credit_store.finalize_request,
                                    request_id,
                                    backend_id=backend_id,
                                    charge_reserved=False,
                                    charged_cost_usd=None,
                                ),
                                partial(rate_limit_store.release_request, quota_attempt_id),
                            ]
                        )
                    except BaseException as cleanup_error:
                        logger.warning(
                            "quota_admission_cleanup_failed",
                            error_type=type(cleanup_error).__name__,
                        )
                    raise
                if not quota_reserved:
                    rate_limit_reservation_failed = True
                    try:
                        await credit_store.finalize_request(
                            request_id,
                            backend_id=backend_id,
                            charge_reserved=False,
                            charged_cost_usd=None,
                        )
                    except TypeError as exc:
                        if "backend_id" not in str(exc):
                            raise
                        await credit_store.finalize_request(
                            request_id,
                            charge_reserved=False,
                            charged_cost_usd=None,
                        )
                    continue
            admission_ticket = None
            if exclusion_store is not None:
                try:
                    admission_ticket = await exclusion_store.admit(
                        backend_id, operation, stream_mode, probe=exclusion_probe
                    )
                except BaseException:
                    operations = [
                        partial(
                            credit_store.finalize_request,
                            request_id,
                            backend_id=backend_id,
                            charge_reserved=False,
                            charged_cost_usd=None,
                        )
                    ]
                    if rate_limit_store is not None:
                        operations.append(
                            partial(rate_limit_store.release_request, quota_attempt_id)
                        )
                    try:
                        await protected_cleanup(operations)
                    except BaseException as cleanup_error:
                        logger.warning(
                            "quota_admission_cleanup_failed",
                            error_type=type(cleanup_error).__name__,
                        )
                    raise
                if admission_ticket is None:
                    await credit_store.finalize_request(
                        request_id,
                        backend_id=backend_id,
                        charge_reserved=False,
                        charged_cost_usd=None,
                    )
                    if rate_limit_store is not None:
                        await rate_limit_store.release_request(quota_attempt_id)
                    continue
            try:
                _emit_routing_decision(
                    logger,
                    model=model,
                    requested_model=effective_requested,
                    resolved_model=effective_resolved,
                    is_alias=effective_is_alias,
                    operation=operation,
                    request_id=request_id,
                    selected_backend=backend_id,
                    reason="combination_excluded_probe" if exclusion_probe else "selected",
                    estimated_request_cost_usd=estimate.estimated_cost_usd,
                    protected_quota_fallback=protected_quota_fallback,
                    combination_excluded_probe=exclusion_probe or None,
                    candidates=candidate_details,
                )
            except BaseException:
                if exclusion_store is not None:
                    await exclusion_store.release(admission_ticket)
                raise
            return BackendSelectionResult(
                backend_id,
                ranked_candidates,
                snapshots,
                False,
                admission_ticket=admission_ticket,
                quota_attempt_id=quota_attempt_id,
            )

    _emit_routing_decision(
        logger,
        model=model,
        requested_model=effective_requested,
        resolved_model=effective_resolved,
        is_alias=effective_is_alias,
        operation=operation,
        request_id=request_id,
        selected_backend=None,
        reason="reservation_race_lost",
        estimated_request_cost_usd=estimate.estimated_cost_usd,
        candidates=candidate_details,
    )
    return BackendSelectionResult(
        None,
        ranked_candidates,
        snapshots,
        not rate_limit_reservation_failed,
        rate_limit_unavailable=rate_limit_reservation_failed,
    )


async def all_candidates_cooldown_response(
    settings: Any,
    model: str,
    *,
    health_store: Any,
    api_error: Any,
) -> Any:
    candidates = ranked_model_backends(settings, model)
    if not candidates:
        return None
    snapshots = await health_store.snapshot_backend_health(candidates)
    return cooldown_exhausted_response(candidates, snapshots, api_error=api_error)


def _reservation_deadline_monotonic(settings: Any) -> float:
    """Absolute deadline anchored at reservation creation.

    Computed once, immediately after the initial credit/quota reservation, and
    retained across retries and failover with cleanup headroom — never reset
    per attempt — so stalled reads, retry waits, prefetch, and slow downstream
    delivery cannot outlive the reservation they settle against.
    """
    reservation_age = float(getattr(settings, "reservation_max_age_seconds", 900.0))
    headroom = min(float(DEFAULT_CLEANUP_TIMEOUT_SECONDS), reservation_age / 2)
    return time.monotonic() + reservation_age - headroom


def _deadline_exceeded_result(
    settings: Any,
    model: str,
    operation: str,
    body: dict[str, Any] | None,
    api_error: Any,
    *,
    azure_intake: AzureIntakeRequest | None = None,
) -> BackendRequestResult:
    """Synthesize a terminal billable outcome for an expired reservation.

    The estimate is settled (never refunded): expiry proves nothing about
    non-generation, and the attempt may already have dispatched upstream.
    """
    try:
        estimate = _request_estimate(settings, model, operation, body, azure_intake)
    except Exception:
        estimate = None
    if (
        azure_intake is not None
        and azure_intake.prepared is not None
        and not azure_intake.possible_dispatch
    ):
        return BackendRequestResult(
            response=api_error(408, "Backend preparation deadline exceeded", "request_timeout"),
            retryable_failure=False,
            confirmed_pre_dispatch=True,
        )
    return BackendRequestResult(
        response=api_error(502, "Backend request exceeded its deadline", "upstream_error"),
        retryable_failure=False,
        settlement_cost_usd=(
            azure_intake.uncertain_cost
            if azure_intake is not None and azure_intake.prepared is not None
            else estimate.estimated_cost_usd
            if estimate is not None
            else None
        ),
        settlement_input_tokens=azure_intake.settlement_input_tokens
        if azure_intake is not None and azure_intake.prepared is not None
        else estimate.input_tokens
        if estimate is not None
        else None,
        force_charge=azure_intake.has_liability
        if azure_intake is not None and azure_intake.prepared is not None
        else True,
    )


async def _execute_backend_with_deadline(
    execute_backend: Any,
    backend_id: str,
    *,
    deadline_monotonic: float,
    settings: Any,
    model: str,
    operation: str,
    body: dict[str, Any] | None,
    api_error: Any,
    azure_intake: AzureIntakeRequest | None = None,
    quota_attempt_id: str | None = None,
) -> BackendRequestResult:
    """Run one backend attempt bounded by the reservation deadline.

    A deadline already expired before dispatch means this backend was never
    contacted: the result is terminal without force-charge so the undispatched
    reservation is released. A timeout during the attempt may follow dispatch,
    so it settles the estimate instead.
    """
    remaining = deadline_monotonic - time.monotonic()
    if remaining <= 0:
        return BackendRequestResult(
            response=api_error(502, "Backend request exceeded its deadline", "upstream_error"),
            retryable_failure=False,
            confirmed_pre_dispatch=True,
        )
    try:
        async with asyncio.timeout(remaining):
            kwargs: dict[str, Any] = {"reservation_deadline_monotonic": deadline_monotonic}
            if getattr(settings, "rate_limit_backend", "memory") == "table":
                kwargs["quota_attempt_id"] = quota_attempt_id
            backend_result: BackendRequestResult = await execute_backend(backend_id, **kwargs)
            return backend_result
    except TimeoutError:
        return _deadline_exceeded_result(
            settings, model, operation, body, api_error, azure_intake=azure_intake
        )


async def execute_with_single_failover(
    settings: Any,
    model: str,
    *,
    operation: str,
    body: dict[str, Any] | None,
    request_id: str,
    execute_backend: Any,
    health_store: Any,
    credit_store: Any,
    metrics_store: Any,
    logger: Any,
    api_error: Any,
    finalize_non_streaming_credit: Any,
    rate_limit_store: Any | None = None,
    requested_model: str | None = None,
    is_alias: bool = False,
    intake_deadline_monotonic: float | None = None,
    prepared_media: PreparedGoogleMedia | None = None,
    seal_context: SealContext | None = None,
    prepared_continuation: PreparedContinuation | None = None,
    exclusion_store: Any = None,
    azure_intake: AzureIntakeRequest | None = None,
) -> Response:
    started_at = time.monotonic()
    stream_mode = (
        azure_intake.prepared.stream
        if azure_intake is not None and azure_intake.prepared is not None
        else exclusion_stream_mode(body)
    )
    # Start before admission so storage latency cannot grant a fresh lifetime
    # to a reservation already created inside initial selection. The intake
    # deadline bounds admission/selection only; execution uses the reservation
    # lifetime. Google delivery applies the tighter intake bound explicitly at
    # the API boundary so Azure inference is never truncated by body intake.
    reservation_deadline = _reservation_deadline_monotonic(settings)
    effective_requested = requested_model if requested_model is not None else model
    effective_is_alias = bool(is_alias)

    async def record_and_return(
        response: Response,
        *,
        backend_id: str | None,
        actual_cost_usd: float | None = None,
    ) -> Response:
        if azure_intake is not None:
            google = (
                backend_id is not None
                and settings.backends[backend_id].provider == "google_ai_studio"
            )
            azure_intake.delivery_deadline = (
                min(reservation_deadline, azure_intake.intake_deadline)
                if google
                else reservation_deadline
            )
        if isinstance(response, StreamingResponse):
            return response
        await metrics_store.observe_request(
            model=model,
            backend=backend_id or "none",
            status_code=response.status_code,
            latency_seconds=max(0.0, time.monotonic() - started_at),
            estimated_cost_usd=actual_cost_usd,
        )
        return response

    try:
        first_selection = await select_candidate_backend(
            settings,
            model,
            operation=operation,
            body=body,
            request_id=request_id,
            health_store=health_store,
            credit_store=credit_store,
            logger=logger,
            rate_limit_store=rate_limit_store,
            requested_model=effective_requested,
            is_alias=effective_is_alias,
            intake_deadline_monotonic=intake_deadline_monotonic,
            prepared_media=prepared_media,
            seal_context=seal_context,
            prepared_continuation=prepared_continuation,
            azure_intake=azure_intake,
            exclusion_store=exclusion_store,
        )
    except QuotaStoreError:
        return await record_and_return(
            api_error(503, "Quota state could not be confirmed", "quota_store_unavailable"),
            backend_id=None,
        )
    except CreditStoreError:
        if rate_limit_store is not None:
            await rate_limit_store.release_request(request_id)
        return await record_and_return(
            api_error(503, "Credit state could not be confirmed", "credit_store_unavailable"),
            backend_id=None,
        )
    if first_selection.backend_id is None:
        if first_selection.pricing_unavailable:
            return await record_and_return(
                api_error(
                    503,
                    "Model pricing is unavailable for routing decisions",
                    "pricing_unavailable",
                ),
                backend_id=None,
            )
        if first_selection.operation_unsupported:
            return await record_and_return(
                api_error(
                    422,
                    f"Operation '{operation}' is not supported by any configured backend",
                    "unsupported_operation",
                ),
                backend_id=None,
            )
        if first_selection.feature_rejection is not None:
            rejection = first_selection.feature_rejection
            return await record_and_return(
                api_error(
                    int(getattr(rejection, "status_code", 422)),
                    str(
                        getattr(rejection, "message", "Unsupported request for configured backends")
                    ),
                    str(getattr(rejection, "code", "unsupported_parameter")),
                ),
                backend_id=None,
            )
        candidate_cooldown_response = cooldown_exhausted_response(
            first_selection.candidates,
            first_selection.snapshots,
            api_error=api_error,
        )
        if candidate_cooldown_response is not None:
            return await record_and_return(candidate_cooldown_response, backend_id=None)
        if first_selection.insufficient_credit_capacity:
            return await record_and_return(
                api_error(
                    503,
                    "No backend has sufficient estimated credit capacity",
                    "insufficient_credit_capacity",
                ),
                backend_id=None,
            )
        if first_selection.rate_limit_unavailable:
            return await record_and_return(
                api_error(
                    429,
                    "Configured quota limits cannot accommodate the request",
                    "rate_limit_exhausted",
                ),
                backend_id=None,
            )
        return await record_and_return(
            api_error(
                503,
                "No active backend available for the requested model",
                "upstream_error",
            ),
            backend_id=None,
        )

    first_backend_id = first_selection.backend_id
    active_quota_attempt = first_selection.quota_attempt_id or request_id
    quota_uncertain = False
    possible_dispatch = False
    quota_finalization_attempted = False
    active_backend = first_backend_id
    reservation_closed_or_transferred = False
    credit_finalization_attempted = False
    original_finalize = finalize_non_streaming_credit
    # Anchor the absolute deadline at the initial reservation: both backend
    # attempts (including failover) share it, so neither outlives the
    # reservation their settlement closes.

    async def finalize_credit(**kwargs: Any) -> Any:
        nonlocal credit_finalization_attempted, quota_finalization_attempted
        credit_finalization_attempted = True
        quota_finalization_attempted = True
        if getattr(settings, "rate_limit_backend", "memory") == "table":
            kwargs["quota_attempt_id"] = active_quota_attempt
        return await original_finalize(**kwargs)

    async def settle_billable(result: BackendRequestResult, backend_id: str) -> None:
        nonlocal credit_finalization_attempted, reservation_closed_or_transferred
        credit_finalization_attempted = True
        reservation_closed_or_transferred = True
        cost = result.settlement_cost_usd
        input_tokens = result.settlement_input_tokens
        # Cleanup callbacks retain primitive facts, never a potentially large
        # generated-artifact response through their task/callback lifetime.
        del result

        async def credit() -> None:
            await credit_store.finalize_request(
                request_id,
                backend_id=backend_id,
                charge_reserved=True,
                charged_cost_usd=cost,
            )
            if azure_intake is not None and azure_intake.prepared is not None:
                azure_intake.financially_finalized()

        operations: list[Any] = [credit]
        if rate_limit_store is not None:
            operations.append(
                lambda: rate_limit_store.finalize_request(
                    active_quota_attempt, actual_input_tokens=input_tokens
                )
            )
        await protected_cleanup(operations)

    finalize_non_streaming_credit = finalize_credit

    try:
        possible_dispatch = True
        if azure_intake is not None and azure_intake.prepared is not None:
            azure_intake.begin_backend(first_backend_id)
        first_result = await _execute_backend_with_deadline(
            execute_backend,
            first_backend_id,
            deadline_monotonic=reservation_deadline,
            quota_attempt_id=active_quota_attempt,
            settings=settings,
            model=model,
            operation=operation,
            body=body,
            api_error=api_error,
            azure_intake=azure_intake,
        )
        possible_dispatch = not first_result.confirmed_pre_dispatch
        await _record_combination_attempt(
            exclusion_store,
            metrics_store,
            backend_id=first_backend_id,
            operation=operation,
            stream_mode=stream_mode,
            result=first_result,
            ticket=first_selection.admission_ticket,
        )

        if not first_result.retryable_failure or prepared_continuation is not None:
            if first_result.confirmed_pre_dispatch and rate_limit_store is not None:
                await rate_limit_store.release_request(active_quota_attempt)
            if not isinstance(first_result.response, StreamingResponse):
                if bool(getattr(first_result, "force_charge", False)):
                    finalized_cost = getattr(first_result, "settlement_cost_usd", None)
                    await settle_billable(first_result, first_backend_id)
                    return await record_and_return(
                        first_result.response,
                        backend_id=first_backend_id,
                        actual_cost_usd=finalized_cost,
                    )
                finalized_cost = await finalize_non_streaming_credit(
                    request_id=request_id,
                    model=model,
                    settings=settings,
                    response=first_result.response,
                    backend_id=first_backend_id,
                )
                reservation_closed_or_transferred = True
                return await record_and_return(
                    first_result.response,
                    backend_id=first_backend_id,
                    actual_cost_usd=finalized_cost,
                )
            reservation_closed_or_transferred = True
            return await record_and_return(first_result.response, backend_id=first_backend_id)

        # Release the first backend's credit reservation without debiting spend
        # before branching into the second partition. The second selection
        # creates an independent reservation; without this release the first
        # partition's req-* row would orphan until the reaper runs.
        credit_finalization_attempted = True

        async def finalize_first_credit() -> None:
            try:
                await credit_store.finalize_request(
                    request_id,
                    backend_id=first_backend_id,
                    charge_reserved=bool(first_result.force_charge),
                    charged_cost_usd=first_result.settlement_cost_usd
                    if first_result.force_charge
                    else None,
                )
            except TypeError as exc:
                if "backend_id" not in str(exc):
                    raise
                await credit_store.finalize_request(
                    request_id,
                    charge_reserved=bool(first_result.force_charge),
                    charged_cost_usd=first_result.settlement_cost_usd
                    if first_result.force_charge
                    else None,
                )
            if azure_intake is not None and azure_intake.prepared is not None:
                azure_intake.financially_finalized()

        if azure_intake is not None and azure_intake.prepared is not None:
            await protected_cleanup([finalize_first_credit])
        else:
            await finalize_first_credit()
        credit_finalization_attempted = False
        # Retain the dispatched first attempt's quota consumption: convert its
        # reservation into recorded usage so the failover admission for the
        # second attempt sees both attempts. Releasing here would let two
        # upstream dispatches share a single quota entry.
        if rate_limit_store is not None:
            try:
                failover_estimate = _request_estimate(
                    settings, model, operation, body, azure_intake
                )
            except Exception:
                failover_estimate = None
            quota_finalize = partial(
                rate_limit_store.finalize_request,
                active_quota_attempt,
                actual_input_tokens=failover_estimate.input_tokens
                if failover_estimate is not None
                else None,
            )
            if azure_intake is not None and azure_intake.prepared is not None:
                await protected_cleanup([quota_finalize])
            else:
                await quota_finalize()

        possible_dispatch = False
        quota_finalization_attempted = False
        second_selection = await select_candidate_backend(
            settings,
            model,
            operation=operation,
            body=body,
            request_id=request_id,
            health_store=health_store,
            credit_store=credit_store,
            logger=logger,
            rate_limit_store=rate_limit_store,
            excluded={first_backend_id},
            prepared_media=prepared_media,
            seal_context=seal_context,
            prepared_continuation=prepared_continuation,
            azure_intake=azure_intake,
            requested_model=effective_requested,
            is_alias=effective_is_alias,
            intake_deadline_monotonic=(
                reservation_deadline
                if azure_intake is not None and azure_intake.prepared is not None
                else intake_deadline_monotonic
            ),
            exclusion_store=exclusion_store,
        )
        second_backend_id = second_selection.backend_id
        if second_backend_id is not None:
            active_quota_attempt = second_selection.quota_attempt_id or request_id
        if second_backend_id is None:
            if second_selection.pricing_unavailable:
                await finalize_non_streaming_credit(
                    request_id=request_id,
                    model=model,
                    settings=settings,
                    response=first_result.response,
                    backend_id=first_backend_id,
                )
                reservation_closed_or_transferred = True
                return await record_and_return(
                    api_error(
                        503,
                        "Model pricing is unavailable for routing decisions",
                        "pricing_unavailable",
                    ),
                    backend_id=first_backend_id,
                )
            if (
                first_result.response.status_code >= 500
                and second_selection.insufficient_credit_capacity
            ):
                await finalize_non_streaming_credit(
                    request_id=request_id,
                    model=model,
                    settings=settings,
                    response=first_result.response,
                    backend_id=first_backend_id,
                )
                reservation_closed_or_transferred = True
                return await record_and_return(
                    api_error(
                        503,
                        "No backend has sufficient estimated credit capacity",
                        "insufficient_credit_capacity",
                    ),
                    backend_id=first_backend_id,
                )
            all_cooldown = await all_candidates_cooldown_response(
                settings,
                model,
                health_store=health_store,
                api_error=api_error,
            )
            if all_cooldown is not None:
                await finalize_non_streaming_credit(
                    request_id=request_id,
                    model=model,
                    settings=settings,
                    response=first_result.response,
                    backend_id=first_backend_id,
                )
                reservation_closed_or_transferred = True
                return await record_and_return(all_cooldown, backend_id=first_backend_id)
            candidate_cooldown_response = cooldown_exhausted_response(
                second_selection.candidates,
                second_selection.snapshots,
                api_error=api_error,
            )
            if candidate_cooldown_response is not None:
                await finalize_non_streaming_credit(
                    request_id=request_id,
                    model=model,
                    settings=settings,
                    response=first_result.response,
                    backend_id=first_backend_id,
                )
                reservation_closed_or_transferred = True
                return await record_and_return(
                    candidate_cooldown_response, backend_id=first_backend_id
                )
            if second_selection.rate_limit_unavailable:
                await finalize_non_streaming_credit(
                    request_id=request_id,
                    model=model,
                    settings=settings,
                    response=first_result.response,
                    backend_id=first_backend_id,
                )
                reservation_closed_or_transferred = True
                return await record_and_return(
                    api_error(
                        429,
                        "Configured quota limits cannot accommodate the request",
                        "rate_limit_exhausted",
                    ),
                    backend_id=first_backend_id,
                )
            finalized_cost = await finalize_non_streaming_credit(
                request_id=request_id,
                model=model,
                settings=settings,
                response=first_result.response,
                backend_id=first_backend_id,
            )
            reservation_closed_or_transferred = True
            return await record_and_return(
                first_result.response,
                backend_id=first_backend_id,
                actual_cost_usd=finalized_cost,
            )

        if not isinstance(first_result.response, StreamingResponse):
            await metrics_store.observe_request(
                model=model,
                backend=first_backend_id,
                status_code=first_result.response.status_code,
                latency_seconds=max(0.0, time.monotonic() - started_at),
                estimated_cost_usd=None,
            )

        possible_dispatch = True
        active_backend = second_backend_id
        if azure_intake is not None and azure_intake.prepared is not None:
            azure_intake.begin_backend(second_backend_id)
        second_result = await _execute_backend_with_deadline(
            execute_backend,
            second_backend_id,
            deadline_monotonic=reservation_deadline,
            quota_attempt_id=active_quota_attempt,
            settings=settings,
            model=model,
            operation=operation,
            body=body,
            api_error=api_error,
            azure_intake=azure_intake,
        )
        possible_dispatch = not second_result.confirmed_pre_dispatch
        await _record_combination_attempt(
            exclusion_store,
            metrics_store,
            backend_id=second_backend_id,
            operation=operation,
            stream_mode=stream_mode,
            result=second_result,
            ticket=second_selection.admission_ticket,
        )
        if second_result.confirmed_pre_dispatch and rate_limit_store is not None:
            await rate_limit_store.release_request(active_quota_attempt)
        if not isinstance(second_result.response, StreamingResponse):
            if bool(getattr(second_result, "force_charge", False)):
                finalized_cost = getattr(second_result, "settlement_cost_usd", None)
                await settle_billable(second_result, second_backend_id)
            else:
                finalized_cost = await finalize_non_streaming_credit(
                    request_id=request_id,
                    model=model,
                    settings=settings,
                    response=second_result.response,
                    backend_id=second_backend_id,
                )
            reservation_closed_or_transferred = True
            if second_result.retryable_failure:
                all_cooldown = await all_candidates_cooldown_response(
                    settings,
                    model,
                    health_store=health_store,
                    api_error=api_error,
                )
                if all_cooldown is not None:
                    return await record_and_return(all_cooldown, backend_id=second_backend_id)
            return await record_and_return(
                second_result.response,
                backend_id=second_backend_id,
                actual_cost_usd=finalized_cost,
            )
        reservation_closed_or_transferred = True
        return await record_and_return(second_result.response, backend_id=second_backend_id)
    except QuotaStoreError:
        quota_uncertain = True
        return await record_and_return(
            api_error(503, "Quota state could not be confirmed", "quota_store_unavailable"),
            backend_id=first_backend_id,
        )
    except CreditStoreError:
        credit_finalization_attempted = True
        return await record_and_return(
            api_error(503, "Credit state could not be confirmed", "credit_store_unavailable"),
            backend_id=first_backend_id,
        )
    finally:
        if azure_intake is not None and azure_intake.prepared is not None:
            possible_dispatch = azure_intake.possible_dispatch
        operations: list[Any] = []
        if exclusion_store is not None:
            operations.append(partial(exclusion_store.release, first_selection.admission_ticket))
            if "second_selection" in locals():
                operations.append(
                    partial(exclusion_store.release, second_selection.admission_ticket)
                )
        if not reservation_closed_or_transferred:
            if (
                not quota_uncertain
                and not quota_finalization_attempted
                and rate_limit_store is not None
            ):
                if possible_dispatch:
                    operations.append(
                        partial(
                            rate_limit_store.finalize_request,
                            active_quota_attempt,
                            **(
                                {"actual_input_tokens": azure_intake.settlement_input_tokens}
                                if azure_intake is not None and azure_intake.prepared is not None
                                else {}
                            ),
                        )
                    )
                else:
                    operations.append(
                        partial(rate_limit_store.release_request, active_quota_attempt)
                    )
            if not credit_finalization_attempted:
                operations.append(
                    partial(
                        credit_store.finalize_request,
                        request_id,
                        backend_id=active_backend,
                        charge_reserved=(
                            azure_intake.has_liability
                            if azure_intake is not None and azure_intake.prepared is not None
                            else possible_dispatch
                        ),
                        charged_cost_usd=(
                            azure_intake.uncertain_cost
                            if azure_intake is not None
                            and azure_intake.prepared is not None
                            and azure_intake.has_liability
                            else None
                        ),
                    )
                )
        if operations:
            try:
                await protected_cleanup(operations)
            except BaseException as cleanup_error:
                logger.warning("request_cleanup_failed", error_type=type(cleanup_error).__name__)
