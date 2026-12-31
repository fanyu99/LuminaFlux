"""Standardized Agent quota models, normalization, and error types."""
from __future__ import annotations

from datetime import datetime
import math
from typing import Any

STANDARD_FIELDS: tuple[str, ...] = (
    "id",
    "name",
    "sourceType",
    "isValid",
    "invalidMessage",
    "planName",
    "remaining",
    "used",
    "total",
    "unit",
    "percent",
    "extra",
    "updatedAt",
)


class QuotaError(Exception):
    """Base error raised by the Agent quota query engine."""


class QuotaScriptError(QuotaError):
    """Raised when a custom JS/Python/CLI quota script fails."""


class QuotaConfigError(QuotaError):
    """Raised when a quota provider configuration is invalid."""


def now_iso_local() -> str:
    """Return current local timestamp as timezone-aware ISO-8601 string."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _to_finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str):
        stripped = val.strip()
        if not stripped:
            return None
        val = stripped
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _round_amount(val: float | None) -> float | None:
    if val is None:
        return None
    return round(val, 4)


def _round_percent(val: float) -> int | float:
    clamped = max(0.0, min(100.0, val))
    rounded_int = round(clamped)
    if abs(clamped - rounded_int) < 1e-6:
        return int(rounded_int)
    rounded_one = round(clamped, 1)
    if rounded_one.is_integer():
        return int(rounded_one)
    return rounded_one


def _normalize_groups(raw_groups: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_groups, list):
        return []
    out: list[dict[str, Any]] = []
    for g in raw_groups:
        if not isinstance(g, dict):
            continue
        gname = str(g.get("name") or "").strip()
        raw_limits = g.get("limits")
        if not isinstance(raw_limits, list):
            continue
        limits: list[dict[str, Any]] = []
        for lim in raw_limits:
            if not isinstance(lim, dict):
                continue
            pct = _to_finite_float(lim.get("percent"))
            if pct is None:
                continue
            limits.append({
                "label": str(lim.get("label") or lim.get("window") or "").strip(),
                "window": str(lim.get("window") or "").strip(),
                "resetTime": str(lim.get("resetTime") or "").strip(),
                "resetText": str(lim.get("resetText") or "").strip(),
                "percent": _round_percent(pct),
            })
        if limits:
            out.append({"name": gname, "limits": limits})
    return out


def normalize_quota_result(
    raw: dict[str, Any] | None,
    *,
    provider_id: str,
    name: str,
    source_type: str,
    updated_at: str | None = None,
) -> dict[str, Any]:
    """Normalize a raw extractor/parser dictionary into the 13-field quota contract."""
    data = raw if isinstance(raw, dict) else {}

    is_valid = bool(data.get("isValid", True))
    invalid_message = str(data.get("invalidMessage") or "").strip()
    if is_valid and invalid_message:
        # Preserve message only if caller explicitly provided it; keep contract predictable.
        pass

    plan_name = str(data.get("planName") or "").strip()
    unit = str(data.get("unit") or "").strip()
    extra = str(data.get("extra") or "").strip()

    remaining = _to_finite_float(data.get("remaining"))
    used = _to_finite_float(data.get("used"))
    total = _to_finite_float(data.get("total"))
    raw_percent = _to_finite_float(data.get("percent"))

    # Auto-compute missing numeric value when any 2 of (remaining, used, total) are present.
    if total is None and remaining is not None and used is not None:
        total = remaining + used
    elif remaining is None and total is not None and used is not None:
        remaining = max(0.0, total - used)
    elif used is None and total is not None and remaining is not None:
        used = max(0.0, total - remaining)

    percent: int | float | None = None
    if raw_percent is not None:
        percent = _round_percent(raw_percent)
    elif remaining is not None and total is not None and total > 0:
        percent = _round_percent((remaining / total) * 100.0)
    elif used is not None and total is not None and total > 0:
        percent = _round_percent(((total - used) / total) * 100.0)

    ts = str(data.get("updatedAt") or updated_at or now_iso_local()).strip()
    if not ts:
        ts = now_iso_local()

    return {
        "id": str(provider_id),
        "name": str(name),
        "sourceType": str(source_type),
        "isValid": is_valid,
        "invalidMessage": invalid_message,
        "planName": plan_name,
        "remaining": _round_amount(remaining),
        "used": _round_amount(used),
        "total": _round_amount(total),
        "unit": unit,
        "percent": percent,
        "extra": extra,
        "groups": _normalize_groups(data.get("groups")),
        "updatedAt": ts,
    }


def make_error_quota_result(
    provider_id: str,
    name: str,
    source_type: str,
    message: str,
) -> dict[str, Any]:
    """Build a standardized invalid/error quota result."""
    return {
        "id": str(provider_id),
        "name": str(name),
        "sourceType": str(source_type),
        "isValid": False,
        "invalidMessage": str(message or "Unknown error").strip(),
        "planName": "",
        "remaining": None,
        "used": None,
        "total": None,
        "unit": "",
        "percent": None,
        "extra": "",
        "groups": [],
        "updatedAt": now_iso_local(),
    }
