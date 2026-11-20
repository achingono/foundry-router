"""Pure predicates/proposals for the reviewed Table/one migration.

No CLI, network, secret writing, row creation or operational runner lives here.
The coordinator separately proves writer absence, identity, empty tables, budget,
packet freshness and one-use effects. Amounts are local estimates, not Azure bills.
"""

from __future__ import annotations

import copy
import json
from decimal import ROUND_FLOOR, Decimal, localcontext
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import table_production_acceptance as h

if TYPE_CHECKING:
    from collections.abc import Mapping, Set

Json = dict[str, Any]
GROUP_COUNT = 4
POOL_COUNT = 2
SEED_PLACES = -6
SECRET_PATH_PARTS = 3
MICRO_USD = Decimal("0.000001")
RESIDUE_LIMIT = Decimal("1e-12")
SEED = "FOUNDRY_BACKEND_INITIAL_ESTIMATED_REMAINING_USD_JSON"
MODELS = "FOUNDRY_MODELS_JSON"
PRICING = "FOUNDRY_PRICING_JSON"
RETRY = "FOUNDRY_RETRY_ATTEMPTS"
STATE = "FOUNDRY_STATE_BACKEND"
ENDPOINT = "FOUNDRY_TABLE_ENDPOINT"
CREDIT = "FOUNDRY_TABLE_CREDIT_NAME"
HEALTH = "FOUNDRY_TABLE_HEALTH_NAME"
CLIENT = "FOUNDRY_AZURE_CLIENT_ID"
INIT_ENV = {STATE, ENDPOINT, CREDIT, HEALTH, CLIENT, SEED, MODELS, PRICING, RETRY}
RESTORE_ENV = {MODELS, PRICING, RETRY}


def number(value: Any) -> Decimal:
    h.require(type(value) in (int, float, Decimal), "Canonical numeric amount required")
    result = Decimal(str(value))
    h.require(result.is_finite() and result >= 0, "Finite nonnegative amount required")
    return result


def groups(snapshot: Json, expected: Set[str]) -> Json:
    actual = snapshot["admin"]["credit_groups"]
    h.require(
        len(expected) == GROUP_COUNT and set(actual) == set(expected),
        "Exact four canonical groups required",
    )
    for group in actual.values():
        live = group["live"]
        h.require(
            type(live["active_reservations"]) is int and live["active_reservations"] == 0,
            "Active reservations block migration",
        )
        h.require(
            number(live["reserved_inflight_usd"]) <= RESIDUE_LIMIT, "Inflight residue exceeds bound"
        )
    return dict(actual)


def canonical_seeds(snapshot: Json, expected_groups: Set[str]) -> dict[str, Decimal]:
    """Subtract canonical residue before floor6; never sum backend mirrors."""
    seeds = {}
    for name, group in groups(snapshot, expected_groups).items():
        remaining = number(group["live"]["estimated_remaining_usd"])
        residue = number(group["live"]["reserved_inflight_usd"])
        allowance = number(group["cycle_allowance_usd"])
        with localcontext() as context:
            context.prec = max(
                34,
                len(remaining.as_tuple().digits)
                + abs(remaining.adjusted())
                + abs(residue.adjusted())
                + 8,
            )
            seed = (remaining - residue).quantize(MICRO_USD, rounding=ROUND_FLOOR)
        h.require(
            0 <= seed <= allowance and seed <= remaining - residue,
            "Conservative seed outside allowance",
        )
        seeds[name] = seed
    return seeds


def seed_json(seeds: Mapping[str, Decimal]) -> str:
    """Emit numeric JSON without converting reviewed decimals through floats."""
    h.require(len(seeds) == GROUP_COUNT, "Four seed values required")
    for value in seeds.values():
        h.require(
            isinstance(value, Decimal)
            and number(value) == value
            and value.as_tuple().exponent == SEED_PLACES,
            "Reviewed floor6 seeds required",
        )
    return (
        "{"
        + ",".join(
            json.dumps(name) + ":" + format(value, "f") for name, value in sorted(seeds.items())
        )
        + "}"
    )


