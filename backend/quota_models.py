"""Standardized Agent quota models, normalization, and error types."""
from __future__ import annotations

from datetime import datetime
import ipaddress
import math
import socket
from typing import Any
from urllib.parse import urlsplit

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


_BLOCKED_METADATA_HOSTS = frozenset({
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
    "metadata.azure.internal",
    "metadata.tencentyun.com",
})
_BLOCKED_METADATA_IPS = frozenset({
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("100.100.100.200"),
})


def parse_url_origin(url: str, *, error_cls: type[Exception] = QuotaError) -> tuple[str, str, int]:
    """Parse an HTTP(S) URL and return its normalized `(scheme, hostname, port)` origin.

    Rejects non-HTTP(S) schemes, whitespace/control chars, missing hostnames, and
    embedded userinfo (`https://good.com@evil.com`) to prevent parser-confusion SSRF.
    """
    raw = str(url or "").strip()
    if not raw:
        raise error_cls("URL is required.")
    if any(ord(c) < 32 or c.isspace() for c in raw):
        raise error_cls("URL must not contain control characters or whitespace.")

    parsed = urlsplit(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise error_cls(f"URL must use http:// or https:// (got: {raw!r})")
    if parsed.username is not None or parsed.password is not None:
        raise error_cls("URL must not contain embedded userinfo credentials.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise error_cls(f"URL must include a valid hostname (got: {raw!r})")

    try:
        port = parsed.port
    except ValueError as exc:
        raise error_cls(f"URL has an invalid port (got: {raw!r})") from exc
    if port is None:
        port = 443 if scheme == "https" else 80
    return (scheme, hostname, int(port))


def _is_metadata_or_unsafe_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj in _BLOCKED_METADATA_IPS
        or ip_obj.is_link_local
        or ip_obj.is_unspecified
        or ip_obj.is_multicast
    )


def _is_private_or_unsafe_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj in _BLOCKED_METADATA_IPS
        or ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or ip_obj.is_multicast
    )


def is_blocked_metadata_host(hostname: str) -> bool:
    """Return True if `hostname` targets a known cloud metadata endpoint or link-local IP."""
    h = str(hostname or "").strip().lower().rstrip(".")
    if not h:
        return False
    if h in _BLOCKED_METADATA_HOSTS:
        return True
    try:
        ip_obj = ipaddress.ip_address(h)
    except ValueError:
        return False
    return _is_metadata_or_unsafe_ip(ip_obj)


def is_private_or_loopback_host(hostname: str, *, resolve_dns: bool = False) -> bool:
    """Return True if `hostname` is localhost, a private/loopback IP, or resolves to one."""
    h = str(hostname or "").strip().lower().rstrip(".")
    if not h:
        return False
    if h == "localhost" or h.endswith(".localhost"):
        return True
    try:
        ip_obj = ipaddress.ip_address(h)
        return _is_private_or_unsafe_ip(ip_obj)
    except ValueError:
        pass
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(h, None)
        except OSError:
            return False
        for info in infos:
            addr = info[4][0]
            try:
                ip_obj = ipaddress.ip_address(addr)
            except ValueError:
                continue
            if _is_private_or_unsafe_ip(ip_obj):
                return True
    return False


def validate_quota_url(
    url: str,
    *,
    require_https: bool = False,
    allowed_origin: tuple[str, str, int] | None = None,
    block_private: bool = False,
    resolve_dns: bool = False,
    error_cls: type[Exception] = QuotaError,
) -> tuple[str, str, int]:
    """Validate a quota query URL and return its normalized origin `(scheme, host, port)`."""
    origin = parse_url_origin(url, error_cls=error_cls)
    scheme, hostname, port = origin
    if require_https and scheme != "https":
        raise error_cls(f"URL must use https:// (got: {scheme}://{hostname})")
    if is_blocked_metadata_host(hostname):
        raise error_cls(f"Blocked metadata/link-local host: {hostname}")
    if block_private and is_private_or_loopback_host(hostname, resolve_dns=resolve_dns):
        raise error_cls(f"Blocked private/loopback redirect target: {hostname}")
    if allowed_origin is not None and origin != allowed_origin:
        raise error_cls(
            f"URL origin {scheme}://{hostname}:{port} does not match allowed baseUrl origin "
            f"{allowed_origin[0]}://{allowed_origin[1]}:{allowed_origin[2]}"
        )
    return origin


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
