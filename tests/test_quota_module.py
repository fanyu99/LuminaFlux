"""Comprehensive tests for the Phase 3 Agent quota query module."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend import config as app_config
from backend.credential_store import InMemoryCredentialStore
from backend.quota_js_runner import QuotaJSRunner, substitute_variables
from backend.quota_models import (
    STANDARD_FIELDS,
    QuotaScriptError,
    make_error_quota_result,
    normalize_quota_result,
)
from backend.quota_ccswitch import read_ccswitch_quotas
from backend.quota_local import CLI_PRESETS
from backend.quota_presets import list_builtin_presets
from backend.quota_service import QuotaService


class _MockQuotaHTTPServer:
    """Thread-safe local HTTP server for end-to-end remote preset & JS script tests."""

    def __init__(self, handler_fn) -> None:
        outer = self
        self.requests: list[dict] = []

        class Handler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else ""
                outer.requests.append({
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": raw_body,
                })
                status, payload = handler_fn(self.command, self.path, self.headers, raw_body)
                data = (
                    payload.encode("utf-8")
                    if isinstance(payload, str)
                    else json.dumps(payload, ensure_ascii=False).encode("utf-8")
                )
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                self._handle()

            def do_POST(self) -> None:  # noqa: N802
                self._handle()

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)


class QuotaModelsAndConfigTests(unittest.TestCase):
    def test_normalize_quota_contract_and_missing_math(self) -> None:
        res = normalize_quota_result(
            {"remaining": 42.5, "used": 7.5, "unit": "CNY", "planName": "API 余额"},
            provider_id="provider_deepseek",
            name="DeepSeek",
            source_type="remote_script",
        )
        for field in STANDARD_FIELDS:
            self.assertIn(field, res)
        self.assertTrue(res["isValid"])
        self.assertEqual(res["total"], 50.0)
        self.assertEqual(res["percent"], 85)
        self.assertTrue(res["updatedAt"])

        res2 = normalize_quota_result(
            {"total": 100, "used": 25.5},
            provider_id="p2",
            name="P2",
            source_type="remote_template",
        )
        self.assertEqual(res2["remaining"], 74.5)
        self.assertEqual(res2["percent"], 74.5)

        res3 = normalize_quota_result(
            {"total": 20, "remaining": 5, "percent": 140},
            provider_id="p3",
            name="P3",
            source_type="remote_template",
        )
        self.assertEqual(res3["used"], 15.0)
        self.assertEqual(res3["percent"], 100)

        err = make_error_quota_result("p_err", "Err", "remote_script", "boom")
        for field in STANDARD_FIELDS:
            self.assertIn(field, err)
        self.assertFalse(err["isValid"])
        self.assertEqual(err["invalidMessage"], "boom")
        self.assertIsNone(err["remaining"])

    def test_credential_store_crud_and_plain_fallback(self) -> None:
        store = InMemoryCredentialStore()
        self.assertFalse(store.has_secret("k1"))
        store.set_credentials("k1", {"apiKey": "sk-test", "userId": "42"})
        self.assertTrue(store.has_secret("k1"))
        self.assertEqual(store.get_credentials("k1"), {"apiKey": "sk-test", "userId": "42"})

        store.set_secret("k_plain", "sk-plain-value")
        self.assertEqual(store.get_credentials("k_plain"), {"apiKey": "sk-plain-value"})

        store.delete_secret("k1")
        self.assertFalse(store.has_secret("k1"))
        self.assertEqual(store.get_credentials("k1"), {})

    def test_config_strips_secrets_and_clamps_quota_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(app_config, "get_app_data_dir", return_value=tmp):
                saved = app_config.save_config({
                    "quotas": [
                        {
                            "id": "provider_deepseek",
                            "name": "DeepSeek",
                            "enabled": True,
                            "sourceType": "remote_template",
                            "template": "deepseek",
                            "baseUrl": "https://api.deepseek.com",
                            "credentialKey": "luminaflux.quota.provider_deepseek",
                            "intervalMinutes": 9999,
                            "lowThresholdPercent": -10,
                            "apiKey": "sk-must-not-be-saved",
                            "accessToken": "tok-must-not-be-saved",
                            "cookie": "c=1",
                            "credentials": {"apiKey": "nested-secret"},
                            "extraConfig": {"endpoint": "/custom", "token": "drop-me"},
                        },
                        {
                            "id": "provider_deepseek",  # duplicate id ignored
                            "name": "Duplicate",
                        },
                    ]
                })
                raw_text = Path(app_config.get_config_path()).read_text(encoding="utf-8")
                self.assertNotIn("sk-must-not-be-saved", raw_text)
                self.assertNotIn("tok-must-not-be-saved", raw_text)
                self.assertNotIn("nested-secret", raw_text)
                self.assertNotIn("drop-me", raw_text)

                self.assertEqual(len(saved["quotas"]), 1)
                item = saved["quotas"][0]
                self.assertEqual(item["intervalMinutes"], 1440)
                self.assertEqual(item["lowThresholdPercent"], 0.0)
                self.assertEqual(item["extraConfig"], {"endpoint": "/custom"})


class RemotePresetE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        def router(method: str, path: str, headers, body: str):
            auth = headers.get("Authorization", "")
            if path == "/user/balance":
                if auth != "Bearer sk-ds":
                    return 401, {"error": "unauthorized"}
                return 200, {
                    "is_available": True,
                    "balance_infos": [{
                        "currency": "CNY",
                        "total_balance": "42.50",
                        "granted_balance": "10.00",
                        "topped_up_balance": "32.50",
                    }],
                }
            if path == "/api/user/self":
                if headers.get("New-Api-User") != "10086":
                    return 403, {"success": False, "message": "missing user header"}
                return 200, {
                    "success": True,
                    "data": {
                        "group": "vip",
                        "quota": 2500000,   # $5.00
                        "used_quota": 500000,  # $1.00
                    },
                }
            if path == "/api/v1/user/usage":
                return 200, {
                    "data": {
                        "is_active": True,
                        "plan_name": "Pro",
                        "remaining": 15,
                        "used": 5,
                        "total": 20,
                        "unit": "USD",
                        "windows": [
                            {"label": "5h", "percent": 90, "resetIn": "1h20m"},
                            {"label": "7d", "percent": 75},
                        ],
                    }
                }
            if path == "/api/v1/credits":
                return 200, {
                    "data": {
                        "total_credits": 25.0,
                        "total_usage": 6.25,
                    }
                }
            if path == "/v1/user/info":
                return 200, {
                    "data": {
                        "name": "sf-user",
                        "status": "normal",
                        "balance": "12.00",
                        "chargeBalance": "38.00",
                        "totalBalance": "50.00",
                    }
                }
            if path == "/fail-500":
                return 500, {"error": "server exploded"}
            return 404, {"error": "not found"}

        self.http = _MockQuotaHTTPServer(router)
        self.addCleanup(self.http.close)
        self.creds = InMemoryCredentialStore({
            "cred.ds": {"apiKey": "sk-ds"},
            "cred.newapi": {"accessToken": "na-tok", "userId": "10086"},
            "cred.sub": {"apiKey": "sub-key"},
            "cred.or": {"apiKey": "or-key"},
            "cred.sf": {"apiKey": "sf-key"},
        })
        self.service = QuotaService(credential_store=self.creds)

    def test_all_five_builtin_presets(self) -> None:
        preset_ids = {p["id"] for p in list_builtin_presets()}
        self.assertEqual(preset_ids, {"deepseek", "new_api", "sub2api", "openrouter", "siliconflow"})

        ds = self.service.query_provider({
            "id": "p_ds",
            "name": "DeepSeek",
            "sourceType": "remote_template",
            "template": "deepseek",
            "baseUrl": self.http.base_url,
            "credentialKey": "cred.ds",
        })
        self.assertTrue(ds["isValid"])
        self.assertEqual(ds["remaining"], 42.5)
        self.assertEqual(ds["unit"], "CNY")
        self.assertIn("赠送: 10.00", ds["extra"])

        na = self.service.query_provider({
            "id": "p_na",
            "name": "New API",
            "sourceType": "remote_template",
            "template": "new_api",
            "baseUrl": self.http.base_url,
            "credentialKey": "cred.newapi",
        })
        self.assertTrue(na["isValid"])
        self.assertEqual(na["remaining"], 5.0)
        self.assertEqual(na["used"], 1.0)
        self.assertEqual(na["total"], 6.0)
        self.assertEqual(na["unit"], "USD")
        self.assertEqual(na["planName"], "vip")

        sub = self.service.query_provider({
            "id": "p_sub",
            "name": "Sub2API",
            "sourceType": "remote_template",
            "template": "sub2api",
            "baseUrl": self.http.base_url,
            "credentialKey": "cred.sub",
        })
        self.assertTrue(sub["isValid"])
        self.assertEqual(sub["remaining"], 15.0)
        self.assertEqual(sub["percent"], 75)
        self.assertEqual(sub["extra"], "5h: 90% (1h20m) · 7d: 75%")

        or_res = self.service.query_provider({
            "id": "p_or",
            "name": "OpenRouter",
            "sourceType": "remote_template",
            "template": "openrouter",
            "baseUrl": self.http.base_url,
            "credentialKey": "cred.or",
        })
        self.assertTrue(or_res["isValid"])
        self.assertEqual(or_res["total"], 25.0)
        self.assertEqual(or_res["used"], 6.25)
        self.assertEqual(or_res["remaining"], 18.75)
        self.assertEqual(or_res["percent"], 75)

        sf = self.service.query_provider({
            "id": "p_sf",
            "name": "SiliconFlow",
            "sourceType": "remote_template",
            "template": "siliconflow",
            "baseUrl": self.http.base_url,
            "credentialKey": "cred.sf",
        })
        self.assertTrue(sf["isValid"])
        self.assertEqual(sf["remaining"], 50.0)
        self.assertEqual(sf["unit"], "CNY")

    def test_http_401_error_handling(self) -> None:
        self.creds.set_credentials("cred.bad", {"apiKey": "wrong"})
        res = self.service.test_provider({
            "id": "p_ds_bad",
            "name": "DeepSeek Bad",
            "sourceType": "remote_template",
            "template": "deepseek",
            "baseUrl": self.http.base_url,
            "credentialKey": "cred.bad",
        })
        self.assertFalse(res["ok"])
        self.assertFalse(res["result"]["isValid"])
        self.assertIn("401", res["error"])
        self.assertIsInstance(res["durationMs"], int)


class CCSwitchJSSandboxE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        def router(method: str, path: str, headers, body: str):
            if method == "GET" and path == "/v1/usage":
                if headers.get("Authorization") != "Bearer sk-cc":
                    return 401, {"error": "bad token"}
                return 200, {
                    "is_active": True,
                    "plan_name": "Pro Max",
                    "remaining": 42.5,
                    "used": 7.5,
                    "total": 50.0,
                    "unit": "USD",
                    "extra": "5h: 92% (1h20m) · 7d: 78%",
                }
            if method == "POST" and path == "/v2/query":
                parsed = json.loads(body or "{}")
                return 200, {
                    "user": headers.get("X-User-Id"),
                    "echo": parsed,
                    "quota_left": 80,
                    "quota_max": 100,
                }
            return 404, {"error": "not found"}

        self.http = _MockQuotaHTTPServer(router)
        self.addCleanup(self.http.close)
        self.creds = InMemoryCredentialStore({
            "cred.cc": {
                "apiKey": "sk-cc",
                "accessToken": "tok-cc",
                "userId": "u-777",
            }
        })
        self.runner = QuotaJSRunner()
        self.service = QuotaService(credential_store=self.creds, js_runner=self.runner)

    def test_substitute_variables_normalizes_trailing_slash(self) -> None:
        out = substitute_variables(
            {"url": "{{baseUrl}}/v1/usage", "headers": {"Authorization": "Bearer {{apiKey}}"}},
            {"baseUrl": "https://example.com/", "apiKey": "abc"},
        )
        self.assertEqual(out["url"], "https://example.com/v1/usage")
        self.assertEqual(out["headers"]["Authorization"], "Bearer abc")

    def test_cc_switch_get_script_e2e(self) -> None:
        script = """({
          request: {
            url: "{{baseUrl}}/v1/usage",
            method: "GET",
            headers: {
              "Authorization": "Bearer {{apiKey}}",
              "Accept": "application/json"
            }
          },
          extractor: function (response) {
            return {
              isValid: response && response.is_active !== false,
              planName: response.plan_name || "默认套餐",
              remaining: Number(response.remaining),
              used: Number(response.used),
              total: Number(response.total),
              unit: response.unit || "USD",
              extra: response.extra || ""
            };
          }
        })"""
        test_res = self.service.test_provider({
            "id": "p_cc",
            "name": "CC Switch Custom",
            "sourceType": "remote_script",
            "baseUrl": self.http.base_url + "/",
            "credentialKey": "cred.cc",
            "script": script,
        })
        self.assertTrue(test_res["ok"], test_res["error"])
        result = test_res["result"]
        self.assertEqual(result["planName"], "Pro Max")
        self.assertEqual(result["remaining"], 42.5)
        self.assertEqual(result["used"], 7.5)
        self.assertEqual(result["total"], 50.0)
        self.assertEqual(result["percent"], 85)
        self.assertEqual(result["extra"], "5h: 92% (1h20m) · 7d: 78%")
        self.assertIsNotNone(test_res["rawResponse"])

    def test_cc_switch_post_script_e2e(self) -> None:
        script = """({
          request: {
            url: "{{baseUrl}}/v2/query",
            method: "POST",
            headers: {
              "X-User-Id": "{{userId}}",
              "X-Token": "{{accessToken}}"
            },
            body: { scope: "quota", user: "{{userId}}" }
          },
          extractor: function (response) {
            return {
              isValid: true,
              planName: "POST Plan",
              remaining: response.quota_left,
              total: response.quota_max,
              unit: "pts",
              extra: "user=" + response.user
            };
          }
        })"""
        res = self.service.query_provider({
            "id": "p_cc_post",
            "name": "CC Post",
            "sourceType": "remote_script",
            "baseUrl": self.http.base_url,
            "credentialKey": "cred.cc",
            "script": script,
        })
        self.assertTrue(res["isValid"], res["invalidMessage"])
        self.assertEqual(res["remaining"], 80.0)
        self.assertEqual(res["used"], 20.0)
        self.assertEqual(res["percent"], 80)
        self.assertEqual(res["extra"], "user=u-777")

    def test_sandbox_blocks_require_and_process(self) -> None:
        bad_require = """({
          request: { url: "http://127.0.0.1/x", method: "GET" },
          extractor: function () {
            var fs = require('fs');
            return { remaining: fs.readdirSync('.').length };
          }
        })"""
        with self.assertRaises(QuotaScriptError):
            self.runner.run_extractor(bad_require, {})

        bad_process = """({
          request: { url: "http://127.0.0.1/x", method: "GET" },
          extractor: function () {
            return { planName: process.env.PATH };
          }
        })"""
        with self.assertRaises(QuotaScriptError):
            self.runner.run_extractor(bad_process, {})

    def test_sandbox_enforces_timeout_on_infinite_loop(self) -> None:
        loop_script = """({
          request: { url: "http://127.0.0.1/x", method: "GET" },
          extractor: function () {
            while (true) {}
          }
        })"""
        with self.assertRaises(QuotaScriptError) as ctx:
            self.runner.run_extractor(loop_script, {}, timeout=0.6)
        self.assertIn("timed out", str(ctx.exception).lower())

    def test_invalid_js_syntax_reported(self) -> None:
        res = self.service.test_provider({
            "id": "p_bad_js",
            "name": "Bad JS",
            "sourceType": "remote_script",
            "baseUrl": self.http.base_url,
            "script": "({ request: { url: ",
        })
        self.assertFalse(res["ok"])
        self.assertTrue(res["error"])


class LocalQueryEngineE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name)
        self.service = QuotaService(credential_store=InMemoryCredentialStore())

    def test_antigravity_preset_adapter(self) -> None:
        payload = {
            "status": "SUCCESS",
            "command": {"name": "usage", "data": {"groups": [
                {"name": "Gemini Models", "buckets": [
                    {"window": "weekly", "remaining_fraction": 0.5},
                    {"window": "5h", "remaining_fraction": 0.8},
                ]},
                {"name": "Claude and GPT models", "buckets": [
                    {"window": "5h", "remaining_fraction": 0.25},
                ]},
            ]}},
        }
        script = "import json; print(json.dumps(%r))" % (payload,)
        with patch.dict(CLI_PRESETS["antigravity"], {"command": [sys.executable, "-c", script]}):
            res = self.service.query_provider({
                "id": "agy", "name": "Antigravity", "sourceType": "local_cli", "cliPreset": "antigravity",
            })
        self.assertTrue(res["isValid"], res["invalidMessage"])
        self.assertEqual(res["percent"], 80)
        self.assertEqual(len(res["groups"]), 2)
        self.assertEqual(res["groups"][0]["name"], "Gemini Models")
        self.assertEqual(res["groups"][0]["limits"][1]["label"], "5h limit")
        self.assertIn("Gemini Models weekly: 50%", res["extra"])

    def test_claude_and_codex_preset_adapters(self) -> None:
        claude = {"blocks": [{"isActive": False, "totalTokens": 1}, {"isActive": True, "totalTokens": 1234, "costUSD": 1.5}]}
        codex = {"daily": [{"date": "Jan 01, 2027", "totalTokens": 99, "costUSD": 0.25}]}
        for pid, data, tokens in (("claude", claude, 1234), ("codex", codex, 99)):
            script = "import json; print(json.dumps(%r))" % (data,)
            with patch.dict(CLI_PRESETS[pid], {"command": [sys.executable, "-c", script]}):
                res = self.service.query_provider({
                    "id": pid, "name": pid, "sourceType": "local_cli", "cliPreset": pid,
                })
            self.assertTrue(res["isValid"], res["invalidMessage"])
            self.assertEqual(res["used"], float(tokens))
            self.assertEqual(res["unit"], "tokens")

    def test_removed_source_types_rejected(self) -> None:
        for st in ("local_script", "local_parser"):
            res = self.service.query_provider({"id": "x", "name": "x", "sourceType": st})
            self.assertFalse(res["isValid"])

    def test_local_cli_direct_json_and_extractor(self) -> None:
        direct = self.service.query_provider({
            "id": "cli_direct",
            "name": "CLI Direct",
            "sourceType": "local_cli",
            "command": [
                sys.executable,
                "-c",
                "import json; print(json.dumps({'remaining': 9, 'total': 10, 'unit': 'req'}))",
            ],
        })
        self.assertTrue(direct["isValid"], direct["invalidMessage"])
        self.assertEqual(direct["percent"], 90)
        self.assertEqual(direct["used"], 1.0)

        with_extractor = self.service.query_provider({
            "id": "cli_ext",
            "name": "CLI With JS",
            "sourceType": "local_cli",
            "command": [
                sys.executable,
                "-c",
                "print('REMAIN=12;TOTAL=20')",
            ],
            "script": """({
              request: { url: "http://localhost", method: "GET" },
              extractor: function (resp) {
                var m = String(resp).match(/REMAIN=(\\d+);TOTAL=(\\d+)/);
                return { isValid: true, remaining: Number(m[1]), total: Number(m[2]), unit: "credits" };
              }
            })""",
        })
        self.assertTrue(with_extractor["isValid"], with_extractor["invalidMessage"])
        self.assertEqual(with_extractor["remaining"], 12.0)
        self.assertEqual(with_extractor["percent"], 60)


class QuotaServiceSchedulerTests(unittest.TestCase):
    def test_refresh_all_skips_disabled_and_manual_only(self) -> None:
        updates: list[list[dict]] = []
        service = QuotaService(
            providers=[
                {
                    "id": "auto_p",
                    "name": "Auto",
                    "enabled": True,
                    "sourceType": "local_cli",
                    "command": [sys.executable, "-c", "import json; print(json.dumps({'remaining': 10, 'total': 20, 'unit': 'USD'}))"],
                    "intervalMinutes": 10,
                },
                {
                    "id": "manual_p",
                    "name": "Manual",
                    "enabled": True,
                    "sourceType": "local_cli",
                    "command": [sys.executable, "-c", "import json; print(json.dumps({'remaining': 5, 'total': 10, 'unit': 'USD'}))"],
                    "intervalMinutes": 0,
                },
                {
                    "id": "disabled_p",
                    "name": "Disabled",
                    "enabled": False,
                    "sourceType": "local_cli",
                    "command": [sys.executable, "-c", "import json; print(json.dumps({'remaining': 1, 'total': 10, 'unit': 'USD'}))"],
                    "intervalMinutes": 1,
                },
            ],
            credential_store=InMemoryCredentialStore(),
            on_quotas_updated=lambda items: updates.append(items),
            poll_tick_seconds=0.1,
        )

        # Scheduled (non-force) refresh only polls enabled providers with intervalMinutes > 0.
        auto_results = service.refresh_all(force=False)
        self.assertEqual([r["id"] for r in auto_results], ["auto_p"])
        self.assertEqual(len(updates), 1)

        # Forced refresh polls both enabled providers, still skipping disabled.
        forced_results = service.refresh_all(force=True)
        self.assertEqual([r["id"] for r in forced_results], ["auto_p", "manual_p"])
        self.assertEqual(len(updates), 2)

        # Pause/resume state works cleanly.
        self.assertFalse(service.is_paused())
        service.pause()
        self.assertTrue(service.is_paused())
        service.resume()
        self.assertFalse(service.is_paused())

        service.start()
        time.sleep(0.15)
        service.stop()

    def test_observer_pattern_notifies_on_add_disable_delete_and_auto_refreshes(self) -> None:
        events: list[list[str]] = []
        busy_states: list[bool] = []
        ready = threading.Event()

        def on_update(items: list[dict]) -> None:
            ids = [r["id"] for r in items]
            events.append(ids)
            if "p_obs" in ids:
                ready.set()

        def on_busy(ev: dict) -> None:
            busy_states.append(bool(ev.get("busy")))

        service = QuotaService(credential_store=InMemoryCredentialStore())
        service.subscribe(on_update)
        service.subscribe_busy(on_busy)

        p_enabled = {
            "id": "p_obs",
            "name": "Observer Test",
            "enabled": True,
            "sourceType": "local_cli",
            "command": [sys.executable, "-c", "import json; print(json.dumps({'remaining': 4, 'total': 10, 'unit': 'USD'}))"],
            "intervalMinutes": 0,
        }
        # Adding an enabled provider immediately triggers an event-driven auto-refresh.
        service.set_providers([p_enabled], auto_refresh=True)
        self.assertTrue(ready.wait(timeout=3.0))
        self.assertEqual([r["id"] for r in service.get_latest_quotas()], ["p_obs"])
        self.assertIn(True, busy_states)
        self.assertIn(False, busy_states)

        # Disabling removes it immediately and notifies observers without manual refresh.
        p_disabled = dict(p_enabled, enabled=False)
        service.set_providers([p_disabled], auto_refresh=True)
        self.assertEqual(service.get_latest_quotas(), [])
        self.assertEqual(events[-1], [])

        # Re-enabling triggers another auto-refresh.
        ready.clear()
        service.set_providers([p_enabled], auto_refresh=True)
        self.assertTrue(ready.wait(timeout=3.0))
        self.assertEqual([r["id"] for r in service.get_latest_quotas()], ["p_obs"])

        # Deleting removes it immediately and notifies observers.
        service.set_providers([], auto_refresh=True)
        self.assertEqual(service.get_latest_quotas(), [])
        self.assertEqual(events[-1], [])

        # Unsubscribe stops future callbacks.
        count_before = len(events)
        service.unsubscribe(on_update)
        service.set_providers([p_enabled], auto_refresh=False)
        self.assertEqual(len(events), count_before)


if __name__ == "__main__":
    unittest.main()


class CCSwitchImportTests(unittest.TestCase):
    def test_reads_usage_script_providers(self) -> None:
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "cc-switch.db"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE providers (id TEXT, app_type TEXT, name TEXT, settings_config TEXT, meta TEXT)")
            rows = [
                ("a", "claude", "DS", json.dumps({"env": {"ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic", "ANTHROPIC_API_KEY": "k1"}}),
                 json.dumps({"usage_script": {"enabled": True, "code": "", "templateType": "balance", "autoQueryInterval": 5}})),
                ("b", "codex", "Custom", json.dumps({"auth": {"OPENAI_API_KEY": "k2"}, "config": 'base_url = "https://x.test/v1"'}),
                 json.dumps({"usage_script": {"enabled": True, "code": "({request:{url:'{{baseUrl}}/u'},extractor:function(r){return {}}})"}})),
                ("c", "claude", "Off", json.dumps({"env": {}}), json.dumps({"usage_script": {"enabled": False}})),
                ("d", "claude", "None", json.dumps({"env": {}}), "{}"),
            ]
            conn.executemany("INSERT INTO providers VALUES (?,?,?,?,?)", rows)
            conn.commit()
            conn.close()
            found = read_ccswitch_quotas(db)
        self.assertEqual(len(found), 2)
        ds, custom = found[0]["config"], found[1]["config"]
        self.assertEqual((ds["sourceType"], ds["template"], ds["baseUrl"]), ("remote_template", "deepseek", "https://api.deepseek.com"))
        self.assertEqual(ds["intervalMinutes"], 5)
        self.assertEqual(found[0]["credentials"], {"apiKey": "k1"})
        self.assertEqual((custom["sourceType"], custom["baseUrl"]), ("remote_script", "https://x.test/v1"))
        self.assertNotIn("apiKey", ds)

    def test_reads_db_path_with_hash_character(self) -> None:
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / "user#name"
            sub.mkdir()
            db = sub / "cc-switch.db"
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE providers (id TEXT, app_type TEXT, name TEXT, settings_config TEXT, meta TEXT)")
            conn.execute(
                "INSERT INTO providers VALUES (?,?,?,?,?)",
                (
                    "a",
                    "claude",
                    "DS",
                    json.dumps({"env": {"ANTHROPIC_BASE_URL": "https://api.deepseek.com", "ANTHROPIC_API_KEY": "k1"}}),
                    json.dumps({"usage_script": {"enabled": True, "code": "", "templateType": "balance"}}),
                ),
            )
            conn.commit()
            conn.close()
            found = read_ccswitch_quotas(db)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["credentials"], {"apiKey": "k1"})


class QuotaSecurityAndConcurrencyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = QuotaJSRunner()

    def test_sandbox_blocks_prototype_escape_and_eval(self) -> None:
        vectors = [
            '({ request: { url: "https://example.com" }, extractor: function(r) { return { x: r.constructor.constructor("return process")() }; } })',
            '({ request: { url: "https://example.com" }, extractor: function() { return { x: this.constructor.constructor("return process")() }; } })',
            '({ request: { url: "https://example.com" }, extractor: function() { return { x: eval("1+1") }; } })',
            '({ request: { url: "https://example.com" }, extractor: function() { return { x: Function("return 1")() }; } })',
        ]
        for script in vectors:
            with self.assertRaises(QuotaScriptError):
                self.runner.run_extractor(script, {"a": 1})

    def test_script_size_cap_enforced(self) -> None:
        from backend.quota_js_runner import MAX_SCRIPT_BYTES

        oversized = "/* " + ("a" * (MAX_SCRIPT_BYTES + 100)) + " */ ({ request: { url: 'https://example.com' }, extractor: function() { return {}; } })"
        with self.assertRaises(QuotaScriptError) as ctx:
            self.runner.run_extractor(oversized, {})
        self.assertIn("size", str(ctx.exception).lower())

    def test_same_origin_and_https_enforced_for_remote_script(self) -> None:
        evil_host = '({ request: { url: "https://evil.example.com/steal", method: "GET" }, extractor: function() { return {}; } })'
        with self.assertRaises(QuotaScriptError) as ctx:
            self.runner.build_request(evil_host, {"baseUrl": "https://api.example.com"})
        self.assertIn("origin", str(ctx.exception).lower())

        scheme_downgrade = '({ request: { url: "http://api.example.com/v1", method: "GET" }, extractor: function() { return {}; } })'
        with self.assertRaises(QuotaScriptError):
            self.runner.build_request(scheme_downgrade, {"baseUrl": "https://api.example.com"})

        http_no_base = '({ request: { url: "http://example.com/usage", method: "GET" }, extractor: function() { return {}; } })'
        with self.assertRaises(QuotaScriptError):
            self.runner.build_request(http_no_base, {})

        https_no_base = '({ request: { url: "https://example.com/usage", method: "GET" }, extractor: function() { return {}; } })'
        spec = self.runner.build_request(https_no_base, {})
        self.assertEqual(spec["url"], "https://example.com/usage")

    def test_ssrf_metadata_and_userinfo_blocked(self) -> None:
        from backend.quota_models import QuotaError, validate_quota_url

        blocked = [
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1/",
            "https://good.com@evil.com/x",
            "file:///C:/Windows/win.ini",
        ]
        for bad_url in blocked:
            with self.assertRaises(QuotaError):
                validate_quota_url(bad_url)

    def test_redirect_security_and_response_size_cap(self) -> None:
        from backend.quota_models import QuotaError
        from backend.quota_presets import execute_http_request

        received_on_b: list[dict[str, str]] = []

        class TargetHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                received_on_b.append({k.lower(): v for k, v in self.headers.items()})
                body = json.dumps({"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "9.00"}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

        srv_b = ThreadingHTTPServer(("127.0.0.1", 0), TargetHandler)
        port_b = srv_b.server_address[1]
        th_b = threading.Thread(target=srv_b.serve_forever, daemon=True)
        th_b.start()
        self.addCleanup(lambda: (srv_b.shutdown(), srv_b.server_close(), th_b.join(timeout=2.0)))

        def router_a(method: str, path: str, headers, body: str):
            return 200, {"ok": True}

        class RedirectHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/redir-file":
                    self.send_response(302)
                    self.send_header("Location", "file:///etc/passwd")
                    self.end_headers()
                    return
                if self.path == "/redir-b":
                    self.send_response(302)
                    self.send_header("Location", f"http://127.0.0.1:{port_b}/target")
                    self.end_headers()
                    return
                if self.path == "/big":
                    data = b"x" * 2048
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(404)
                self.end_headers()

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

        srv_a = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        port_a = srv_a.server_address[1]
        th_a = threading.Thread(target=srv_a.serve_forever, daemon=True)
        th_a.start()
        self.addCleanup(lambda: (srv_a.shutdown(), srv_a.server_close(), th_a.join(timeout=2.0)))

        # 1. Redirect to file:// rejected
        with self.assertRaises(QuotaError):
            execute_http_request(f"http://127.0.0.1:{port_a}/redir-file")

        # 2. Cross-origin redirect rejected when allowed_origin is pinned (remote_script)
        with self.assertRaises(QuotaError):
            execute_http_request(
                f"http://127.0.0.1:{port_a}/redir-b",
                allowed_origin=("http", "127.0.0.1", port_a),
            )

        # 3. Cross-origin redirect without origin pinning succeeds and strips Authorization
        resp = execute_http_request(
            f"http://127.0.0.1:{port_a}/redir-b",
            headers={"Authorization": "Bearer secret-token"},
        )
        self.assertEqual(resp["status"], 200)
        self.assertEqual(len(received_on_b), 1)
        self.assertNotIn("authorization", received_on_b[0])

        # 4. Response exceeding max_response_bytes raises QuotaError
        with self.assertRaises(QuotaError) as ctx:
            execute_http_request(f"http://127.0.0.1:{port_a}/big", max_response_bytes=512)
        self.assertIn("size", str(ctx.exception).lower())

    def test_overlapping_async_refreshes_keep_busy_until_last_finishes(self) -> None:
        gate_a = threading.Event()
        gate_b = threading.Event()
        started_a = threading.Event()
        started_b = threading.Event()
        busy_events: list[tuple[bool, list[str]]] = []

        def fake_query(cfg):
            pid = cfg["id"]
            if pid == "pa":
                started_a.set()
                gate_a.wait(timeout=3.0)
            else:
                started_b.set()
                gate_b.wait(timeout=3.0)
            return normalize_quota_result(
                {"isValid": True, "remaining": 5, "total": 10},
                provider_id=pid,
                name=pid,
                source_type="local_cli",
            )

        service = QuotaService(
            providers=[
                {"id": "pa", "name": "A", "enabled": True, "sourceType": "local_cli"},
                {"id": "pb", "name": "B", "enabled": True, "sourceType": "local_cli"},
            ],
            credential_store=InMemoryCredentialStore(),
        )
        service.query_provider = fake_query  # type: ignore[method-assign]
        service.subscribe_busy(lambda ev: busy_events.append((bool(ev["busy"]), list(ev["providerIds"]))))

        service.refresh_provider_async("pa")
        self.assertTrue(started_a.wait(timeout=2.0))
        service.refresh_provider_async("pb")
        self.assertTrue(started_b.wait(timeout=2.0))

        # Finish A while B is still blocked -> busy must remain True.
        gate_a.set()
        time.sleep(0.15)
        self.assertTrue(busy_events[-1][0], f"Expected busy=True while pb still running, got {busy_events}")
        self.assertIn("pb", busy_events[-1][1])

        # Finish B -> busy must transition to False.
        gate_b.set()
        time.sleep(0.15)
        self.assertFalse(busy_events[-1][0], f"Expected busy=False after all finished, got {busy_events}")
        self.assertEqual(busy_events[-1][1], [])