def maintenance_pools(
    values: Mapping[str, str], original_model: str, selected: Mapping[str, str]
) -> dict[str, str]:
    """Add two single-candidate pools while keeping every original setting."""
    settings = h.settings_from(dict(values))
    h.require(
        original_model in settings.models and original_model in settings.pricing,
        "Priced source model required",
    )
    h.require(
        len(selected) == POOL_COUNT and len(set(selected.values())) == POOL_COUNT,
        "Two distinct maintenance backends required",
    )
    models, prices = json.loads(values[MODELS]), json.loads(values[PRICING])
    models, prices = copy.deepcopy(models), copy.deepcopy(prices)
    original = settings.models[original_model]
    h.require(original.streaming_enabled, "Streaming source pool required")
    canonical = set()
    for name, backend_id in selected.items():
        h.require(
            bool(name)
            and name not in models
            and name not in prices
            and name not in settings.model_aliases,
            "Unique temporary model name required",
        )
        h.require(backend_id in original.backends, "Maintenance backend must belong to source pool")
        backend = settings.backends[backend_id]
        h.require(
            backend.provider == "azure_foundry"
            and backend.credit_metered
            and bool(backend.deployment)
            and "responses" in (backend.supported_operations or [])
            and (backend.endpoint.host or "").endswith(
                (".openai.azure.com", ".services.ai.azure.com")
            ),
            "Metered Azure Responses backend required",
        )
        canonical.add(backend.credit_group or backend_id)
        models[name] = {"backends": {backend_id: 1.0}, "streaming_enabled": True}
        prices[name] = copy.deepcopy(prices[original_model])
    h.require(
        len(canonical) == POOL_COUNT, "Maintenance pools must target different canonical groups"
    )
    result = dict(values)
    result[MODELS], result[PRICING] = json.dumps(models), json.dumps(prices)
    h.settings_from(result)
    return result


def env_entries(app: Json) -> Json:
    containers = app["properties"]["template"]["containers"]
    h.require(len(containers) == 1, "One raw container required")
    entries = containers[0].get("env", [])
    result = {entry["name"]: copy.deepcopy(entry) for entry in entries}
    h.require(len(result) == len(entries), "Duplicate environment name")
    return result


def validate_reference(app: Json, entry: Json) -> None:
    h.require(
        set(entry) == {"name", "secretRef"} and isinstance(entry["secretRef"], str),
        "Exact secretRef-only environment entry required",
    )
    secrets = app["properties"]["configuration"].get("secrets", [])
    h.require(
        len({secret["name"] for secret in secrets}) == len(secrets)
        and all("value" not in secret for secret in secrets),
        "Unique reference-only app secrets required",
    )
    match = [secret for secret in secrets if secret["name"] == entry["secretRef"]]
    h.require(len(match) == 1, "Referenced secret definition missing")
    parsed = urlsplit(match[0].get("keyVaultUrl", ""))
    parts = parsed.path.strip("/").split("/")
    h.require(
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
        and len(parts) == SECRET_PATH_PARTS
        and parts[0] == "secrets"
        and bool(parts[1])
        and bool(parts[2])
        and bool(match[0].get("identity")),
        "Version-pinned identity-backed secret required",
    )


def _raw_template(app: Json, changes: Mapping[str, Json | None]) -> Json:
    """Preserve raw secretRefs/resources/scale fields, omitting revisionSuffix."""
    env = env_entries(app)
    h.require(set(changes) <= INIT_ENV, "Unapproved environment setting")
    template = copy.deepcopy(app["properties"]["template"])
    h.require(template["scale"]["maxReplicas"] == 1, "Maximum one replica required")
    h.require(
        not template["containers"][0].get("command") and not template["containers"][0].get("args"),
        "Default single-worker entrypoint required",
    )
    for name, entry in changes.items():
        if entry is None:
            env.pop(name, None)
        else:
            h.require(
                entry.get("name") == name
                and set(entry) in ({"name", "value"}, {"name", "secretRef"}),
                "Exact raw environment entry required",
            )
            env[name] = copy.deepcopy(entry)
    original_order = [entry["name"] for entry in template["containers"][0].get("env", [])]
    names = [name for name in original_order if name in env] + sorted(
        set(env) - set(original_order)
    )
    template["containers"][0]["env"] = [env[name] for name in names]
    template["scale"]["minReplicas"] = 1
    template.pop("revisionSuffix", None)
    return {"properties": {"template": template}}


