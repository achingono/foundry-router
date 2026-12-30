"""Opt-in priced Azure tiers gate dispatch and preserve financial uncertainty."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import respx
import structlog
from fastapi import Response
from fastapi.testclient import TestClient
from pydantic import ValidationError

from foundry_router import main
from foundry_router.api import azure_intake_worker as worker
from foundry_router.api.azure_intake import AzureIntakePolicy
from foundry_router.config import Settings
from foundry_router.credit import (
    InMemoryCreditStore,
    estimate_request_cost,
    estimate_response_usage_cost,
)
from foundry_router.forwarding import _build_upstream_body, stream_response
from foundry_router.health import InMemoryHealthStore
from foundry_router.metrics import InMemoryMetricsStore
from foundry_router.ratelimit import InMemoryRateLimitStore
from foundry_router.routing import select_candidate_backend
from foundry_router.service_tiers import model_service_tiers, normalized_service_tier_body
from foundry_router.state import AzureTableCreditStore
from tests.integration.test_google_adapter_integration import _wire
from tests.unit.test_azure_intake import control, spooled
from tests.unit.test_state import FakeTableClient

POLICY = {"min_credit_reserve_usd": 0, "min_credit_reserve_percent": 0}
ABSENT = object()


def settings(*, priority=False, second=False, **changes):
    names = ["a", "b"] if second else ["a"]
    values = {
        "_env_file": None,
        "backends_json": json.dumps(
            {
                name: {
                    "endpoint": f"https://{name}.openai.azure.com",
                    "credential": "test-only",
                    "deployment": "physical",
                    "supported_operations": ["responses", "embeddings"],
                }
                for name in names
            }
        ),
        "models_json": json.dumps(
            {
                "logical": {
                    "backends": {name: 2 - i for i, name in enumerate(names)},
                    "azure_service_tiers": ["default", "priority"] if priority else ["default"],
                }
            }
        ),
        "model_aliases_json": '{"alias":"logical"}',
        "client_api_keys_json": '["client-key"]',
        "admin_api_keys_json": '["admin-key"]',
        # Synthetic component maxima 6 + 5 + 0.5; no cached discount is configured.
        "pricing_json": '{"logical":{"input_per_million":11.5,"output_per_million":20}}',
        "backend_cycle_start_day_json": json.dumps(dict.fromkeys(names, 1)),
        "backend_cycle_allowance_usd_json": json.dumps(dict.fromkeys(names, 100)),
        "backend_initial_estimated_remaining_usd_json": json.dumps(dict.fromkeys(names, 100)),
        "min_credit_reserve_usd": 0,
        "min_credit_reserve_percent": 0,
        "retry_attempts": 1,
    }
    return Settings(**{**values, **changes})


def wired(monkeypatch, value):
    _wire(monkeypatch, value)
    monkeypatch.setattr(main, "_credit_store", InMemoryCreditStore())
    monkeypatch.setattr(main, "_health_store", InMemoryHealthStore())
    monkeypatch.setattr(main, "_metrics_store", InMemoryMetricsStore())
    monkeypatch.setattr(main, "_rate_limit_store", InMemoryRateLimitStore())


def success(tier=ABSENT, *, input_tokens=10):
    data = {
        "id": "response-test",
        "object": "response",
        "status": "completed",
        "usage": {
            "input_tokens": input_tokens,
            "input_tokens_details": {"cached_tokens": input_tokens},
            "output_tokens": 1,
        },
    }
    if tier is not ABSENT:
        data["service_tier"] = tier
    return data


def body(tier=ABSENT, *, stream=False):
    data = {"model": "alias", "input": "synthetic", "max_output_tokens": 8, "stream": stream}
    if tier is not ABSENT:
        data["service_tier"] = tier
    return data


@pytest.mark.parametrize("tiers", [[], ["priority"], ["default", "default"], ["auto"], [None]])
def test_invalid_policy_is_rejected(tiers):
    with pytest.raises(ValidationError):
        settings(
            models_json=json.dumps(
                {"logical": {"backends": {"a": 1}, "azure_service_tiers": tiers}}
            )
        )


@pytest.mark.parametrize("provider", ["openai_compatible", "azure_anthropic", "google_ai_studio"])
def test_azure_policy_cannot_affect_other_providers(provider):
    with pytest.raises(ValidationError, match="Azure Foundry-only"):
        settings(
            backends_json=json.dumps(
                {
                    "a": {
                        "provider": provider,
                        "endpoint": "https://example.test",
                        "credential": "test-only",
                        "deployment": "physical",
                    }
                }
            )
        )


@pytest.mark.parametrize("tier", [ABSENT, "auto", "default", "priority"])
def test_normalization_copies_request_and_preserves_explicit_priority(tier):
    value = settings(priority=True, second=True)
    original = body(tier)
    before = dict(original)
    normalized = normalized_service_tier_body(original, model_service_tiers(value, "logical"))
    assert original == before and normalized is not original
    assert normalized["service_tier"] == ("priority" if tier == "priority" else "default")
    # The same caller body is reused for each backend and is never mutated.
    canonical = {**original, "model": "logical"}
    for backend in ("a", "b"):
        upstream = _build_upstream_body(value, backend, "responses", canonical)
        assert upstream["service_tier"] == normalized["service_tier"]
    assert canonical == {**before, "model": "logical"}


@respx.mock
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("tier", [None, "standard", "flex", True, 1, [], {}, "priority"])
def test_alias_unpriced_tier_rejected_before_any_admission_or_egress(monkeypatch, stream, tier):
    value = settings()
    wired(monkeypatch, value)
    main._credit_store.sync_from_settings = AsyncMock()
    route = respx.post("https://a.openai.azure.com/openai/v1/responses")
    response = TestClient(main.app).post(
        "/openai/v1/responses", headers={"api-key": "client-key"}, json=body(tier, stream=stream)
    )
    assert response.status_code == 422
    assert response.json()["error"]["type"] == "unsupported_service_tier"
    assert not route.called and main._credit_store.sync_from_settings.call_count == 0


@respx.mock
@pytest.mark.parametrize("tier", [ABSENT, "auto", "default", "priority"])
@pytest.mark.parametrize("stream", [False, True])
def test_alias_supported_tier_is_normalized_on_real_wire(monkeypatch, tier, stream):
    value = settings(priority=True)
    wired(monkeypatch, value)
    if stream:
        data = (
            b"data: "
            + json.dumps({"type": "response.completed", "response": success("default")}).encode()
            + b"\n\n"
        )
        upstream = httpx.Response(200, content=data, headers={"content-type": "text/event-stream"})
    else:
        upstream = httpx.Response(200, json=success("default"))
    route = respx.post("https://a.openai.azure.com/openai/v1/responses").mock(return_value=upstream)
    response = TestClient(main.app).post(
        "/openai/v1/responses", headers={"api-key": "client-key"}, json=body(tier, stream=stream)
    )
    assert response.status_code == 200 and route.call_count == 1
    sent = json.loads(route.calls[0].request.content)
    assert sent["model"] == "physical"
    assert sent["service_tier"] == ("priority" if tier == "priority" else "default")
    snapshot = asyncio.run(main._credit_store.live_snapshot(["a"], **POLICY))["a"]
    assert snapshot.debited_usd_total == pytest.approx(0.000135)


@respx.mock
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("tier", [ABSENT, None, "flex", "priority"])
def test_unexpected_or_missing_response_tier_retains_reservation(monkeypatch, stream, tier):
    value = settings()
    wired(monkeypatch, value)
    request = body(stream=stream)
    estimate = estimate_request_cost(
        model="logical",
        operation="responses",
        body={**request, "model": "logical"},
        pricing=value.pricing,
        settings=value,
    )
    if stream:
        data = (
            b"data: "
            + json.dumps({"type": "response.completed", "response": success(tier)}).encode()
            + b"\n\n"
        )
        upstream = httpx.Response(200, content=data, headers={"content-type": "text/event-stream"})
    else:
        upstream = httpx.Response(200, json=success(tier))
    respx.post("https://a.openai.azure.com/openai/v1/responses").mock(return_value=upstream)
    with structlog.testing.capture_logs() as events:
        response = TestClient(main.app).post(
            "/openai/v1/responses", headers={"api-key": "client-key"}, json=request
        )
    assert response.status_code == 200
    snapshot = asyncio.run(main._credit_store.live_snapshot(["a"], **POLICY))["a"]
    assert snapshot.debited_usd_total == pytest.approx(estimate.estimated_cost_usd)
    evidence = [event for event in events if event["event"] == "service_tier_unverified"]
    assert evidence and evidence[0]["reason"] in {"missing", "unsupported"}
    assert "flex" not in json.dumps(evidence)


@respx.mock
def test_failover_preserves_priority_and_checks_second_candidate(monkeypatch):
    value = settings(priority=True, second=True)
    wired(monkeypatch, value)
    first = respx.post("https://a.openai.azure.com/openai/v1/responses").mock(
        return_value=httpx.Response(503, json={})
    )
    second = respx.post("https://b.openai.azure.com/openai/v1/responses").mock(
        return_value=httpx.Response(200, json=success("default"))
    )
    response = TestClient(main.app).post(
        "/openai/v1/responses", headers={"api-key": "client-key"}, json=body("priority")
    )
    assert response.status_code == 200 and first.call_count == second.call_count == 1
    assert all(
        json.loads(route.calls[0].request.content)["service_tier"] == "priority"
        for route in (first, second)
    )
    assert (
        asyncio.run(main._credit_store.live_snapshot(["a"], **POLICY))["a"].debited_usd_total == 0
    )
    assert asyncio.run(main._credit_store.live_snapshot(["b"], **POLICY))[
        "b"
    ].debited_usd_total == pytest.approx(0.000135)


async def test_selection_rejects_unpriced_tier_even_when_executed_without_api():
    value = settings(second=True)
    credit = SimpleNamespace(sync_from_settings=AsyncMock())
    health = SimpleNamespace(snapshot_backend_health=AsyncMock())
    selected = await select_candidate_backend(
        value,
        "logical",
        operation="responses",
        body={"service_tier": "priority"},
        request_id="r",
        credit_store=credit,
        health_store=health,
        logger=SimpleNamespace(),
        excluded={"a"},
    )
    assert selected.feature_rejection.code == "unsupported_service_tier"
    assert credit.sync_from_settings.call_count == health.snapshot_backend_health.call_count == 0


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("tier", [ABSENT, "auto", "default", None, "priority"])
async def test_isolated_azure_intake_binds_tier_policy_and_normalizes_copy(tmp_path, native, tier):
    value = settings(
        azure_intake_child_address_space_bytes=8 * 1024 * 1024 * 1024,
        azure_max_request_body_bytes=5 * 1024 * 1024,
    )
    snapshot = AzureIntakePolicy.from_settings(value, native_only=native)
    snapshot, _manager, lease, raw = await spooled(tmp_path, body(tier), snapshot)
    reply = worker.run(control(lease, snapshot), lease.input_path, lease.output_path)
    if tier is None or tier == "priority":
        assert reply.error.code == "unsupported_service_tier"
    else:
        assert reply.prepared.model == "logical"
        lease.prepared = reply.prepared
        encoded = worker.run(
            control(lease, snapshot, backend="a"), lease.input_path, lease.output_path
        )
        assert encoded.attempt is not None
        sent = json.loads(lease.output_path.read_bytes())
        assert sent["service_tier"] == "default"
        assert lease.input_path.read_bytes() == raw
    assert await lease.close()


@pytest.mark.parametrize("table", [False, True])
async def test_stream_unpriced_tier_latches_across_later_priced_usage(table):
    value = settings()
    store = AzureTableCreditStore(FakeTableClient()) if table else InMemoryCreditStore()
    await store.sync_from_settings(value)
    assert await store.try_assign_reservation("r", "a", 1, **POLICY)
    first = (
        b"data: "
        + json.dumps({"type": "response.created", "response": {"service_tier": "flex"}}).encode()
        + b"\n\n"
    )
    terminal = (
        b"data: "
        + json.dumps({"type": "response.completed", "response": success("default")}).encode()
        + b"\n\n"
    )

    async def chunks():
        yield terminal[:27]
        yield terminal[27:]

    output = [
        part
        async for part in stream_response(
            chunks(),
            first,
            SimpleNamespace(__aexit__=AsyncMock()),
            request_id="r",
            backend_id="a",
            cooldown_seconds=1,
            model="logical",
            pricing=value.pricing,
            status_code=200,
            set_backend_cooldown=AsyncMock(),
            credit_store=store,
            metrics_store=InMemoryMetricsStore(),
            allowed_service_tiers=("default",),
        )
    ]
    assert output == [first, terminal[:27], terminal[27:]]
    assert (await store.live_snapshot(["a"], **POLICY))["a"].debited_usd_total == 1


def test_composite_input_price_charges_all_input_without_cache_discount_and_above_reserve():
    value = settings()
    response = Response(
        content=json.dumps(success("default", input_tokens=1000)), media_type="application/json"
    )
    actual = estimate_response_usage_cost(
        response, "logical", value.pricing, allowed_service_tiers=("default",)
    )
    assert actual == pytest.approx(0.01152)
    # Cached component reporting does not discount the composite configuration.
    assert value.pricing["logical"].cached_input_per_million is None


@respx.mock
def test_embeddings_do_not_inherit_responses_service_tier_policy(monkeypatch):
    value = settings()
    wired(monkeypatch, value)
    route = respx.post(
        "https://a.openai.azure.com/openai/deployments/physical/embeddings?api-version=2025-04-01-preview"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "object": "list",
                "data": [{"index": 0, "embedding": [0.1]}],
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            },
        )
    )
    response = TestClient(main.app).post(
        "/openai/v1/embeddings",
        headers={"api-key": "client-key"},
        json={"model": "alias", "input": "synthetic"},
    )
    assert response.status_code == 200 and route.called
    assert "service_tier" not in json.loads(route.calls[0].request.content)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("table", [False, True])
async def test_prepared_unpriced_tier_retains_full_multiattempt_reservation(stream, table):
    from foundry_router.forwarding import BackendRequestResult, _prepared_result

    value = settings()
    store = AzureTableCreditStore(FakeTableClient()) if table else InMemoryCreditStore()
    await store.sync_from_settings(value)
    # Prepared intake can reserve multiple attempts; do not reduce this to one estimate.
    assert await store.try_assign_reservation("r", "a", 6, **POLICY)
    intake = SimpleNamespace(
        prepared=SimpleNamespace(model="logical"),
        backend="a",
        policy=SimpleNamespace(
            document=SimpleNamespace(
                models={
                    "logical": SimpleNamespace(
                        price=value.pricing["logical"], azure_service_tiers=("default",)
                    )
                },
                backends={"a": SimpleNamespace(provider="azure_foundry")},
            )
        ),
        estimate=SimpleNamespace(estimated_cost_usd=3, input_tokens=10),
        prior_uncertain_cost=0,
        uncertain_cost=3,
        succeeded=Mock(),
        financially_finalized=Mock(),
    )
    if stream:
        terminal = (
            b"data: "
            + json.dumps({"type": "response.completed", "response": success("flex")}).encode()
            + b"\n\n"
        )

        async def chunks():
            yield terminal

        _ = [
            part
            async for part in stream_response(
                chunks(),
                b": keepalive\n\n",
                SimpleNamespace(__aexit__=AsyncMock()),
                request_id="r",
                backend_id="a",
                cooldown_seconds=1,
                model="logical",
                pricing=value.pricing,
                status_code=200,
                set_backend_cooldown=AsyncMock(),
                credit_store=store,
                metrics_store=InMemoryMetricsStore(),
                azure_intake=intake,
                allowed_service_tiers=("default",),
            )
        ]
    else:
        result = _prepared_result(
            intake,
            BackendRequestResult(
                Response(content=json.dumps(success("flex")), media_type="application/json"), False
            ),
        )
        assert result.force_charge and result.settlement_cost_usd is None
        await store.finalize_request(
            "r", charge_reserved=result.force_charge, charged_cost_usd=result.settlement_cost_usd
        )
    assert (await store.live_snapshot(["a"], **POLICY))["a"].debited_usd_total == 6


@pytest.mark.parametrize("stream", [False, True])
async def test_direct_forwarding_rejects_alias_unpriced_tier_before_egress(stream):
    from foundry_router.api.common import api_error
    from foundry_router.forwarding import (
        forward_non_streaming_with_retries,
        forward_streaming_with_retries,
    )

    backend = SimpleNamespace(request_backend=AsyncMock(), stream_backend=Mock())
    kwargs = {
        "settings": settings(),
        "backend_id": "a",
        "headers": {},
        "body": body("priority"),
        "get_backend_client": lambda: backend,
        "set_backend_active": AsyncMock(),
        "set_backend_cooldown": AsyncMock(),
        "sleep": AsyncMock(),
        "api_error": api_error,
    }
    if stream:
        result = await forward_streaming_with_retries(
            **kwargs, request_id="r", credit_store=AsyncMock(), metrics_store=AsyncMock()
        )
    else:
        result = await forward_non_streaming_with_retries(**kwargs, operation="responses")
    assert result.response.status_code == 422 and result.confirmed_pre_dispatch
    assert backend.request_backend.call_count == backend.stream_backend.call_count == 0


@pytest.mark.parametrize("prepared", [False, True])
@pytest.mark.parametrize("table", [False, True])
@pytest.mark.parametrize(
    "case",
    [
        "keepalive",
        "tier_only",
        "partial_usage",
        "malformed",
        "discarded",
        "truncated",
        "http_error",
        "cancelled",
        "closed",
        "clean",
    ],
)
async def test_policy_stream_requires_priced_terminal_usage_and_clean_eof(prepared, table, case):
    from foundry_router.forwarding import MAX_SSE_EVENT_BUFFER_BYTES

    value = settings()
    store = AzureTableCreditStore(FakeTableClient()) if table else InMemoryCreditStore()
    await store.sync_from_settings(value)
    assert await store.try_assign_reservation("r", "a", 6, **POLICY)
    intake = (
        SimpleNamespace(
            estimate=SimpleNamespace(estimated_cost_usd=3, input_tokens=10),
            prior_uncertain_cost=0,
            uncertain_cost=3,
            succeeded=Mock(),
            financially_finalized=Mock(),
        )
        if prepared
        else None
    )
    terminal = (
        b"data: "
        + json.dumps({"type": "response.completed", "response": success("default")}).encode()
        + b"\n\n"
    )
    first = (
        terminal if case in {"http_error", "cancelled", "closed", "clean"} else b": keepalive\n\n"
    )

    async def chunks():
        if case == "tier_only":
            yield b'data: {"type":"response.created","response":{"service_tier":"default"}}\n\n'
        elif case == "partial_usage":
            yield (
                b"data: "
                + json.dumps(
                    {"type": "response.in_progress", "response": success("default")}
                ).encode()
                + b"\n\n"
            )
        elif case == "malformed":
            yield b"data: {broken-json}\n\n"
            yield terminal
        elif case == "discarded":
            yield b"data: " + b"x" * (MAX_SSE_EVENT_BUFFER_BYTES + 10) + b"\n\n"
            yield terminal
        elif case == "truncated":
            yield terminal[:-2]
        elif case == "http_error":
            raise httpx.ReadError("synthetic transport failure")
        elif case == "cancelled":
            raise asyncio.CancelledError()

    metrics = InMemoryMetricsStore()
    context = SimpleNamespace(__aexit__=AsyncMock())
    generator = stream_response(
        chunks(),
        first,
        context,
        request_id="r",
        backend_id="a",
        cooldown_seconds=1,
        model="logical",
        pricing=value.pricing,
        status_code=200,
        set_backend_cooldown=AsyncMock(),
        credit_store=store,
        metrics_store=metrics,
        azure_intake=intake,
        allowed_service_tiers=("default",),
    )
    if case == "closed":
        assert await anext(generator) == first
        await generator.aclose()
    elif case == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            _ = [part async for part in generator]
    else:
        output = [part async for part in generator]
        assert output[0] == first
    after = (await store.live_snapshot(["a"], **POLICY))["a"]
    assert after.debited_usd_total == pytest.approx(0.000135 if case == "clean" else 6)
    assert after.active_reservations == 0
    assert context.__aexit__.call_count == 1
