"""Selected-currency accounting cannot reinterpret legacy financial state."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import structlog
from fastapi import FastAPI
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from pydantic import ValidationError

from foundry_router.api.routes.admin import build_router
from foundry_router.auth import verify_admin_auth
from foundry_router.config import Settings
from foundry_router.credit import InMemoryCreditStore
from foundry_router.credit_groups import CreditStoreError
from foundry_router.currency import currency_view
from foundry_router.logging import get_logger, setup_logging
from foundry_router.metrics import InMemoryMetricsStore
from foundry_router.metrics.completion import CompletionEventSink
from foundry_router.metrics.otlp import OtlpMetricsStore
from foundry_router.reconciliation.azure_cost import AzureCostManagementProvider
from foundry_router.reconciliation.cost_types import cost_policy_fingerprint
from foundry_router.state import AzureTableCreditStore, TableEntityCreditStoreError
from tests.unit.test_azure_cost_reconciliation import RESOURCE, SCOPE, Credential, response
from tests.unit.test_completion_metrics import CapturingDispatcher
from tests.unit.test_credit_recovery import expire
from tests.unit.test_state import FakeTableClient

POLICY = {"min_credit_reserve_usd": 15, "min_credit_reserve_percent": 5}


def config(currency="CAD", **changes):
    values = {
        "_env_file": None,
        "backends_json": json.dumps(
            {
                "b": {
                    "endpoint": "https://example.openai.azure.com",
                    "credential": "test-only",
                    "deployment": "model",
                    "credit_group": "account",
                }
            }
        ),
        "models_json": '{"m":{"backends":{"b":1}}}',
        "client_api_keys_json": '["client"]',
        "admin_api_keys_json": '["admin"]',
        "backend_cycle_start_day_json": '{"account":1}',
        "accounting_currency": currency,
        "pricing_json": json.dumps(
            {
                "m": {
                    "currency": currency,
                    "input_per_million": 2,
                    "output_per_million": 10,
                    "cached_input_per_million": 0.2,
                }
            }
        ),
        "min_credit_reserve_amount": 15,
        "backend_cycle_allowance_amount_json": '{"account":100}',
        "backend_initial_estimated_remaining_amount_json": '{"account":20}',
        "reconciliation_overrides_amount_json": "{}",
    }
    return Settings(**{**values, **changes})


def test_explicit_currency_and_neutral_settings_do_not_treat_defaults_as_inputs():
    value = config()
    assert value.min_credit_reserve_usd == 15
    assert value.backend_cycle_allowance_usd == {"account": 100}
    assert value.backend_initial_estimated_remaining_usd == {"account": 20}
    assert "min_credit_reserve_usd" not in value.model_fields_set
    assert value.pricing["m"].currency == "CAD"
    assert Settings.model_validate(value) is value


@pytest.mark.parametrize(
    "legacy",
    [
        "min_credit_reserve_usd",
        "backend_cycle_allowance_usd_json",
        "backend_initial_estimated_remaining_usd_json",
        "reconciliation_overrides_usd_json",
    ],
)
@pytest.mark.parametrize("currency", ["USD", "CAD"])
def test_explicit_legacy_setting_conflicts_with_neutral_or_cad(currency, legacy):
    with pytest.raises(ValidationError, match="Legacy USD"):
        config(currency, **{legacy: 10 if legacy == "min_credit_reserve_usd" else "{}"})


def test_explicit_legacy_environment_is_rejected(monkeypatch):
    monkeypatch.setenv("FOUNDRY_MIN_CREDIT_RESERVE_USD", "10")
    with pytest.raises(ValidationError, match="Legacy USD"):
        config()


@pytest.mark.parametrize(
    "changes",
    [
        {"min_credit_reserve_amount": None},
        {"backend_cycle_allowance_amount_json": None},
        {"backend_initial_estimated_remaining_amount_json": None},
        {"pricing_json": '{"m":{"input_per_million":2,"output_per_million":10}}'},
        {
            "credit_group_reserves_json": '{"account":{"min_credit_reserve_usd":15,"min_credit_reserve_percent":5}}'
        },
    ],
)
def test_cad_requires_explicit_currency_semantics(changes):
    with pytest.raises(ValidationError):
        config(**changes)


def test_cad_group_reserve_uses_neutral_amount_field():
    value = config(
        credit_group_reserves_json='{"account":{"min_credit_reserve_amount":17,"min_credit_reserve_percent":5}}'
    )
    assert value.resolve_reserve_policy("account").min_credit_reserve_usd == 17


@pytest.mark.parametrize("table", [False, True])
async def test_cad_admission_settlement_recovery_and_currency_reuse(table):
    client = FakeTableClient()
    store = AzureTableCreditStore(client, currency="CAD") if table else InMemoryCreditStore()
    await store.sync_from_settings(config())
    assert not await store.try_assign_reservation("too-large", "b", 6, **POLICY)
    assert await store.try_assign_reservation("paid", "b", 3, **POLICY)
    await store.finalize_request("paid", charge_reserved=True, charged_cost_usd=2)
    assert await store.try_assign_reservation("expired", "b", 2, **POLICY)
    await expire(store)
    await expire(store)
    value = (await store.live_snapshot(["account"], **POLICY))["account"]
    assert value.estimated_remaining_usd == 16
    assert value.debited_usd_total == 4
    assert value.recovered_debit_usd_total == 2
    assert value.reserved_inflight_usd == 0
    with pytest.raises(CreditStoreError, match="currency"):
        await store.sync_from_settings(config("USD"))
    if table:
        row = client.entities[("account", "balance")]
        assert row["currency"] == "CAD" and row["schema_version"] == 2
        assert row["estimated_remaining_amount"] == 16
        assert not any("_usd" in key for key in row)
        restarted = AzureTableCreditStore(client, currency="CAD")
        await restarted.sync_from_settings(config())
        assert (await restarted.live_snapshot(["account"], **POLICY))[
            "account"
        ].estimated_remaining_usd == 16


async def test_cad_concurrent_instances_share_reservations_and_preserve_on_restart():
    client = FakeTableClient()
    stores = [AzureTableCreditStore(client, currency="CAD") for _ in range(2)]
    await asyncio.gather(*(store.sync_from_settings(config()) for store in stores))
    accepted = await asyncio.gather(
        *(store.try_assign_reservation(f"r{i}", "b", 3, **POLICY) for i, store in enumerate(stores))
    )
    assert sum(accepted) == 1
    row = client.entities[("account", "balance")]
    assert row["reserved_inflight_amount"] == 3
    third = AzureTableCreditStore(client, currency="CAD")
    await third.sync_from_settings(config())
    assert client.entities[("account", "balance")]["reserved_inflight_amount"] == 3


@pytest.mark.parametrize("currency,other", [("CAD", "USD"), ("USD", "CAD")])
async def test_table_cannot_adopt_other_currency_ledger(currency, other):
    client = FakeTableClient()
    await AzureTableCreditStore(client, currency=other).sync_from_settings(config(other))
    before = dict(client.entities[("account", "balance")])
    with pytest.raises(TableEntityCreditStoreError):
        await AzureTableCreditStore(client, currency=currency).sync_from_settings(config(currency))
    assert client.entities[("account", "balance")] == before


async def test_cad_settlement_intent_is_versioned_and_replay_safe():
    client = FakeTableClient()
    store = AzureTableCreditStore(client, currency="CAD", retry_backoff_ms=0)
    await store.sync_from_settings(config())
    assert await store.try_assign_reservation("r", "b", 3, **POLICY)
    original = client.try_batch_transaction
    captured = []

    async def fail_final(ops):
        captured.extend(dict(op.entity) for op in ops if op.entity)
        if any(op.operation == "Delete" for op in ops):
            raise ConnectionError("synthetic unavailable")
        return await original(ops)

    client.try_batch_transaction = fail_final
    with pytest.raises(CreditStoreError):
        await store.finalize_request("r", charge_reserved=True, charged_cost_usd=2)
    intent = client.entities[("account", "req-r")]
    assert intent["settlement_charge_amount"] == 2
    assert intent["currency"] == "CAD" and intent["schema_version"] == 2
    assert not any("_usd" in key for key in intent)
    client.try_batch_transaction = original
    await store.finalize_request("r", charge_reserved=True, charged_cost_usd=1)
    assert client.entities[("account", "balance")]["estimated_remaining_amount"] == 18


async def test_mismatched_reservation_never_finalizes_or_recovers():
    client = FakeTableClient()
    store = AzureTableCreditStore(client, currency="CAD")
    await store.sync_from_settings(config())
    assert await store.try_assign_reservation("r", "b", 3, **POLICY)
    client.entities[("account", "req-r")]["currency"] = "USD"
    with pytest.raises(TableEntityCreditStoreError, match="currency"):
        await store.finalize_request("r", charge_reserved=True, charged_cost_usd=2)
    assert client.entities[("account", "balance")]["estimated_remaining_amount"] == 20
    with pytest.raises(TableEntityCreditStoreError, match="currency"):
        await expire(store)


async def test_cad_admin_and_metrics_have_no_usd_monetary_fields():
    value = config()
    store = InMemoryCreditStore()
    await store.sync_from_settings(value)
    metrics = InMemoryMetricsStore("CAD")
    health = SimpleNamespace(snapshot_backend_health=AsyncMock(return_value={}))
    app = FastAPI()
    app.dependency_overrides[verify_admin_auth] = lambda: True
    app.include_router(
        build_router(
            load_settings_fn=lambda: value,
            health_store=health,
            credit_store=store,
            metrics_store=metrics,
            reconciliation_status_snapshot=dict,
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        status = (await client.get("/admin/status")).json()
        text = (await client.get("/metrics")).text
    assert status["accounting_currency"] == "CAD"
    assert status["credit_groups"]["account"]["live"]["estimated_remaining_cad"] == 20
    assert "_usd" not in json.dumps(status)
    assert "foundry_router_credit_group_available_cad" in text
    assert "_usd" not in text


async def test_cad_metrics_preserve_labels_and_otlp_unit():
    metrics = InMemoryMetricsStore("CAD")
    await metrics.observe_request(
        model="model_usd",
        backend="backend_usd",
        status_code=200,
        latency_seconds=0.1,
        estimated_cost_usd=2,
    )
    text = await metrics.render_prometheus(
        backend_health_states={}, backend_available_credit_usd={}
    )
    assert 'model="model_usd"' in text and 'backend="backend_usd"' in text
    assert "foundry_router_estimated_cost_cad_total" in text
    reader = InMemoryMetricReader()
    value = config(
        telemetry_enabled=True, telemetry_endpoint="https://collector.example.test/v1/metrics"
    )
    otlp = OtlpMetricsStore(value, reader=reader)
    await otlp.observe_request(
        model="m", backend="b", status_code=200, latency_seconds=0.1, estimated_cost_usd=2
    )
    data = reader.get_metrics_data()
    rows = [m for r in data.resource_metrics for s in r.scope_metrics for m in s.metrics]
    cost = next(m for m in rows if m.name == "foundry_router_estimated_cost_cad_total")
    assert cost.unit == "CAD"
    await otlp.shutdown()


def test_cad_completion_schema_and_structured_log(capsys):
    dispatcher = CapturingDispatcher()
    sink = CompletionEventSink(config(), dispatcher=dispatcher)
    sink.observe(model="m", backend="b", status_code=200, latency_seconds=0.1, estimated_cost_usd=2)
    row = dispatcher.payloads[0]
    assert row["schema_version"] == 2 and row["currency"] == "CAD"
    assert row["estimated_cost"] == 2 and "estimated_cost_usd" not in row
    previous = structlog.get_config()
    try:
        setup_logging("INFO", "CAD")
        get_logger("currency-test").info("routing_decision", estimated_request_cost_usd=2)
        record = json.loads(capsys.readouterr().out.strip())
        assert record["estimated_request_cost_cad"] == 2
        assert "_usd" not in json.dumps(record)
    finally:
        structlog.configure(**previous)


async def test_cad_billing_reconciliation_does_not_fetch_fx_and_binds_currency():
    value = config(
        reconciliation_provider="azure_cost_management",
        cost_management_groups_json=json.dumps(
            {"account": {"scope": SCOPE, "resource_ids": [RESOURCE]}}
        ),
        cost_management_subscription_currencies_json=json.dumps({SCOPE.split("/")[2]: "CAD"}),
    )

    def handle(_request):
        data = response(cost=20)
        data["properties"]["rows"][0][0] = "CAD"
        return httpx.Response(200, json=data)

    provider = AzureCostManagementProvider(
        credential=Credential(), transport=httpx.MockTransport(handle)
    )
    result = await provider.fetch_remaining_credit(value)
    assert result.exchange_rate is None
    assert result.ceilings[0].currency == "CAD" and result.ceilings[0].remaining_usd == 80
    old = cost_policy_fingerprint(value, "account")
    value.accounting_currency = "USD"
    assert cost_policy_fingerprint(value, "account") != old
    assert not result.ceilings[0].matches(
        value,
        SimpleNamespace(
            cycle_start_utc=result.ceilings[0].cycle_start_utc,
            cycle_start_day=1,
            cycle_allowance_usd=100,
        ),
    )
    await provider.close()


def test_currency_view_changes_keys_not_identifier_values():
    assert currency_view({"estimated_cost_usd": 2, "model": "model_usd"}, "CAD") == {
        "estimated_cost_cad": 2,
        "model": "model_usd",
    }


def test_cad_settings_serialize_only_selected_currency_and_roundtrip():
    value = config()
    result = value.model_dump()
    assert not any("_usd" in key for key in result)
    assert result["min_credit_reserve_amount"] == 15
    assert Settings(**{**result, "_env_file": None}).accounting_currency == "CAD"


def test_currency_view_preserves_monetary_looking_identifiers():
    view = currency_view(
        {
            "models": {"model_usd": {"backends": {"backend_usd": 1}}},
            "credit_groups": {"account_usd": {"available_credit_usd": 2}},
        },
        "CAD",
    )
    assert view["models"]["model_usd"]["backends"] == {"backend_usd": 1}
    assert view["credit_groups"]["account_usd"]["available_credit_cad"] == 2


@pytest.mark.parametrize("table", [False, True])
@pytest.mark.parametrize("terminal", [False, True])
async def test_cad_stream_settlement_preserves_sse_and_selected_currency(table, terminal):
    from foundry_router.forwarding import stream_response

    store = (
        AzureTableCreditStore(FakeTableClient(), currency="CAD") if table else InMemoryCreditStore()
    )
    value = config()
    await store.sync_from_settings(value)
    assert await store.try_assign_reservation("r", "b", 3, **POLICY)
    first = b'data: {"type":"response.output_text.delta","delta":"synthetic"}\n\n'
    event = (
        b'data: {"type":"response.completed","response":{"usage":{"input_tokens":1000,'
        b'"input_tokens_details":{"cached_tokens":800},"output_tokens":20}}}\r\n\r\n'
    )
    pieces = [event[:37], event[37:]] if terminal else []

    async def chunks():
        for piece in pieces:
            yield piece

    metrics = InMemoryMetricsStore("CAD")
    actual = [
        chunk
        async for chunk in stream_response(
            chunks(),
            first,
            SimpleNamespace(__aexit__=AsyncMock()),
            request_id="r",
            backend_id="b",
            cooldown_seconds=1,
            model="m",
            pricing=value.pricing,
            status_code=200,
            set_backend_cooldown=AsyncMock(),
            credit_store=store,
            metrics_store=metrics,
        )
    ]
    assert actual == [first, *pieces]
    debit = 0.00076 if terminal else 3
    after = (await store.live_snapshot(["account"], **POLICY))["account"]
    assert after.estimated_remaining_usd == pytest.approx(20 - debit)
    assert after.debited_usd_total == pytest.approx(debit)
    assert after.active_reservations == 0
    rendered = await metrics.render_prometheus(
        backend_health_states={},
        backend_available_credit_usd={},
        credit_group_debits={"account": (after.debited_usd_total, after.recovered_debit_usd_total)},
    )
    assert "foundry_router_credit_group_debited_cad_total" in rendered
    assert "_usd" not in rendered


@pytest.mark.parametrize(
    "field,value",
    [
        ("currency", None),
        ("currency", "USD"),
        ("schema_version", 1),
        ("schema_version", True),
        ("estimated_remaining_amount", True),
        ("estimated_remaining_amount", "20"),
        ("estimated_remaining_usd", 20),
    ],
)
async def test_cad_rejects_invalid_durable_schema_without_overwrite(field, value):
    client = FakeTableClient()
    await AzureTableCreditStore(client, currency="CAD").sync_from_settings(config())
    row = client.entities[("account", "balance")]
    row[field] = value
    before = dict(row)
    with pytest.raises(TableEntityCreditStoreError):
        await AzureTableCreditStore(client, currency="CAD").sync_from_settings(config())
    assert client.entities[("account", "balance")] == before
