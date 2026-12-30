"""In-process Prometheus metric aggregation and rendering."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from foundry_router.currency import AccountingCurrency

LATENCY_BUCKETS_SECONDS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _render_alias_info_lines(model_aliases: dict[str, str] | None) -> list[str]:
    lines: list[str] = [
        "# HELP foundry_router_model_alias_info Configured logical model alias mapping",
        "# TYPE foundry_router_model_alias_info gauge",
    ]
    for alias, target in sorted((model_aliases or {}).items()):
        lines.append(
            "foundry_router_model_alias_info"
            f'{{alias="{_escape_label(alias)}",'
            f'target="{_escape_label(target)}"}} 1'
        )
    return lines


def _render_exclusion_lines(
    entries: dict[tuple[str, str, str], int],
    resets: dict[tuple[str, str, str], int],
) -> list[str]:
    """Render per-combination exclusion counters; label space follows config size."""
    lines: list[str] = []
    for name, counts, help_text in (
        ("entries", entries, "Per-combination exclusion entries"),
        ("resets", resets, "Per-combination success decays"),
    ):
        lines.append(f"# HELP combination_exclusion_{name}_total {help_text}")
        lines.append(f"# TYPE combination_exclusion_{name}_total counter")
        for backend, operation, stream in sorted(counts):
            lines.append(
                f"combination_exclusion_{name}_total"
                "{"
                f'backend="{_escape_label(backend)}",'
                f'operation="{_escape_label(operation)}",'
                f'stream="{_escape_label(stream)}"'
                "} "
                f"{counts[(backend, operation, stream)]}"
            )
    return lines


def _render_credit_debit_lines(debits: dict[str, tuple[float, float]] | None) -> list[str]:
    lines = []
    for name, index, description in (
        ("debited", 0, "Actual ledger reductions from settlement and recovery"),
        ("recovered_debit", 1, "Subset of ledger reductions applied by expiry recovery"),
    ):
        metric_name = f"foundry_router_credit_group_{name}_usd_total"
        lines.append(f"# HELP {metric_name} {description}")
        lines.append(f"# TYPE {metric_name} counter")
        for group, totals in sorted((debits or {}).items()):
            lines.append(
                f'{metric_name}{{credit_group="{_escape_label(group)}"}} {totals[index]:.9f}'
            )
    return lines


class InMemoryMetricsStore:
    """Thread-safe metric snapshots rendered in Prometheus text format."""

    def __init__(self, currency: AccountingCurrency = "USD") -> None:
        if currency not in {"USD", "CAD"}:
            raise ValueError("Unsupported accounting currency")
        self.accounting_currency = currency
        self._lock = asyncio.Lock()
        self._request_totals: dict[tuple[str, str, str], int] = defaultdict(int)
        self._latency_sum_seconds: dict[tuple[str, str], float] = defaultdict(float)
        self._latency_count: dict[tuple[str, str], int] = defaultdict(int)
        self._latency_bucket_counts: dict[tuple[str, str, float], int] = defaultdict(int)
        self._estimated_cost_total_usd: dict[tuple[str, str], float] = defaultdict(float)
        self._exclusion_entries: dict[tuple[str, str, str], int] = defaultdict(int)
        self._exclusion_resets: dict[tuple[str, str, str], int] = defaultdict(int)

    async def observe_request(
        self,
        *,
        model: str,
        backend: str,
        status_code: int,
        latency_seconds: float,
        estimated_cost_usd: float | None,
    ) -> None:
        labels = (model, backend)
        safe_latency_seconds = max(0.0, latency_seconds)
        async with self._lock:
            self._request_totals[(model, backend, str(status_code))] += 1
            self._latency_sum_seconds[labels] += safe_latency_seconds
            self._latency_count[labels] += 1
            for bucket in LATENCY_BUCKETS_SECONDS:
                if safe_latency_seconds <= bucket:
                    self._latency_bucket_counts[(model, backend, bucket)] += 1
                    break
            if estimated_cost_usd is not None and estimated_cost_usd >= 0:
                self._estimated_cost_total_usd[labels] += estimated_cost_usd

    async def observe_combination_exclusion(
        self,
        *,
        backend: str,
        operation: str,
        stream: str,
        cleared: bool,
    ) -> None:
        """Count exclusion entries and success-decay resets per combination."""
        async with self._lock:
            if cleared:
                self._exclusion_resets[(backend, operation, stream)] += 1
            else:
                self._exclusion_entries[(backend, operation, stream)] += 1

    async def reset(self) -> None:
        async with self._lock:
            self._request_totals.clear()
            self._latency_sum_seconds.clear()
            self._latency_count.clear()
            self._latency_bucket_counts.clear()
            self._estimated_cost_total_usd.clear()
            self._exclusion_entries.clear()
            self._exclusion_resets.clear()

    async def render_prometheus(  # noqa: PLR0913 -- preserve the existing keyword-only diagnostics API
        self,
        *,
        backend_health_states: dict[str, str],
        backend_available_credit_usd: dict[str, float],
        backend_rate_limit_snapshots: dict[str, Any] | None = None,
        credit_group_available_credit_usd: dict[str, float] | None = None,
        credit_group_debits: dict[str, tuple[float, float]] | None = None,
        model_aliases: dict[str, str] | None = None,
    ) -> str:
        async with self._lock:
            request_totals = dict(self._request_totals)
            latency_sum = dict(self._latency_sum_seconds)
            latency_count = dict(self._latency_count)
            latency_buckets = dict(self._latency_bucket_counts)
            estimated_cost_totals = dict(self._estimated_cost_total_usd)
            exclusion_entries = dict(self._exclusion_entries)
            exclusion_resets = dict(self._exclusion_resets)

        lines: list[str] = []
        lines.append(
            "# HELP foundry_router_requests_total Total HTTP requests processed by "
            "model/backend/status"
        )
        lines.append("# TYPE foundry_router_requests_total counter")
        for (model, backend, status), count in sorted(request_totals.items()):
            lines.append(
                "foundry_router_requests_total"
                "{"
                f'model="{_escape_label(model)}",'
                f'backend="{_escape_label(backend)}",'
                f'status="{_escape_label(status)}"'
                "} "
                f"{count}"
            )

        lines.append("# HELP foundry_router_latency_seconds Request latency by model/backend")
        lines.append("# TYPE foundry_router_latency_seconds histogram")
        for model_backend in sorted(latency_count):
            model, backend = model_backend
            cumulative = 0
            for bucket in LATENCY_BUCKETS_SECONDS:
                cumulative += latency_buckets.get((model, backend, bucket), 0)
                lines.append(
                    "foundry_router_latency_seconds_bucket"
                    "{"
                    f'model="{_escape_label(model)}",'
                    f'backend="{_escape_label(backend)}",'
                    f'le="{bucket:g}"'
                    "} "
                    f"{cumulative}"
                )
            lines.append(
                "foundry_router_latency_seconds_bucket"
                f'{{model="{_escape_label(model)}",backend="{_escape_label(backend)}",le="+Inf"}} '
                f"{latency_count[model_backend]}"
            )
            lines.append(
                "foundry_router_latency_seconds_sum"
                f'{{model="{_escape_label(model)}",backend="{_escape_label(backend)}"}} '
                f"{latency_sum[model_backend]:.9f}"
            )
            lines.append(
                "foundry_router_latency_seconds_count"
                f'{{model="{_escape_label(model)}",backend="{_escape_label(backend)}"}} '
                f"{latency_count[model_backend]}"
            )

        lines.append(
            "# HELP foundry_router_estimated_cost_usd_total Estimated request-cost sum by "
            "model/backend"
        )
        lines.append("# TYPE foundry_router_estimated_cost_usd_total counter")
        for (model, backend), total_cost in sorted(estimated_cost_totals.items()):
            lines.append(
                "foundry_router_estimated_cost_usd_total"
                f'{{model="{_escape_label(model)}",backend="{_escape_label(backend)}"}} '
                f"{total_cost:.9f}"
            )

        lines.extend(_render_exclusion_lines(exclusion_entries, exclusion_resets))
        lines.extend(_render_credit_debit_lines(credit_group_debits))

        lines.append(
            "# HELP foundry_router_backend_health_state Backend health state gauge "
            "(1=active,0=not active)"
        )
        lines.append("# TYPE foundry_router_backend_health_state gauge")
        for backend_id, state in sorted(backend_health_states.items()):
            lines.append(
                "foundry_router_backend_health_state"
                f'{{backend="{_escape_label(backend_id)}",state="{_escape_label(state)}"}} '
                "1"
            )

        lines.append(
            "# HELP foundry_router_credit_available_usd "
            "Nonadditive backend view of estimated credit"
        )
        lines.append("# TYPE foundry_router_credit_available_usd gauge")
        for backend_id, available_credit in sorted(backend_available_credit_usd.items()):
            lines.append(
                "foundry_router_credit_available_usd"
                f'{{backend="{_escape_label(backend_id)}"}} '
                f"{available_credit:.9f}"
            )

        lines.append(
            "# HELP foundry_router_credit_group_available_usd Estimated spendable credit by account"
        )
        lines.append("# TYPE foundry_router_credit_group_available_usd gauge")
        for group, available in sorted((credit_group_available_credit_usd or {}).items()):
            lines.append(
                "foundry_router_credit_group_available_usd"
                f'{{credit_group="{_escape_label(group)}"}} {available:.9f}'
            )

        lines.append(
            "# HELP foundry_router_rate_limit_remaining Remaining requests or input tokens "
            "for a configured quota group"
        )
        lines.append("# TYPE foundry_router_rate_limit_remaining gauge")
        remaining_fields = {
            "rpm": ("rpm", "remaining_rpm"),
            "input_tpm": ("tpm", "remaining_input_tpm"),
            "rpd": ("rpd", "remaining_rpd"),
        }
        for backend_id, snapshot in sorted((backend_rate_limit_snapshots or {}).items()):
            quota_group = _escape_label(snapshot.quota_group)
            for metric_limit_name, (config_limit_name, field_name) in remaining_fields.items():
                if config_limit_name not in snapshot.configured_limits:
                    continue
                lines.append(
                    "foundry_router_rate_limit_remaining"
                    "{"
                    f'backend="{_escape_label(backend_id)}",'
                    f'quota_group="{quota_group}",'
                    f'limit="{metric_limit_name}"'
                    "} "
                    f"{getattr(snapshot, field_name)}"
                )

        lines.append(
            "# HELP foundry_router_rate_limit_exhausted Whether the backend quota group "
            "is exhausted"
        )
        lines.append("# TYPE foundry_router_rate_limit_exhausted gauge")
        for backend_id, snapshot in sorted((backend_rate_limit_snapshots or {}).items()):
            lines.append(
                "foundry_router_rate_limit_exhausted"
                f'{{backend="{_escape_label(backend_id)}",'
                f'quota_group="{_escape_label(snapshot.quota_group)}"}} '
                f"{int(snapshot.exhausted)}"
            )

        lines.append(
            "# HELP foundry_router_rate_limit_cooldown Whether a backend is in quota cooldown"
        )
        lines.append("# TYPE foundry_router_rate_limit_cooldown gauge")
        for backend_id, snapshot in sorted((backend_rate_limit_snapshots or {}).items()):
            is_cooling_down = backend_health_states.get(backend_id) == "QUOTA_COOLDOWN"
            lines.append(
                "foundry_router_rate_limit_cooldown"
                f'{{backend="{_escape_label(backend_id)}",'
                f'quota_group="{_escape_label(snapshot.quota_group)}"}} '
                f"{int(is_cooling_down)}"
            )

        lines.extend(_render_alias_info_lines(model_aliases))

        return _currency_metric_text(lines, self.accounting_currency)


def _currency_metric_text(lines: list[str], currency: AccountingCurrency) -> str:
    if currency == "CAD":
        adjusted = []
        for line in lines:
            prefix, separator, rest = line.partition("{")
            adjusted.append(prefix.replace("_usd", "_cad") + separator + rest)
        lines = adjusted
    return "\n".join(lines) + "\n"
