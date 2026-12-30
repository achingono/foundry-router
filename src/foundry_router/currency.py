"""Currency boundaries for one accounting denomination per router instance.

Private legacy arithmetic names remain for USD compatibility. External CAD
records must cross these helpers; no conversion is implied by renaming a field.
"""

from __future__ import annotations

from typing import Any, Literal, cast

AccountingCurrency = Literal["USD", "CAD"]


def accounting_currency(settings: Any) -> AccountingCurrency:
    value = getattr(settings, "accounting_currency", "USD")
    if value not in {"USD", "CAD"}:
        raise ValueError("Unsupported accounting currency")
    return cast("AccountingCurrency", value)


def monetary_key(key: str, suffix: str) -> str:
    return key.replace("_usd", "_" + suffix)


_IDENTIFIER_MAPS = {
    "credit_groups",
    "backends",
    "models",
    "model_aliases",
    "combination_exclusions",
}


def currency_view(value: Any, currency: AccountingCurrency, *, identifier_map: bool = False) -> Any:
    """Remap monetary field keys while preserving configured identifier maps."""
    if currency == "USD":
        return value
    if isinstance(value, dict):
        return {
            key if identifier_map else monetary_key(key, "cad"): currency_view(
                child, currency, identifier_map=key in _IDENTIFIER_MAPS and not identifier_map
            )
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [currency_view(child, currency) for child in value]
    return value
