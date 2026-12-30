"""Pure G2 checks: no Azure, provider dispatch, row writes or secret operations."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/quality"
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location(
    "production_table_cutover", SCRIPTS / "production_table_cutover.py"
)
assert SPEC and SPEC.loader
p = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(p)
GROUPS = {"azure-a", "azure-b", "other-c", "other-d"}


def memory():
    return {
        "ready": True,
        "environment_sha256": {"config": "old"},
        "admin": {
            "config": {"retry_attempts": 3, "reserve": 5},
            "models": {"source": {"backends": {"a": 1, "b": 1}, "streaming_enabled": True}},
            "model_aliases": {"alias": "source"},
            "credit_groups": {
                name: {
                    "cycle_allowance_usd": 100,
                    "cycle_start_day": 1,
                    "initial_estimated_remaining_usd": 100,
                    "reserve_policy": {"usd": 5, "percent": 5},
                    "live": {
                        "estimated_remaining_usd": 50.1234569,
                        "available_credit_usd": 1,
                        "reserved_inflight_usd": 0,
                        "active_reservations": 0,
                        "current_cycle_start_utc": "2026-11-01T00:00:00+00:00",
                        "next_reset_utc": "2026-12-01T00:00:00+00:00",
                        "debited_usd_total": 49.0,
                        "recovered_debit_usd_total": 2.0,
                    },
                }
                for name in GROUPS
            },
            "backends": {"duplicated-mirror": {"remaining": 1000000}},
        },
    }


def initialized(old, seeds):
    result = copy.deepcopy(old)
    result["environment_sha256"] = {"config": "table"}
    result["admin"]["config"]["retry_attempts"] = 0
    for name, group in result["admin"]["credit_groups"].items():
        group["initial_estimated_remaining_usd"] = float(seeds[name])
        group["live"].update(
            estimated_remaining_usd=float(seeds[name]),
            reserved_inflight_usd=0,
            debited_usd_total=0,
            recovered_debit_usd_total=0,
        )
    return result


def expectation(snapshot):
    return {
        key: copy.deepcopy(snapshot["admin"][key]) for key in ("config", "models", "model_aliases")
    }


def values():
    backends = {
        name: {
            "endpoint": "https://synthetic.openai.azure.com",
            "deployment": "source",
            "credential": "synthetic-only",
            "credit_group": group,
        }
        for name, group in (("a", "azure-a"), ("b", "azure-b"))
    }
    backends["other"] = {
        "provider": "openai_compatible",
        "endpoint": "https://compatible.example.invalid/v1",
        "deployment": "other",
        "credential": "synthetic-only",
        "credit_group": "other-c",
    }
    backends["fourth"] = {
        "endpoint": "https://synthetic.openai.azure.com",
        "deployment": "fourth",
        "credential": "synthetic-only",
        "credit_group": "other-d",
    }
    models = {
        "source": {"backends": {"a": 1, "b": 2}, "streaming_enabled": True},
        "other-model": {"backends": {"other": 1}},
        "fourth-model": {"backends": {"fourth": 1}},
    }
    price = {"input_per_million": 5, "output_per_million": 15, "cached_input_per_million": 0.2}
    return {
        "FOUNDRY_BACKENDS_JSON": json.dumps(backends),
        p.MODELS: json.dumps(models),
        p.PRICING: json.dumps(dict.fromkeys(models, price)),
        "FOUNDRY_MODEL_ALIASES_JSON": '{"friendly":"source"}',
        "FOUNDRY_CLIENT_API_KEYS_JSON": '["synthetic-client-only"]',
        "FOUNDRY_ADMIN_API_KEYS_JSON": '["synthetic-admin-only"]',
        "FOUNDRY_BACKEND_CYCLE_START_DAY_JSON": json.dumps(dict.fromkeys(GROUPS, 1)),
        "FOUNDRY_BACKEND_CYCLE_ALLOWANCE_USD_JSON": json.dumps(dict.fromkeys(GROUPS, 100)),
        p.SEED: json.dumps(dict.fromkeys(GROUPS, 100)),
    }


def app():
    return {
        "identity": {"type": "UserAssigned", "userAssignedIdentities": {"synthetic-uami": {}}},
        "properties": {
            "configuration": {
                "ingress": {"ipSecurityRestrictions": [{"action": "Deny"}]},
                "secrets": [
                    {
                        "name": name,
                        "keyVaultUrl": "https://synthetic.vault.azure.net/secrets/"
                        + name
                        + "/version1",
                        "identity": "synthetic-uami",
                    }
                    for name in (
                        "old-models",
                        "old-prices",
                        "old-seed",
                        "new-models",
                        "new-prices",
                        "new-seed",
                    )
                ],
            },
            "template": {
                "revisionSuffix": "old",
                "volumes": [{"name": "keep-volume"}],
                "scale": {"minReplicas": 0, "maxReplicas": 1, "cooldownPeriod": 300},
                "containers": [
                    {
                        "name": "router",
                        "image": "synthetic@sha256:" + "a" * 64,
                        "resources": {"cpu": 1, "memory": "2Gi"},
                        "env": [
                            {"name": p.MODELS, "secretRef": "old-models"},
                            {"name": p.PRICING, "secretRef": "old-prices"},
                            {"name": p.SEED, "secretRef": "old-seed"},
                            {"name": p.STATE, "value": "memory"},
                            {"name": p.RETRY, "value": "3"},
                            {"name": "FOUNDRY_BACKENDS_JSON", "secretRef": "keep-backends"},
                            {"name": "KEEP", "value": "literal"},
                        ],
                    }
                ],
            },
        },
    }


def entries():
    literal = {
        p.STATE: "table",
        p.ENDPOINT: "https://synthetic.table.core.windows.net/",
        p.CREDIT: "productioncredit",
        p.HEALTH: "productionhealth",
        p.CLIENT: "synthetic-client-id",
        p.RETRY: "0",
    }
    result = {name: {"name": name, "value": value} for name, value in literal.items()}
    result.update(
        {
            name: {"name": name, "secretRef": reference}
            for name, reference in (
                (p.SEED, "new-seed"),
                (p.MODELS, "new-models"),
                (p.PRICING, "new-prices"),
            )
        }
    )
    return result


def test_seeds_floor_raw_canonical_values_and_subtract_residue_before_float_loss():
    old = memory()
    old["admin"]["credit_groups"]["azure-a"]["live"].update(
        estimated_remaining_usd=100.0, reserved_inflight_usd=1e-15
    )
    untouched = copy.deepcopy(old)
    seeds = p.canonical_seeds(old, GROUPS)
    assert seeds["azure-a"] == Decimal("99.999999")
    assert seeds["other-c"] == Decimal("50.123456")
    assert old == untouched
    serialized = p.seed_json(seeds)
    assert json.loads(serialized, parse_float=Decimal) == seeds
    assert '"99.999999"' not in serialized


@pytest.mark.parametrize(
    "field,value",
    [
        ("estimated_remaining_usd", True),
        ("estimated_remaining_usd", float("nan")),
        ("estimated_remaining_usd", float("inf")),
        ("estimated_remaining_usd", -1),
        ("estimated_remaining_usd", 101),
        ("reserved_inflight_usd", -1e-15),
        ("reserved_inflight_usd", 2e-12),
        ("active_reservations", 1),
        ("active_reservations", False),
    ],
)
def test_invalid_canonical_seed_inputs_refused(field, value):
    old = memory()
    old["admin"]["credit_groups"]["azure-a"]["live"][field] = value
    with pytest.raises(p.h.RefusalError):
        p.canonical_seeds(old, GROUPS)


def test_missing_extra_or_alias_group_cannot_be_seeded():
    old = memory()
    old["admin"]["credit_groups"]["backend-alias"] = old["admin"]["credit_groups"].pop("azure-a")
    with pytest.raises(p.h.RefusalError):
        p.canonical_seeds(old, GROUPS)
    with pytest.raises(p.h.RefusalError):
        p.seed_json({"only": Decimal("1.000000")})


def test_temporary_pools_preserve_every_original_provider_price_and_setting():
    original = values()
    unchanged = copy.deepcopy(original)
    result = p.maintenance_pools(original, "source", {"maintenance-a": "a", "maintenance-b": "b"})
    assert original == unchanged
    for key in set(original) - {p.MODELS, p.PRICING}:
        assert result[key] == original[key]
    for key in (p.MODELS, p.PRICING):
        before, after = json.loads(original[key]), json.loads(result[key])
        assert all(after[name] == value for name, value in before.items())
    pools = json.loads(result[p.MODELS])
    assert pools["maintenance-a"] == {"backends": {"a": 1.0}, "streaming_enabled": True}
    assert (
        json.loads(result[p.PRICING])["maintenance-b"] == json.loads(original[p.PRICING])["source"]
    )


@pytest.mark.parametrize(
    "selection",
    [
        {"source": "a", "maintenance-b": "b"},
        {"friendly": "a", "maintenance-b": "b"},
        {"maintenance-a": "a", "maintenance-b": "a"},
        {"maintenance-a": "a"},
        {"maintenance-a": "a", "maintenance-b": "fourth"},
    ],
)
def test_bad_temporary_pool_selection_refused(selection):
    with pytest.raises(p.h.RefusalError):
        p.maintenance_pools(values(), "source", selection)


def test_same_canonical_group_cannot_supply_both_maintenance_pools():
    config = values()
    backends = json.loads(config["FOUNDRY_BACKENDS_JSON"])
    backends["b"]["credit_group"] = "azure-a"
    config["FOUNDRY_BACKENDS_JSON"] = json.dumps(backends)
    for key in (
        "FOUNDRY_BACKEND_CYCLE_START_DAY_JSON",
        "FOUNDRY_BACKEND_CYCLE_ALLOWANCE_USD_JSON",
        p.SEED,
    ):
        mapping = json.loads(config[key])
        del mapping["azure-b"]
        config[key] = json.dumps(mapping)
    with pytest.raises(p.h.RefusalError, match="different canonical"):
        p.maintenance_pools(config, "source", {"maintenance-a": "a", "maintenance-b": "b"})


def test_raw_template_changes_only_allowlisted_env_and_minimum_without_normalization():
    original, changes = app(), entries()
    untouched = copy.deepcopy(original)
    body = p.initialization_template(original, changes)
    p.verify_template_proposal(original, body, changes)
    assert original == untouched
    assert set(body) == {"properties"} and set(body["properties"]) == {"template"}
    template = body["properties"]["template"]
    assert "revisionSuffix" not in template
    assert template["volumes"] == original["properties"]["template"]["volumes"]
    assert (
        template["containers"][0]["image"]
        == original["properties"]["template"]["containers"][0]["image"]
    )
    assert template["containers"][0]["resources"] == {"cpu": 1, "memory": "2Gi"}
    env = {entry["name"]: entry for entry in template["containers"][0]["env"]}
    assert env["FOUNDRY_BACKENDS_JSON"] == {
        "name": "FOUNDRY_BACKENDS_JSON",
        "secretRef": "keep-backends",
    }
    assert env[p.SEED] == changes[p.SEED]
    assert template["scale"] == {"minReplicas": 1, "maxReplicas": 1, "cooldownPeriod": 300}


@pytest.mark.parametrize(
    "change",
    [
        "extra",
        "mixed_ref",
        "missing_secret",
        "unversioned",
        "endpoint",
        "same_tables",
        "retry",
        "image",
    ],
)
def test_unapproved_template_or_reference_changes_refused(change):
    original, modifications = app(), entries()
    if change == "extra":
        modifications["FOUNDRY_BACKENDS_JSON"] = {
            "name": "FOUNDRY_BACKENDS_JSON",
            "value": "replacement",
        }
    elif change == "mixed_ref":
        modifications[p.SEED]["value"] = "bad"
    elif change == "missing_secret":
        modifications[p.SEED]["secretRef"] = "missing"
    elif change == "unversioned":
        original["properties"]["configuration"]["secrets"][-1]["keyVaultUrl"] = (
            "https://synthetic.vault.azure.net/secrets/new-seed"
        )
    elif change == "endpoint":
        modifications[p.ENDPOINT]["value"] += "?sig=forbidden"
    elif change == "same_tables":
        modifications[p.HEALTH]["value"] = modifications[p.CREDIT]["value"]
    elif change == "retry":
        modifications[p.RETRY]["value"] = "1"
    else:
        body = p.initialization_template(original, modifications)
        body["properties"]["template"]["containers"][0]["image"] = "other-image"
        with pytest.raises(p.h.RefusalError):
            p.verify_template_proposal(original, body, modifications)
        return
    with pytest.raises(p.h.RefusalError):
        p.initialization_template(original, modifications)


def test_restore_uses_exact_original_references_and_keeps_table_seed_and_other_fields():
    original = app()
    table = copy.deepcopy(original)
    table["properties"]["template"] = p.initialization_template(original, entries())["properties"][
        "template"
    ]
    before = copy.deepcopy(table)
    body = p.restoration_template(original, table)
    restored = copy.deepcopy(table)
    restored["properties"]["template"] = body["properties"]["template"]
    old_env, final_env, temp_env = (
        p.env_entries(original),
        p.env_entries(restored),
        p.env_entries(table),
    )
    assert all(final_env[name] == old_env[name] for name in p.RESTORE_ENV)
    assert all(final_env[name] == temp_env[name] for name in set(temp_env) - p.RESTORE_ENV)
    assert final_env[p.SEED]["secretRef"] == "new-seed"
    assert table == before


def test_restore_removes_temporary_retry_entry_when_original_used_default():
    original = app()
    container = original["properties"]["template"]["containers"][0]
    container["env"] = [entry for entry in container["env"] if entry["name"] != p.RETRY]
    table = copy.deepcopy(original)
    table["properties"]["template"] = p.initialization_template(original, entries())["properties"][
        "template"
    ]
    restored = copy.deepcopy(table)
    restored["properties"]["template"] = p.restoration_template(original, table)["properties"][
        "template"
    ]
    assert p.RETRY not in p.env_entries(restored)
    assert p.env_entries(restored)[p.SEED] == entries()[p.SEED]


def test_initialized_rows_start_new_counters_but_preserve_four_policies_and_cycles():
    old = memory()
    seeds = p.canonical_seeds(old, GROUPS)
    table = initialized(old, seeds)
    p.verify_initialized(old, table, seeds, expectation(table), table["environment_sha256"])
    assert old["admin"]["credit_groups"]["azure-a"]["live"]["debited_usd_total"] == 49


@pytest.mark.parametrize(
    "field",
    [
        "remaining",
        "debit",
        "recovery",
        "reservation",
        "cycle",
        "reserve",
        "group",
        "seed",
        "environment",
        "models",
    ],
)
def test_partial_or_drifting_initialization_fails(field):
    old = memory()
    seeds = p.canonical_seeds(old, GROUPS)
    table = initialized(old, seeds)
    expected, environment = expectation(table), copy.deepcopy(table["environment_sha256"])
    group = table["admin"]["credit_groups"]["azure-a"]
    if field == "remaining":
        group["live"]["estimated_remaining_usd"] += 1
    elif field in ("debit", "recovery"):
        group["live"]["debited_usd_total" if field == "debit" else "recovered_debit_usd_total"] = 1
    elif field == "reservation":
        group["live"]["active_reservations"] = 1
    elif field == "cycle":
        group["live"]["current_cycle_start_utc"] = "changed"
    elif field == "reserve":
        group["reserve_policy"]["usd"] = 0
    elif field == "group":
        del table["admin"]["credit_groups"]["azure-a"]
    elif field == "seed":
        seeds["azure-a"] -= Decimal(1)
    elif field == "environment":
        table["environment_sha256"] = {}
    else:
        table["admin"]["models"] = {}
    with pytest.raises(p.h.RefusalError):
        p.verify_initialized(old, table, seeds, expected, environment)


def test_restoration_and_restart_preserve_post_paid_finance():
    old = memory()
    table = initialized(old, p.canonical_seeds(old, GROUPS))
    table["admin"]["credit_groups"]["azure-a"]["live"].update(
        estimated_remaining_usd=50.12, debited_usd_total=0.003456
    )
    restored = copy.deepcopy(table)
    restored["admin"]["config"]["retry_attempts"] = 3
    restored["environment_sha256"] = {"config": "restored-table"}
    p.verify_restored(table, restored, expectation(restored), restored["environment_sha256"])
    restarted = copy.deepcopy(restored)
    restarted["replica"] = "replacement"
    p.verify_restored(restored, restarted, expectation(restored), restored["environment_sha256"])
    restarted["admin"]["credit_groups"]["azure-a"]["live"]["estimated_remaining_usd"] = 50.123456
    with pytest.raises(p.h.RefusalError, match="financial continuity"):
        p.verify_restored(
            restored, restarted, expectation(restored), restored["environment_sha256"]
        )


@pytest.mark.parametrize("residue", [1e-15, 1e-12])
def test_restoration_preserves_unchanged_permitted_residue_without_erasing_it(residue):
    old = memory()
    before = initialized(old, p.canonical_seeds(old, GROUPS))
    before["admin"]["credit_groups"]["azure-a"]["live"]["reserved_inflight_usd"] = residue
    after = copy.deepcopy(before)
    p.verify_restored(before, after, expectation(after), after["environment_sha256"])
    assert before["admin"]["credit_groups"]["azure-a"]["live"]["reserved_inflight_usd"] == residue
    assert after["admin"]["credit_groups"]["azure-a"]["live"]["reserved_inflight_usd"] == residue


@pytest.mark.parametrize("changed", [0, 2e-15])
def test_changed_permitted_residue_cannot_pass_restoration(changed):
    old = memory()
    before = initialized(old, p.canonical_seeds(old, GROUPS))
    before["admin"]["credit_groups"]["azure-a"]["live"]["reserved_inflight_usd"] = 1e-15
    after = copy.deepcopy(before)
    after["admin"]["credit_groups"]["azure-a"]["live"]["reserved_inflight_usd"] = changed
    with pytest.raises(p.h.RefusalError, match="financial continuity"):
        p.verify_restored(before, after, expectation(after), after["environment_sha256"])


@pytest.mark.parametrize("residue", [-1e-15, 2e-12])
@pytest.mark.parametrize("side", ["before", "after"])
def test_negative_or_overbound_residue_blocks_restoration(residue, side):
    old = memory()
    before = initialized(old, p.canonical_seeds(old, GROUPS))
    after = copy.deepcopy(before)
    target = before if side == "before" else after
    target["admin"]["credit_groups"]["azure-a"]["live"]["reserved_inflight_usd"] = residue
    with pytest.raises(p.h.RefusalError):
        p.verify_restored(before, after, expectation(after), after["environment_sha256"])
