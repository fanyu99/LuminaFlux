"""Unified Agent quota query engine and background scheduler service."""
from __future__ import annotations

from collections import Counter
import logging
import threading
import time
from typing import Any, Callable

from backend.credential_store import CredentialStore, WindowsCredentialStore
from backend.quota_js_runner import QuotaJSRunner
from backend.quota_local import DEFAULT_CLI_TIMEOUT, list_cli_presets, query_local_provider
from backend.quota_models import (
    QuotaConfigError,
    QuotaError,
    make_error_quota_result,
    normalize_quota_result,
    parse_url_origin,
)

logger = logging.getLogger(__name__)
from backend.quota_presets import (
    HttpExecutor,
    execute_http_request,
    list_builtin_presets,
    query_builtin_preset,
)

DEFAULT_HTTP_TIMEOUT = 10.0

SUPPORTED_SOURCE_TYPES = (
    "remote_template",
    "remote_script",
    "local_cli",
)

INLINE_CREDENTIAL_FIELDS = ("apiKey", "accessToken", "userId", "cookie")


class QuotaService:
    """Coordinates remote presets, CC Switch JS scripts, local CLI commands, and scheduled polling."""

    def __init__(
        self,
        providers: list[dict[str, Any]] | None = None,
        credential_store: CredentialStore | None = None,
        on_quotas_updated: Callable[[list[dict[str, Any]]], Any] | None = None,
        js_runner: QuotaJSRunner | None = None,
        http_executor: HttpExecutor | None = None,
        poll_tick_seconds: float = 5.0,
    ) -> None:
        self._lock = threading.RLock()
        self._providers: list[dict[str, Any]] = []
        self._results: dict[str, dict[str, Any]] = {}
        self._last_fetched: dict[str, float] = {}
        self._observers: list[Callable[[list[dict[str, Any]]], Any]] = []
        self._busy_observers: list[Callable[[dict[str, Any]], Any]] = []
        self._in_flight_counts: Counter[str] = Counter()
        self._refresh_semaphore = threading.Semaphore(4)
        self._credential_store = credential_store or WindowsCredentialStore()
        self._on_quotas_updated = on_quotas_updated
        self._js_runner = js_runner or QuotaJSRunner()
        self._http_executor = http_executor or execute_http_request
        self._poll_tick_seconds = max(0.05, float(poll_tick_seconds))

        self._stop_event = threading.Event()
        self._paused = False
        self._thread: threading.Thread | None = None

        if on_quotas_updated is not None:
            self.subscribe(on_quotas_updated)

        if providers is not None:
            self.set_providers(providers, auto_refresh=False, notify=False)

    @property
    def credential_store(self) -> CredentialStore:
        return self._credential_store

    def subscribe(self, listener: Callable[[list[dict[str, Any]]], Any]) -> None:
        """Register an observer notified with the latest quota list on every state change."""
        if listener is None:
            return
        with self._lock:
            if listener not in self._observers:
                self._observers.append(listener)

    def unsubscribe(self, listener: Callable[[list[dict[str, Any]]], Any]) -> None:
        """Remove a previously registered quota observer."""
        with self._lock:
            if listener in self._observers:
                self._observers.remove(listener)

    def subscribe_busy(self, listener: Callable[[dict[str, Any]], Any]) -> None:
        """Register an observer notified when quota refresh starts or finishes."""
        if listener is None:
            return
        with self._lock:
            if listener not in self._busy_observers:
                self._busy_observers.append(listener)

    def unsubscribe_busy(self, listener: Callable[[dict[str, Any]], Any]) -> None:
        """Remove a previously registered busy-state observer."""
        with self._lock:
            if listener in self._busy_observers:
                self._busy_observers.remove(listener)

    @staticmethod
    def _provider_query_signature(p: dict[str, Any]) -> tuple[Any, ...]:
        extra = p.get("extraConfig")
        extra_key = tuple(sorted((str(k), str(v)) for k, v in extra.items())) if isinstance(extra, dict) else ()
        cmd = p.get("command")
        cmd_key = tuple(str(x) for x in cmd) if isinstance(cmd, list) else str(cmd or "")
        return (
            str(p.get("sourceType") or ""),
            str(p.get("template") or ""),
            str(p.get("baseUrl") or ""),
            str(p.get("credentialKey") or ""),
            str(p.get("script") or ""),
            str(p.get("cliPreset") or ""),
            cmd_key,
            extra_key,
        )

    def set_providers(
        self,
        providers: list[dict[str, Any]],
        auto_refresh: bool = True,
        notify: bool = True,
    ) -> list[str]:
        """Update provider configs, notify observers immediately, and auto-refresh changed/new enabled providers."""
        to_refresh: list[str] = []
        changed = False
        with self._lock:
            old_map = {str(p["id"]): p for p in self._providers if p.get("id")}
            cleaned = [dict(p) for p in (providers or []) if isinstance(p, dict) and p.get("id")]
            new_ids = {str(p["id"]) for p in cleaned}
            old_ids = set(old_map.keys())
            if old_ids != new_ids or len(cleaned) != len(self._providers):
                changed = True

            enabled_ids: set[str] = set()
            for p in cleaned:
                pid = str(p["id"])
                is_enabled = bool(p.get("enabled", True))
                old_p = old_map.get(pid)
                if is_enabled:
                    enabled_ids.add(pid)
                    if old_p is None:
                        changed = True
                        to_refresh.append(pid)
                    elif not bool(old_p.get("enabled", True)):
                        changed = True
                        to_refresh.append(pid)
                    elif self._provider_query_signature(old_p) != self._provider_query_signature(p):
                        changed = True
                        to_refresh.append(pid)
                    elif pid not in self._results:
                        to_refresh.append(pid)
                else:
                    if old_p is not None and bool(old_p.get("enabled", True)):
                        changed = True

            # Purge cached results for removed or disabled providers immediately.
            for pid in list(self._results.keys()):
                if pid not in enabled_ids:
                    self._results.pop(pid, None)
                    self._last_fetched.pop(pid, None)
                    changed = True

            self._providers = cleaned

        if changed and notify:
            self._emit_updated()

        if auto_refresh and to_refresh:
            self._refresh_subset_async(to_refresh)
        return to_refresh

    def get_providers(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(p) for p in self._providers]

    def get_latest_quotas(self) -> list[dict[str, Any]]:
        with self._lock:
            ordered: list[dict[str, Any]] = []
            for p in self._providers:
                if not p.get("enabled", True):
                    continue
                pid = str(p.get("id"))
                if pid in self._results:
                    ordered.append(dict(self._results[pid]))
            return ordered

    def _resolve_credentials(
        self,
        provider_cfg: dict[str, Any],
        override_credentials: dict[str, str] | None = None,
    ) -> dict[str, str]:
        resolved: dict[str, str] = {}
        cred_key = str(provider_cfg.get("credentialKey") or "").strip()
        if cred_key:
            try:
                stored = self._credential_store.get_credentials(cred_key)
                resolved.update(stored)
            except Exception as exc:
                logger.debug("Failed to read credentials for key %s: %s", cred_key, exc)

        # Support inline test credentials when testing an unsaved provider config.
        inline_dict = provider_cfg.get("credentials")
        if isinstance(inline_dict, dict):
            for k, v in inline_dict.items():
                if v is not None and str(v) != "":
                    resolved[str(k)] = str(v)
        for field in INLINE_CREDENTIAL_FIELDS:
            val = provider_cfg.get(field)
            if val is not None and str(val) != "":
                resolved[field] = str(val)

        if override_credentials:
            for k, v in override_credentials.items():
                if v is not None and str(v) != "":
                    resolved[str(k)] = str(v)
        return resolved

    def _execute_query(
        self,
        provider_cfg: dict[str, Any],
        credentials: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[dict[str, Any], Any]:
        source_type = str(provider_cfg.get("sourceType") or "").strip().lower()
        provider_id = str(provider_cfg.get("id") or "provider_unknown")
        name = str(provider_cfg.get("name") or provider_id)
        creds = self._resolve_credentials(provider_cfg, override_credentials=credentials)
        effective_timeout = (
            float(timeout)
            if timeout is not None
            else (DEFAULT_CLI_TIMEOUT if source_type == "local_cli" else DEFAULT_HTTP_TIMEOUT)
        )

        if source_type == "remote_template":
            return query_builtin_preset(
                provider_cfg,
                credentials=creds,
                http_executor=self._http_executor,
                timeout=effective_timeout,
            )

        if source_type == "remote_script":
            script = str(provider_cfg.get("script") or "").strip()
            if not script:
                raise QuotaConfigError("remote_script requires a non-empty JS script.")
            variables: dict[str, str] = {
                "baseUrl": str(provider_cfg.get("baseUrl") or "").strip(),
                "apiKey": creds.get("apiKey", ""),
                "accessToken": creds.get("accessToken", ""),
                "userId": creds.get("userId", ""),
                "cookie": creds.get("cookie", ""),
            }
            for k, v in creds.items():
                variables.setdefault(k, str(v))
            extra_cfg = provider_cfg.get("extraConfig")
            if isinstance(extra_cfg, dict):
                for k, v in extra_cfg.items():
                    if v is not None:
                        variables.setdefault(str(k), str(v))

            req_spec = self._js_runner.build_request(
                script,
                variables,
                timeout=min(5.0, effective_timeout),
                allowed_base_url=variables["baseUrl"],
            )
            allowed_origin = parse_url_origin(req_spec["url"])
            if self._http_executor is execute_http_request:
                http_resp = self._http_executor(
                    req_spec["url"],
                    method=req_spec.get("method", "GET"),
                    headers=req_spec.get("headers"),
                    body=req_spec.get("body"),
                    timeout=effective_timeout,
                    allowed_origin=allowed_origin,
                )
            else:
                http_resp = self._http_executor(
                    req_spec["url"],
                    method=req_spec.get("method", "GET"),
                    headers=req_spec.get("headers"),
                    body=req_spec.get("body"),
                    timeout=effective_timeout,
                )
            response_input = http_resp.get("bodyJson")
            if response_input is None:
                response_input = http_resp.get("bodyText", "")

            extracted = self._js_runner.run_extractor(
                script,
                response_input,
                context={
                    "status": http_resp.get("status"),
                    "headers": http_resp.get("headers", {}),
                    "baseUrl": variables["baseUrl"],
                },
                timeout=min(5.0, effective_timeout),
            )
            normalized = normalize_quota_result(
                extracted,
                provider_id=provider_id,
                name=name,
                source_type=source_type,
            )
            return normalized, http_resp

        if source_type == "local_cli":
            return query_local_provider(
                provider_cfg,
                js_runner=self._js_runner,
                timeout=effective_timeout,
            )

        raise QuotaConfigError(
            f"Unsupported quota sourceType {source_type!r}. Expected one of: {', '.join(SUPPORTED_SOURCE_TYPES)}"
        )

    def query_provider(
        self,
        provider_cfg: dict[str, Any],
        credentials: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Query a single provider and always return a standardized quota dict."""
        provider_id = str(provider_cfg.get("id") or "provider_unknown")
        name = str(provider_cfg.get("name") or provider_id)
        source_type = str(provider_cfg.get("sourceType") or "unknown").strip().lower()
        try:
            normalized, _raw = self._execute_query(provider_cfg, credentials=credentials, timeout=timeout)
            return normalized
        except Exception as exc:
            return make_error_quota_result(provider_id, name, source_type, str(exc))

    def test_provider(
        self,
        provider_cfg: dict[str, Any],
        credentials: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Run a provider query for the settings 'Test Script' action with full diagnostics."""
        start = time.monotonic()
        provider_id = str(provider_cfg.get("id") or "provider_test")
        name = str(provider_cfg.get("name") or provider_id)
        source_type = str(provider_cfg.get("sourceType") or "unknown").strip().lower()
        try:
            normalized, raw = self._execute_query(provider_cfg, credentials=credentials, timeout=timeout)
            duration_ms = int(round((time.monotonic() - start) * 1000))
            ok = bool(normalized.get("isValid", False))
            err = "" if ok else str(normalized.get("invalidMessage") or "")
            return {
                "ok": ok,
                "result": normalized,
                "rawResponse": raw,
                "error": err,
                "durationMs": duration_ms,
            }
        except QuotaError as exc:
            duration_ms = int(round((time.monotonic() - start) * 1000))
            err_msg = str(exc)
            return {
                "ok": False,
                "result": make_error_quota_result(provider_id, name, source_type, err_msg),
                "rawResponse": None,
                "error": err_msg,
                "durationMs": duration_ms,
            }
        except Exception as exc:
            duration_ms = int(round((time.monotonic() - start) * 1000))
            err_msg = str(exc)
            return {
                "ok": False,
                "result": make_error_quota_result(provider_id, name, source_type, err_msg),
                "rawResponse": None,
                "error": err_msg,
                "durationMs": duration_ms,
            }

    def _emit_updated(self) -> None:
        snapshot = self.get_latest_quotas()
        with self._lock:
            observers = list(self._observers)
        for listener in observers:
            try:
                listener(snapshot)
            except Exception:
                pass

    def _notify_busy(self, busy: bool, provider_ids: list[str] | None = None) -> None:
        payload = {
            "busy": bool(busy),
            "providerIds": list(provider_ids or []),
        }
        with self._lock:
            observers = list(self._busy_observers)
        for listener in observers:
            try:
                listener(payload)
            except Exception:
                pass

    def _begin_busy(self, provider_ids: list[str]) -> None:
        with self._lock:
            for pid in provider_ids:
                self._in_flight_counts[str(pid)] += 1
            active = sorted(self._in_flight_counts.keys())
        self._notify_busy(True, active)

    def _end_busy(self, provider_ids: list[str]) -> None:
        with self._lock:
            for pid in provider_ids:
                key = str(pid)
                self._in_flight_counts[key] -= 1
                if self._in_flight_counts[key] <= 0:
                    self._in_flight_counts.pop(key, None)
            remaining = sorted(self._in_flight_counts.keys())
        self._notify_busy(bool(remaining), remaining)

    def _refresh_subset_async(self, provider_ids: list[str]) -> None:
        ids = [str(pid) for pid in provider_ids if pid]
        if not ids:
            return

        def _worker() -> None:
            self._begin_busy(ids)
            try:
                with self._refresh_semaphore:
                    for pid in ids:
                        with self._lock:
                            target = next(
                                (dict(p) for p in self._providers if str(p.get("id")) == pid and p.get("enabled", True)),
                                None,
                            )
                        if target is None:
                            continue
                        result = self.query_provider(target)
                        fetched_at = time.monotonic()
                        with self._lock:
                            still_enabled = any(
                                str(p.get("id")) == pid and p.get("enabled", True)
                                for p in self._providers
                            )
                            if still_enabled:
                                self._results[pid] = result
                                self._last_fetched[pid] = fetched_at
                        self._emit_updated()
            finally:
                self._end_busy(ids)

        threading.Thread(target=_worker, name="QuotaAutoRefresh", daemon=True).start()

    def refresh_provider_async(self, provider_id: str) -> None:
        self._refresh_subset_async([str(provider_id)])

    def refresh_provider(self, provider_id: str) -> dict[str, Any] | None:
        pid = str(provider_id)
        with self._lock:
            target = next((dict(p) for p in self._providers if str(p.get("id")) == pid), None)
        if target is None:
            return None
        self._begin_busy([pid])
        try:
            result = self.query_provider(target)
            now = time.monotonic()
            with self._lock:
                if target.get("enabled", True):
                    self._results[pid] = result
                    self._last_fetched[pid] = now
            self._emit_updated()
            return result
        finally:
            self._end_busy([pid])

    def refresh_all(self, force: bool = False) -> list[dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            due: list[dict[str, Any]] = []
            for p in self._providers:
                if not p.get("enabled", True):
                    continue
                pid = str(p.get("id"))
                interval_min = int(p.get("intervalMinutes", 0) or 0)
                if force:
                    due.append(dict(p))
                elif interval_min > 0:
                    last = self._last_fetched.get(pid)
                    if last is None or (now - last) >= interval_min * 60.0:
                        due.append(dict(p))

        if not due:
            return self.get_latest_quotas()

        due_ids = [str(p.get("id")) for p in due]
        self._begin_busy(due_ids)
        try:
            for p in due:
                result = self.query_provider(p)
                fetched_at = time.monotonic()
                with self._lock:
                    pid = str(p.get("id"))
                    still_enabled = any(
                        str(item.get("id")) == pid and item.get("enabled", True)
                        for item in self._providers
                    )
                    if still_enabled:
                        self._results[pid] = result
                        self._last_fetched[pid] = fetched_at
            self._emit_updated()
            return self.get_latest_quotas()
        finally:
            self._end_busy(due_ids)

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            if not self.is_paused():
                try:
                    self.refresh_all(force=False)
                except Exception:
                    pass
            if self._stop_event.wait(self._poll_tick_seconds):
                break

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._poll_loop,
                name="QuotaPoller",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        with self._lock:
            t = self._thread
            self._thread = None
        if t is not None and t.is_alive():
            t.join(timeout=timeout)

    @staticmethod
    def list_presets() -> list[dict[str, Any]]:
        return list_builtin_presets()

    @staticmethod
    def list_cli_presets() -> list[dict[str, Any]]:
        return list_cli_presets()