def initialization_template(app: Json, entries: Mapping[str, Json]) -> Json:
    h.require(set(entries) == INIT_ENV, "Exact initialization environment allowlist required")
    for name in (SEED, MODELS, PRICING):
        validate_reference(app, entries[name])
    for name in INIT_ENV - {SEED, MODELS, PRICING}:
        h.require(
            set(entries[name]) == {"name", "value"} and isinstance(entries[name]["value"], str),
            "Literal state setting required",
        )
    h.require(
        entries[STATE]["value"] == "table" and entries[RETRY]["value"] == "0",
        "Table/retry0 required",
    )
    endpoint = urlsplit(entries[ENDPOINT]["value"])
    h.require(
        endpoint.scheme == "https"
        and bool(endpoint.hostname)
        and not endpoint.username
        and not endpoint.password
        and not endpoint.query
        and not endpoint.fragment
        and endpoint.path in ("", "/"),
        "Identity-only HTTPS Table endpoint required",
    )
    credit, health = entries[CREDIT]["value"], entries[HEALTH]["value"]
    h.require(
        credit != health and bool(credit) and bool(health) and bool(entries[CLIENT]["value"]),
        "Distinct tables and runtime identity required",
    )
    return _raw_template(app, entries)


def verify_template_proposal(app: Json, body: Json, entries: Mapping[str, Json]) -> None:
    h.require(body == initialization_template(app, entries), "Unapproved raw template difference")


def restoration_template(original: Json, table_app: Json) -> Json:
    old = env_entries(original)
    changes = {name: old.get(name) for name in RESTORE_ENV}
    h.require(MODELS in old and PRICING in old, "Original pool/pricing references required")
    for name in (MODELS, PRICING):
        validate_reference(table_app, old[name])
    return _raw_template(table_app, changes)


def configured(
    snapshot: Json, expected_admin: Json, expected_environment: Mapping[str, str]
) -> None:
    h.require(snapshot.get("ready") is True, "Healthy runtime snapshot required")
    h.require(
        set(expected_admin) == {"config", "models", "model_aliases"},
        "Exact effective configuration expectation required",
    )
    h.require(
        all(snapshot["admin"].get(key) == value for key, value in expected_admin.items()),
        "Effective configuration drift",
    )
    h.require(
        snapshot["environment_sha256"] == dict(expected_environment), "Effective environment drift"
    )


def group_policy(group: Json) -> Json:
    return {
        key: value
        for key, value in group.items()
        if key not in ("live", "initial_estimated_remaining_usd")
    }


def verify_initialized(
    memory: Json,
    table: Json,
    seeds: Mapping[str, Decimal],
    expected_admin: Json,
    expected_environment: Mapping[str, str],
) -> None:
    configured(table, expected_admin, expected_environment)
    h.require(
        dict(seeds) == canonical_seeds(memory, seeds.keys()),
        "Conservative seed arithmetic mismatch",
    )
    old, new = groups(memory, seeds.keys()), groups(table, seeds.keys())
    for name, group in new.items():
        seed = number(seeds[name])
        h.require(
            group_policy(group) == group_policy(old[name]), "Canonical policy/allowance drift"
        )
        h.require(
            number(group["initial_estimated_remaining_usd"]) == seed,
            "Loaded seed configuration mismatch",
        )
        live, previous = group["live"], old[name]["live"]
        h.require(
            live["current_cycle_start_utc"] == previous["current_cycle_start_utc"]
            and live["next_reset_utc"] == previous["next_reset_utc"],
            "Canonical cycle drift",
        )
        h.require(
            number(live["estimated_remaining_usd"]) == seed
            and number(live["reserved_inflight_usd"]) == 0
            and number(live["debited_usd_total"]) == 0
            and number(live["recovered_debit_usd_total"]) == 0,
            "Table initialization does not match conservative seed/counter lifetime",
        )


def _finance(canonical: Json) -> Json:
    """Compare bounded residue as observed; never normalize it into a refund."""
    result = {}
    for name, group in canonical.items():
        live = group["live"]
        entry = {
            field: number(live[field])
            for field in (
                "estimated_remaining_usd",
                "reserved_inflight_usd",
                "debited_usd_total",
                "recovered_debit_usd_total",
            )
        }
        entry["current_cycle_start_utc"] = live["current_cycle_start_utc"]
        result[name] = entry
    return result


def verify_restored(
    before: Json, after: Json, expected_admin: Json, expected_environment: Mapping[str, str]
) -> None:
    configured(after, expected_admin, expected_environment)
    old = groups(before, set(before["admin"]["credit_groups"]))
    new = groups(after, old.keys())
    h.require(
        _finance(old) == _finance(new),
        "Table financial continuity failed",
    )
    for name, group in new.items():
        h.require(
            {key: value for key, value in group.items() if key != "live"}
            == {key: value for key, value in old[name].items() if key != "live"}
            and group["live"]["next_reset_utc"] == old[name]["live"]["next_reset_utc"],
            "Table policy/cycle configuration drift",
        )
