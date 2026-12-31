"""Built-in remote quota provider presets and HTTP request helper."""
from __future__ import annotations

import json
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

from backend.quota_models import (
    QuotaConfigError,
    QuotaError,
    is_private_or_loopback_host,
    normalize_quota_result,
    validate_quota_url,
)

NEW_API_QUOTA_DIVISOR = 500_000.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5
_SENSITIVE_REDIRECT_HEADERS = frozenset({
    "authorization",
    "cookie",
    "proxy-authorization",
    "new-api-user",
    "x-api-key",
    "x-token",
})
HttpExecutor = Callable[..., dict[str, Any]]


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validates redirect targets against SSRF/origin rules and strips credentials cross-origin."""

    def __init__(
        self,
        initial_origin: tuple[str, str, int],
        allowed_origin: tuple[str, str, int] | None,
        initial_is_private: bool,
        max_redirects: int = MAX_REDIRECTS,
    ) -> None:
        super().__init__()
        self._initial_origin = initial_origin
        self._allowed_origin = allowed_origin
        self._initial_is_private = initial_is_private
        self._max_redirects = max_redirects
        self._redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        self._redirect_count += 1
        if self._redirect_count > self._max_redirects:
            raise QuotaError(f"Too many HTTP redirects (limit {self._max_redirects})")

        target_url = urllib.parse.urljoin(req.full_url, newurl)
        target_origin = validate_quota_url(
            target_url,
            allowed_origin=self._allowed_origin,
            block_private=not self._initial_is_private,
            resolve_dns=not self._initial_is_private,
            error_cls=QuotaError,
        )

        new_req = super().redirect_request(req, fp, code, msg, headers, target_url)
        if new_req is not None and target_origin != self._initial_origin:
            for hdr_map in (new_req.headers, new_req.unredirected_hdrs):
                for key in list(hdr_map.keys()):
                    if key.lower() in _SENSITIVE_REDIRECT_HEADERS:
                        hdr_map.pop(key, None)
        return new_req


def execute_http_request(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: Any = None,
    timeout: float = 10.0,
    *,
    allowed_origin: tuple[str, str, int] | None = None,
    max_response_bytes: int = MAX_RESPONSE_BYTES,
) -> dict[str, Any]:
    """Perform a hardened HTTP request using stdlib `urllib.request`."""
    initial_origin = validate_quota_url(
        url,
        allowed_origin=allowed_origin,
        error_cls=QuotaError,
    )
    initial_is_private = is_private_or_loopback_host(initial_origin[1], resolve_dns=False)

    req_headers: dict[str, str] = {
        "User-Agent": "LuminaFlux/1.0",
        "Accept": "application/json",
    }
    if headers:
        for k, v in headers.items():
            if v is not None:
                req_headers[str(k)] = str(v)

    data_bytes: bytes | None = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
            if not any(k.lower() == "content-type" for k in req_headers):
                req_headers["Content-Type"] = "application/json"
        elif isinstance(body, (bytes, bytearray)):
            data_bytes = bytes(body)
        else:
            data_bytes = str(body).encode("utf-8")

    req = urllib.request.Request(
        url=url,
        data=data_bytes,
        headers=req_headers,
        method=str(method or "GET").upper(),
    )
    opener = urllib.request.build_opener(
        _SafeRedirectHandler(initial_origin, allowed_origin, initial_is_private)
    )

    try:
        with opener.open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", resp.getcode()))
            resp_headers = dict(resp.headers.items()) if resp.headers else {}
            raw_bytes = resp.read(max_response_bytes + 1)
            if len(raw_bytes) > max_response_bytes:
                raise QuotaError(
                    f"HTTP response exceeded maximum allowed size ({max_response_bytes} bytes)"
                )
            raw_text = raw_bytes.decode("utf-8", errors="replace")
    except QuotaError:
        raise
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        snippet = err_body.strip().replace("\n", " ")[:240]
        detail = f"HTTP {exc.code} {exc.reason}"
        if snippet:
            detail = f"{detail}: {snippet}"
        raise QuotaError(detail) from exc
    except urllib.error.URLError as exc:
        raise QuotaError(f"Network error: {exc.reason}") from exc
    except TimeoutError as exc:
        raise QuotaError("HTTP request timed out") from exc
    except OSError as exc:
        raise QuotaError(f"HTTP connection error: {exc}") from exc

    body_json: Any = None
    if raw_text.strip():
        try:
            body_json = json.loads(raw_text)
        except json.JSONDecodeError:
            body_json = None

    return {
        "status": status,
        "headers": resp_headers,
        "bodyText": raw_text,
        "bodyJson": body_json,
    }


def _join_url(base_url: str, path: str) -> str:
    b = (base_url or "").strip().rstrip("/")
    p = (path or "").strip()
    if not p.startswith("/"):
        p = "/" + p
    return b + p


def _to_float(val: Any, default: float | None = None) -> float | None:
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _format_windows_extra(windows: Any) -> str:
    if not isinstance(windows, list):
        return ""
    parts: list[str] = []
    for item in windows:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("name") or item.get("window") or "").strip()
        pct = _to_float(item.get("percent"))
        reset = str(item.get("resetIn") or item.get("reset_in") or item.get("reset") or "").strip()
        seg = ""
        if label and pct is not None:
            seg = f"{label}: {int(round(pct))}%"
        elif label:
            seg = label
        elif pct is not None:
            seg = f"{int(round(pct))}%"
        if seg and reset:
            seg = f"{seg} ({reset})"
        if seg:
            parts.append(seg)
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# Preset builders & extractors
# ---------------------------------------------------------------------------

def _build_deepseek_req(cfg: dict[str, Any], creds: dict[str, str]) -> dict[str, Any]:
    base_url = str(cfg.get("baseUrl") or "https://api.deepseek.com").strip()
    api_key = creds.get("apiKey") or creds.get("accessToken") or ""
    if not api_key:
        raise QuotaConfigError("DeepSeek requires apiKey credential.")
    return {
        "url": _join_url(base_url, "/user/balance"),
        "method": "GET",
        "headers": {"Authorization": f"Bearer {api_key}"},
    }


def _extract_deepseek(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise QuotaError("DeepSeek response must be a JSON object.")
    is_available = bool(data.get("is_available", False))
    infos = data.get("balance_infos")
    if isinstance(infos, list) and infos:
        # Prefer CNY/USD entry; fall back to first entry.
        chosen = infos[0]
        for entry in infos:
            if isinstance(entry, dict) and str(entry.get("currency", "")).upper() in ("CNY", "USD"):
                chosen = entry
                break
        currency = str(chosen.get("currency") or "CNY").upper()
        total_balance = _to_float(chosen.get("total_balance"), 0.0)
        granted = _to_float(chosen.get("granted_balance"), 0.0)
        topped_up = _to_float(chosen.get("topped_up_balance"), 0.0)
        extra_parts: list[str] = []
        if granted is not None:
            extra_parts.append(f"赠送: {granted:.2f}")
        if topped_up is not None:
            extra_parts.append(f"充值: {topped_up:.2f}")
        return {
            "isValid": is_available,
            "invalidMessage": "" if is_available else "余额不可用",
            "planName": "API 余额",
            "remaining": total_balance,
            "used": None,
            "total": None,
            "unit": currency,
            "extra": " · ".join(extra_parts),
        }
    return {
        "isValid": is_available,
        "invalidMessage": "" if is_available else "未返回 balance_infos",
        "planName": "API 余额",
        "unit": "CNY",
    }


def _build_new_api_req(cfg: dict[str, Any], creds: dict[str, str]) -> dict[str, Any]:
    base_url = str(cfg.get("baseUrl") or "").strip()
    if not base_url:
        raise QuotaConfigError("New API requires baseUrl.")
    token = creds.get("accessToken") or creds.get("apiKey") or ""
    if not token:
        raise QuotaConfigError("New API requires accessToken or apiKey credential.")
    headers: dict[str, str] = {"Authorization": f"Bearer {token}"}
    user_id = creds.get("userId") or ""
    if user_id:
        headers["New-Api-User"] = user_id
    return {
        "url": _join_url(base_url, "/api/user/self"),
        "method": "GET",
        "headers": headers,
    }


def _extract_new_api(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise QuotaError("New API response must be a JSON object.")
    if data.get("success") is False:
        return {
            "isValid": False,
            "invalidMessage": str(data.get("message") or "New API returned success=false"),
            "planName": "New API",
            "unit": "USD",
        }
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    raw_quota = _to_float(payload.get("quota"))
    raw_used = _to_float(payload.get("used_quota"))
    remaining = round(raw_quota / NEW_API_QUOTA_DIVISOR, 4) if raw_quota is not None else None
    used = round(raw_used / NEW_API_QUOTA_DIVISOR, 4) if raw_used is not None else None
    total = None
    if remaining is not None and used is not None:
        total = round(remaining + used, 4)
    plan = str(payload.get("group") or payload.get("display_name") or payload.get("username") or "New API")
    return {
        "isValid": True,
        "planName": plan,
        "remaining": remaining,
        "used": used,
        "total": total,
        "unit": "USD",
    }


def _build_sub2api_req(cfg: dict[str, Any], creds: dict[str, str]) -> dict[str, Any]:
    base_url = str(cfg.get("baseUrl") or "").strip()
    if not base_url:
        raise QuotaConfigError("Sub2API requires baseUrl.")
    extra_cfg = cfg.get("extraConfig") if isinstance(cfg.get("extraConfig"), dict) else {}
    endpoint = str(extra_cfg.get("endpoint") or "/api/v1/user/usage").strip()
    token = creds.get("apiKey") or creds.get("accessToken") or ""
    if not token:
        raise QuotaConfigError("Sub2API requires apiKey or accessToken credential.")
    return {
        "url": _join_url(base_url, endpoint),
        "method": "GET",
        "headers": {"Authorization": f"Bearer {token}"},
    }


def _extract_sub2api(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise QuotaError("Sub2API response must be a JSON object.")
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    is_valid = payload.get("isValid", payload.get("is_active", True)) is not False
    plan_name = str(payload.get("planName") or payload.get("plan_name") or "Sub2API")
    unit = str(payload.get("unit") or "USD")
    remaining = _to_float(payload.get("remaining"))
    used = _to_float(payload.get("used"))
    total = _to_float(payload.get("total"))
    extra = str(payload.get("extra") or "").strip()
    if not extra and "windows" in payload:
        extra = _format_windows_extra(payload.get("windows"))
    return {
        "isValid": is_valid,
        "invalidMessage": str(payload.get("invalidMessage") or ""),
        "planName": plan_name,
        "remaining": remaining,
        "used": used,
        "total": total,
        "unit": unit,
        "extra": extra,
    }


def _build_openrouter_req(cfg: dict[str, Any], creds: dict[str, str]) -> dict[str, Any]:
    base_url = str(cfg.get("baseUrl") or "https://openrouter.ai").strip()
    api_key = creds.get("apiKey") or creds.get("accessToken") or ""
    if not api_key:
        raise QuotaConfigError("OpenRouter requires apiKey credential.")
    return {
        "url": _join_url(base_url, "/api/v1/credits"),
        "method": "GET",
        "headers": {"Authorization": f"Bearer {api_key}"},
    }


def _extract_openrouter(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise QuotaError("OpenRouter response must be a JSON object.")
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    total = _to_float(payload.get("total_credits"))
    used = _to_float(payload.get("total_usage"))
    remaining = round(max(0.0, total - used), 4) if (total is not None and used is not None) else None
    return {
        "isValid": True,
        "planName": "OpenRouter Credits",
        "remaining": remaining,
        "used": used,
        "total": total,
        "unit": "USD",
    }


def _build_siliconflow_req(cfg: dict[str, Any], creds: dict[str, str]) -> dict[str, Any]:
    base_url = str(cfg.get("baseUrl") or "https://api.siliconflow.cn").strip()
    api_key = creds.get("apiKey") or creds.get("accessToken") or ""
    if not api_key:
        raise QuotaConfigError("SiliconFlow requires apiKey credential.")
    return {
        "url": _join_url(base_url, "/v1/user/info"),
        "method": "GET",
        "headers": {"Authorization": f"Bearer {api_key}"},
    }


def _extract_siliconflow(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise QuotaError("SiliconFlow response must be a JSON object.")
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    total_balance = _to_float(payload.get("totalBalance"))
    balance = _to_float(payload.get("balance"))
    charge_balance = _to_float(payload.get("chargeBalance"))
    remaining = total_balance if total_balance is not None else balance
    extra_parts: list[str] = []
    if balance is not None:
        extra_parts.append(f"赠送: {balance:.2f}")
    if charge_balance is not None:
        extra_parts.append(f"充值: {charge_balance:.2f}")
    is_valid = str(payload.get("status", "normal")).lower() not in ("disabled", "banned", "invalid")
    return {
        "isValid": is_valid,
        "planName": str(payload.get("name") or "SiliconFlow 余额"),
        "remaining": remaining,
        "used": None,
        "total": None,
        "unit": "CNY",
        "extra": " · ".join(extra_parts),
    }


BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "id": "deepseek",
        "name": "DeepSeek",
        "defaultBaseUrl": "https://api.deepseek.com",
        "requiredCredentials": ["apiKey"],
        "buildRequest": _build_deepseek_req,
        "extract": _extract_deepseek,
    },
    "new_api": {
        "id": "new_api",
        "name": "New API",
        "defaultBaseUrl": "",
        "requiredCredentials": ["accessToken", "userId"],
        "buildRequest": _build_new_api_req,
        "extract": _extract_new_api,
    },
    "sub2api": {
        "id": "sub2api",
        "name": "Sub2API",
        "defaultBaseUrl": "",
        "requiredCredentials": ["apiKey"],
        "buildRequest": _build_sub2api_req,
        "extract": _extract_sub2api,
    },
    "openrouter": {
        "id": "openrouter",
        "name": "OpenRouter",
        "defaultBaseUrl": "https://openrouter.ai",
        "requiredCredentials": ["apiKey"],
        "buildRequest": _build_openrouter_req,
        "extract": _extract_openrouter,
    },
    "siliconflow": {
        "id": "siliconflow",
        "name": "SiliconFlow",
        "defaultBaseUrl": "https://api.siliconflow.cn",
        "requiredCredentials": ["apiKey"],
        "buildRequest": _build_siliconflow_req,
        "extract": _extract_siliconflow,
    },
}


def list_builtin_presets() -> list[dict[str, Any]]:
    """Return UI-safe metadata for all built-in remote presets."""
    return [
        {
            "id": p["id"],
            "name": p["name"],
            "defaultBaseUrl": p["defaultBaseUrl"],
            "requiredCredentials": list(p["requiredCredentials"]),
        }
        for p in BUILTIN_PRESETS.values()
    ]


def get_builtin_preset(template_id: str) -> dict[str, Any] | None:
    return BUILTIN_PRESETS.get(str(template_id or "").strip().lower())


def query_builtin_preset(
    provider_cfg: dict[str, Any],
    credentials: dict[str, str] | None = None,
    http_executor: HttpExecutor = execute_http_request,
    timeout: float = 10.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Execute a built-in remote preset and return `(normalized_result, raw_response)`."""
    template_id = str(provider_cfg.get("template") or "").strip().lower()
    preset = get_builtin_preset(template_id)
    if preset is None:
        raise QuotaConfigError(f"Unknown built-in quota preset: {template_id!r}")

    creds = credentials if isinstance(credentials, dict) else {}
    req_spec = preset["buildRequest"](provider_cfg, creds)
    http_resp = http_executor(
        req_spec["url"],
        method=req_spec.get("method", "GET"),
        headers=req_spec.get("headers"),
        body=req_spec.get("body"),
        timeout=timeout,
    )
    body_json = http_resp.get("bodyJson")
    if body_json is None:
        raise QuotaError(
            f"Preset '{template_id}' expected JSON response (HTTP {http_resp.get('status')})."
        )

    extracted = preset["extract"](body_json)
    normalized = normalize_quota_result(
        extracted,
        provider_id=str(provider_cfg.get("id") or f"provider_{template_id}"),
        name=str(provider_cfg.get("name") or preset["name"]),
        source_type="remote_template",
    )
    return normalized, http_resp
