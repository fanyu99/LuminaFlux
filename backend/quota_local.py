"""Local Agent quota query engine: built-in tool parsers, Python scripts, and CLI commands."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any

from backend.quota_js_runner import QuotaJSRunner
from backend.quota_models import (
    QuotaConfigError,
    QuotaError,
    QuotaScriptError,
    normalize_quota_result,
)

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _parse_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        # Heuristic: milliseconds epoch
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return None
    return None


def _to_int(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _iter_files(root_dir: Path, extensions: tuple[str, ...]) -> list[Path]:
    if not root_dir.exists():
        return []
    files: list[Path] = []
    if root_dir.is_file():
        if root_dir.suffix.lower() in extensions:
            files.append(root_dir)
        return files
    for dirpath, _dirnames, filenames in os.walk(root_dir):
        for fname in filenames:
            if fname.lower().endswith(extensions):
                files.append(Path(dirpath) / fname)
    return files


def _resolve_total_limit(cfg: dict[str, Any]) -> float | None:
    extra_cfg = cfg.get("extraConfig")
    if isinstance(extra_cfg, dict):
        limit = _to_float(extra_cfg.get("totalLimit"))
        if limit is not None and limit > 0:
            return limit
    return None


# ---------------------------------------------------------------------------
# Built-in Local Parsers
# ---------------------------------------------------------------------------

def _parse_claude_code(cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    data_dir = Path(cfg.get("dataDir") or (Path.home() / ".claude" / "projects")).expanduser()
    files = _iter_files(data_dir, (".jsonl",))
    now = datetime.now(tz=timezone.utc)
    cutoff_5h = now - timedelta(hours=5)
    cutoff_7d = now - timedelta(days=7)

    total_tokens = 0
    tokens_5h = 0
    tokens_7d = 0
    records = 0

    for fp in files:
        try:
            with fp.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                    usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else obj.get("usage")
                    if not isinstance(usage, dict):
                        continue
                    step_tokens = (
                        _to_int(usage.get("input_tokens"))
                        + _to_int(usage.get("output_tokens"))
                        + _to_int(usage.get("cache_read_input_tokens"))
                        + _to_int(usage.get("cache_creation_input_tokens"))
                    )
                    if step_tokens <= 0:
                        continue
                    records += 1
                    total_tokens += step_tokens
                    ts = _parse_timestamp(obj.get("timestamp") or msg.get("timestamp"))
                    if ts is not None:
                        if ts >= cutoff_5h:
                            tokens_5h += step_tokens
                        if ts >= cutoff_7d:
                            tokens_7d += step_tokens
        except OSError:
            continue

    total_limit = _resolve_total_limit(cfg)
    raw_summary = {
        "dataDir": str(data_dir),
        "filesScanned": len(files),
        "records": records,
        "totalTokens": total_tokens,
        "tokens5h": tokens_5h,
        "tokens7d": tokens_7d,
    }
    extra = f"5h: {tokens_5h:,} tok · 7d: {tokens_7d:,} tok"
    extracted: dict[str, Any] = {
        "isValid": True,
        "planName": "Claude Code Local",
        "used": float(total_tokens),
        "total": total_limit,
        "remaining": max(0.0, total_limit - total_tokens) if total_limit is not None else None,
        "unit": "tokens",
        "extra": extra,
    }
    return extracted, raw_summary


def _parse_codex(cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    data_dir = Path(cfg.get("dataDir") or (Path.home() / ".codex" / "sessions")).expanduser()
    files = _iter_files(data_dir, (".jsonl",))

    total_tokens = 0
    records = 0
    latest_rate_limits: dict[str, Any] | None = None
    latest_rl_ts: datetime | None = None

    for fp in files:
        try:
            with fp.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
                    event_type = str(payload.get("type") or obj.get("type") or "").lower()
                    ts = _parse_timestamp(obj.get("timestamp") or payload.get("timestamp"))

                    # Token usage extraction
                    info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
                    usage = (
                        info.get("last_token_usage")
                        if isinstance(info.get("last_token_usage"), dict)
                        else payload.get("usage")
                    )
                    if isinstance(usage, dict):
                        step_total = _to_int(usage.get("total_tokens"))
                        if step_total <= 0:
                            step_total = _to_int(usage.get("input_tokens")) + _to_int(usage.get("output_tokens"))
                        if step_total > 0:
                            total_tokens += step_total
                            records += 1
                    elif event_type == "token_count" and isinstance(info.get("total_token_usage"), dict):
                        ttu = info["total_token_usage"]
                        step_total = _to_int(ttu.get("total_tokens"))
                        if step_total > total_tokens:
                            total_tokens = step_total
                            records += 1

                    # Rate limit extraction
                    rl = payload.get("rate_limits") if isinstance(payload.get("rate_limits"), dict) else None
                    if rl:
                        if latest_rl_ts is None or (ts is not None and ts >= latest_rl_ts):
                            latest_rate_limits = rl
                            latest_rl_ts = ts
        except OSError:
            continue

    extra_parts: list[str] = []
    percent: float | None = None
    if latest_rate_limits:
        for label, key in (("5h", "primary"), ("7d", "secondary")):
            win = latest_rate_limits.get(key)
            if isinstance(win, dict):
                used_pct = _to_float(win.get("used_percent"))
                if used_pct is not None:
                    rem_pct = max(0.0, min(100.0, 100.0 - used_pct))
                    if percent is None:
                        percent = rem_pct
                    extra_parts.append(f"{label}: {int(round(rem_pct))}%")
    if not extra_parts:
        extra_parts.append(f"累计: {total_tokens:,} tok")

    total_limit = _resolve_total_limit(cfg)
    raw_summary = {
        "dataDir": str(data_dir),
        "filesScanned": len(files),
        "records": records,
        "totalTokens": total_tokens,
        "rateLimits": latest_rate_limits,
    }
    extracted: dict[str, Any] = {
        "isValid": True,
        "planName": "Codex Local",
        "used": float(total_tokens),
        "total": total_limit,
        "remaining": max(0.0, total_limit - total_tokens) if total_limit is not None else None,
        "unit": "tokens",
        "percent": percent,
        "extra": " · ".join(extra_parts),
    }
    return extracted, raw_summary


def _sum_gemini_tokens_from_obj(obj: Any) -> tuple[int, int]:
    """Return `(token_sum, record_count)` extracted recursively from a Gemini JSON object."""
    tokens = 0
    count = 0
    if isinstance(obj, dict):
        if "promptTokenCount" in obj or "candidatesTokenCount" in obj or "totalTokenCount" in obj:
            tot = _to_int(obj.get("totalTokenCount"))
            if tot <= 0:
                tot = _to_int(obj.get("promptTokenCount")) + _to_int(obj.get("candidatesTokenCount"))
            if tot > 0:
                tokens += tot
                count += 1
        elif "input_tokens" in obj or "output_tokens" in obj:
            tot = _to_int(obj.get("input_tokens")) + _to_int(obj.get("output_tokens"))
            if tot > 0:
                tokens += tot
                count += 1
        else:
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    t, c = _sum_gemini_tokens_from_obj(v)
                    tokens += t
                    count += c
    elif isinstance(obj, list):
        for item in obj:
            t, c = _sum_gemini_tokens_from_obj(item)
            tokens += t
            count += c
    return tokens, count


def _parse_gemini_cli(cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    data_dir = Path(cfg.get("dataDir") or (Path.home() / ".gemini" / "tmp")).expanduser()
    files = _iter_files(data_dir, (".json", ".jsonl"))
    total_tokens = 0
    records = 0

    for fp in files:
        try:
            if fp.suffix.lower() == ".jsonl":
                with fp.open("r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        t, c = _sum_gemini_tokens_from_obj(obj)
                        total_tokens += t
                        records += c
            else:
                text = fp.read_text(encoding="utf-8", errors="replace")
                if not text.strip():
                    continue
                try:
                    obj = json.loads(text)
                except json.JSONDecodeError:
                    continue
                t, c = _sum_gemini_tokens_from_obj(obj)
                total_tokens += t
                records += c
        except OSError:
            continue

    total_limit = _resolve_total_limit(cfg)
    raw_summary = {
        "dataDir": str(data_dir),
        "filesScanned": len(files),
        "records": records,
        "totalTokens": total_tokens,
    }
    extracted: dict[str, Any] = {
        "isValid": True,
        "planName": "Gemini CLI Local",
        "used": float(total_tokens),
        "total": total_limit,
        "remaining": max(0.0, total_limit - total_tokens) if total_limit is not None else None,
        "unit": "tokens",
        "extra": f"累计: {total_tokens:,} tok ({records} 条记录)",
    }
    return extracted, raw_summary


BUILTIN_LOCAL_PARSERS: dict[str, dict[str, Any]] = {
    "claude_code": {
        "id": "claude_code",
        "name": "Claude Code",
        "defaultDataDir": str(Path.home() / ".claude" / "projects"),
        "parser": _parse_claude_code,
    },
    "codex": {
        "id": "codex",
        "name": "Codex",
        "defaultDataDir": str(Path.home() / ".codex" / "sessions"),
        "parser": _parse_codex,
    },
    "gemini_cli": {
        "id": "gemini_cli",
        "name": "Gemini CLI",
        "defaultDataDir": str(Path.home() / ".gemini" / "tmp"),
        "parser": _parse_gemini_cli,
    },
}


def list_local_parsers() -> list[dict[str, Any]]:
    """Return UI-safe metadata for built-in local Agent log parsers."""
    return [
        {
            "id": p["id"],
            "name": p["name"],
            "defaultDataDir": p["defaultDataDir"],
        }
        for p in BUILTIN_LOCAL_PARSERS.values()
    ]


# ---------------------------------------------------------------------------
# Custom local Python script & CLI runners
# ---------------------------------------------------------------------------

def _run_local_python_script(
    cfg: dict[str, Any],
    timeout: float = 10.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    script_path = str(cfg.get("scriptPath") or "").strip()
    inline_script = str(cfg.get("script") or "").strip()
    if script_path:
        path = Path(script_path).expanduser()
        if not path.is_file():
            raise QuotaConfigError(f"Local Python script not found: {script_path}")
        cmd = [sys.executable, str(path)]
    elif inline_script:
        cmd = [sys.executable, "-c", inline_script]
    else:
        raise QuotaConfigError("local_script requires scriptPath or inline script.")

    try:
        proc = subprocess.run(
            cmd,
            input=json.dumps(cfg, ensure_ascii=False),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=max(1.0, float(timeout)),
            creationflags=_CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise QuotaScriptError(f"Local Python script timed out after {timeout:.1f}s") from exc
    except OSError as exc:
        raise QuotaScriptError(f"Failed to run local Python script: {exc}") from exc

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    raw = {"exitCode": proc.returncode, "stdout": stdout, "stderr": stderr}
    if proc.returncode != 0:
        raise QuotaScriptError(f"Local Python script failed (exit {proc.returncode}): {stderr or stdout}")
    if not stdout:
        raise QuotaScriptError("Local Python script returned empty output.")

    try:
        parsed = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise QuotaScriptError(f"Local Python script stdout is not valid JSON: {stdout[:200]}") from exc
    if not isinstance(parsed, dict):
        raise QuotaScriptError("Local Python script must output a JSON object.")
    return parsed, raw


def _run_local_cli(
    cfg: dict[str, Any],
    js_runner: QuotaJSRunner | None = None,
    timeout: float = 10.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    raw_cmd = cfg.get("command")
    if isinstance(raw_cmd, list):
        cmd = [str(part) for part in raw_cmd if str(part)]
    elif isinstance(raw_cmd, str) and raw_cmd.strip():
        cmd = shlex.split(raw_cmd, posix=(os.name != "nt"))
    else:
        raise QuotaConfigError("local_cli requires a non-empty command.")
    if not cmd:
        raise QuotaConfigError("local_cli command list is empty.")

    try:
        proc = subprocess.run(
            cmd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=max(1.0, float(timeout)),
            creationflags=_CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise QuotaScriptError(f"Local CLI command timed out after {timeout:.1f}s") from exc
    except OSError as exc:
        raise QuotaScriptError(f"Failed to run local CLI command: {exc}") from exc

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    raw = {"exitCode": proc.returncode, "stdout": stdout, "stderr": stderr}
    if proc.returncode != 0:
        raise QuotaScriptError(f"Local CLI command failed (exit {proc.returncode}): {stderr or stdout}")

    parsed_json: Any = None
    if stdout:
        try:
            parsed_json = json.loads(stdout)
        except json.JSONDecodeError:
            parsed_json = None

    extractor_script = str(cfg.get("script") or "").strip()
    if extractor_script:
        runner = js_runner or QuotaJSRunner()
        resp_input = parsed_json if parsed_json is not None else stdout
        extracted = runner.run_extractor(extractor_script, resp_input, context={"source": "local_cli"})
        return extracted, raw

    if not isinstance(parsed_json, dict):
        raise QuotaScriptError("Local CLI command must output a JSON object (or provide a JS extractor).")
    return parsed_json, raw


def query_local_provider(
    provider_cfg: dict[str, Any],
    js_runner: QuotaJSRunner | None = None,
    timeout: float = 10.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Dispatch a local quota provider query and return `(normalized_result, raw_response)`."""
    source_type = str(provider_cfg.get("sourceType") or "").strip().lower()
    provider_id = str(provider_cfg.get("id") or "local_provider")
    name = str(provider_cfg.get("name") or provider_id)

    if source_type == "local_parser":
        parser_id = str(provider_cfg.get("localParser") or "").strip().lower()
        parser_entry = BUILTIN_LOCAL_PARSERS.get(parser_id)
        if parser_entry is None:
            raise QuotaConfigError(f"Unknown built-in local parser: {parser_id!r}")
        extracted, raw = parser_entry["parser"](provider_cfg)
        normalized = normalize_quota_result(
            extracted,
            provider_id=provider_id,
            name=name or parser_entry["name"],
            source_type=source_type,
        )
        return normalized, raw

    if source_type == "local_script":
        extracted, raw = _run_local_python_script(provider_cfg, timeout=timeout)
        normalized = normalize_quota_result(
            extracted,
            provider_id=provider_id,
            name=name,
            source_type=source_type,
        )
        return normalized, raw

    if source_type == "local_cli":
        extracted, raw = _run_local_cli(provider_cfg, js_runner=js_runner, timeout=timeout)
        normalized = normalize_quota_result(
            extracted,
            provider_id=provider_id,
            name=name,
            source_type=source_type,
        )
        return normalized, raw

    raise QuotaError(f"Unsupported local quota sourceType: {source_type!r}")
