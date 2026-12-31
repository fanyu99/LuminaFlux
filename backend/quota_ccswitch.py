"""Import quota (usage query) configuration directly from a local CC Switch database."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

from backend.quota_models import QuotaError

DEFAULT_DB_RELATIVE = Path(".cc-switch") / "cc-switch.db"
SUPPORTED_APPS = ("claude", "codex")
_BASE_URL_RE = re.compile(r"""base_url\s*=\s*["']([^"']+)["']""")


def default_db_path() -> Path:
    return Path(os.path.expanduser("~")) / DEFAULT_DB_RELATIVE


def _loads(text: Any) -> dict[str, Any]:
    try:
        val = json.loads(text) if isinstance(text, str) else {}
    except (TypeError, ValueError):
        return {}
    return val if isinstance(val, dict) else {}


def _extract_endpoint(app_type: str, settings: dict[str, Any]) -> tuple[str, str]:
    """Return `(base_url, api_key)` from a provider's `settings_config`."""
    if app_type == "claude":
        env = settings.get("env") if isinstance(settings.get("env"), dict) else {}
        key = env.get("ANTHROPIC_AUTH_TOKEN") or env.get("ANTHROPIC_API_KEY") or ""
        return str(env.get("ANTHROPIC_BASE_URL") or "").strip(), str(key).strip()
    if app_type == "codex":
        auth = settings.get("auth") if isinstance(settings.get("auth"), dict) else {}
        cfg_text = settings.get("config")
        m = _BASE_URL_RE.search(cfg_text) if isinstance(cfg_text, str) else None
        return (m.group(1).strip() if m else ""), str(auth.get("OPENAI_API_KEY") or "").strip()
    return "", ""


def read_ccswitch_quotas(db_path: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Read providers with an enabled `usage_script` from CC Switch.

    Returns entries `{"config": <quota provider dict>, "credentials": {...}}`.
    Secrets are never placed in `config`; the caller stores them in the credential store.
    """
    path = Path(db_path) if db_path else default_db_path()
    if not path.is_file():
        raise QuotaError(f"未找到 CC Switch 数据库：{path}")

    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=3.0)
    except sqlite3.Error as exc:
        raise QuotaError(f"无法打开 CC Switch 数据库：{exc}") from exc

    try:
        rows = conn.execute(
            "SELECT id, app_type, name, settings_config, meta FROM providers "
            "WHERE app_type IN (?, ?)",
            SUPPORTED_APPS,
        ).fetchall()
    except sqlite3.Error as exc:
        raise QuotaError(f"读取 CC Switch 供应商失败：{exc}") from exc
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    for pid, app_type, name, settings_raw, meta_raw in rows:
        usage = _loads(meta_raw).get("usage_script")
        if not isinstance(usage, dict) or not usage.get("enabled"):
            continue

        base_url, api_key = _extract_endpoint(str(app_type), _loads(settings_raw))
        base_url = str(usage.get("baseUrl") or base_url).strip()
        api_key = str(usage.get("apiKey") or api_key).strip()
        code = str(usage.get("code") or "").strip()
        template_type = str(usage.get("templateType") or "").strip()

        cfg: dict[str, Any] = {
            "id": f"ccswitch_{app_type}_{pid}",
            "name": f"{name} · CC Switch",
            "enabled": True,
            "baseUrl": base_url,
            "credentialKey": f"luminaflux.quota.ccswitch_{app_type}_{pid}",
            "intervalMinutes": max(0, int(usage.get("autoQueryInterval") or 0)),
            "lowThresholdPercent": 10,
        }
        if code:
            cfg.update(sourceType="remote_script", script=code)
        elif template_type == "balance":
            # CC Switch's built-in "balance" template is the DeepSeek-style /user/balance API.
            cfg.update(sourceType="remote_template", template="deepseek")
            # Balance API lives at the site root, not under the Anthropic/OpenAI-compatible path.
            cfg["baseUrl"] = re.sub(r"/(anthropic|v1)/?$", "", base_url.rstrip("/"))
        else:
            continue  # e.g. official_subscription: no HTTP query to replicate.
        if not base_url or not api_key:
            continue

        results.append({"config": cfg, "credentials": {"apiKey": api_key}})
    return results
