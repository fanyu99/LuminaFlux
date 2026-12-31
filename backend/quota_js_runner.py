"""Sandboxed CC Switch compatible JavaScript quota script runner.

Executes user-provided `{ request, extractor }` scripts inside Node.js `vm.runInNewContext`
with no access to `require`, `process`, `fs`, `child_process`, `fetch`, `Buffer`, or host globals.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

from backend.quota_models import QuotaScriptError

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_NODE_SANDBOX_DRIVER = r"""
const fs = require('fs');
const vm = require('vm');

function fail(msg) {
  process.stdout.write(JSON.stringify({ ok: false, error: String(msg || 'Script execution failed') }));
  process.exit(0);
}

let input;
try {
  const raw = fs.readFileSync(0, 'utf8');
  input = JSON.parse(raw);
} catch (err) {
  fail('Invalid runner input JSON: ' + (err && err.message ? err.message : String(err)));
}

const mode = input.mode;
const script = String(input.script || '');
const timeoutMs = Math.max(100, Math.min(30000, Number(input.timeoutMs) || 5000));

if (!script.trim()) {
  fail('Script is empty');
}

const sandbox = Object.create(null);
sandbox.Object = Object;
sandbox.Array = Array;
sandbox.String = String;
sandbox.Number = Number;
sandbox.Boolean = Boolean;
sandbox.Math = Math;
sandbox.Date = Date;
sandbox.RegExp = RegExp;
sandbox.JSON = JSON;
sandbox.parseInt = parseInt;
sandbox.parseFloat = parseFloat;
sandbox.isNaN = isNaN;
sandbox.isFinite = isFinite;
sandbox.encodeURIComponent = encodeURIComponent;
sandbox.decodeURIComponent = decodeURIComponent;
sandbox.encodeURI = encodeURI;
sandbox.decodeURI = decodeURI;

// Explicitly block host capabilities even on prototype lookups.
sandbox.require = undefined;
sandbox.process = undefined;
sandbox.Buffer = undefined;
sandbox.global = undefined;
sandbox.globalThis = undefined;
sandbox.fetch = undefined;
sandbox.setTimeout = undefined;
sandbox.setInterval = undefined;
sandbox.setImmediate = undefined;

sandbox.__inputData = mode === 'build_request'
  ? (input.variables || {})
  : { response: input.response, context: input.context || {} };

const context = vm.createContext(sandbox, {
  codeGeneration: { strings: false, wasm: false },
});

try {
  let code;
  if (mode === 'build_request') {
    code = `
      (function () {
        var __def = (${script});
        if (!__def || (typeof __def !== 'object')) {
          throw new Error('Script must evaluate to an object with { request, extractor }');
        }
        var __req = __def.request;
        if (typeof __req === 'function') {
          __req = __req(__inputData);
        }
        if (!__req || typeof __req !== 'object') {
          throw new Error('Script request must be an object or function returning an object');
        }
        return JSON.stringify(__req);
      })()
    `;
  } else if (mode === 'extract') {
    code = `
      (function () {
        var __def = (${script});
        if (!__def || typeof __def !== 'object' || typeof __def.extractor !== 'function') {
          throw new Error('Script must evaluate to an object with an extractor(response) function');
        }
        var __res = __def.extractor(__inputData.response, __inputData.context);
        if (!__res || typeof __res !== 'object' || Array.isArray(__res)) {
          throw new Error('extractor(response) must return a plain object');
        }
        return JSON.stringify(__res);
      })()
    `;
  } else {
    fail('Unsupported runner mode: ' + mode);
  }

  const serialized = vm.runInContext(code, context, {
    timeout: timeoutMs,
    displayErrors: true,
    filename: 'quota_script.js',
  });

  if (typeof serialized !== 'string') {
    fail('Script did not produce a JSON-serializable object');
  }
  const parsed = JSON.parse(serialized);
  process.stdout.write(JSON.stringify({ ok: true, data: parsed }));
} catch (err) {
  const name = err && err.name ? err.name + ': ' : '';
  const msg = err && err.message ? err.message : String(err);
  fail(name + msg);
}
"""


def substitute_variables(value: Any, variables: dict[str, Any] | None) -> Any:
    """Recursively substitute `{{var}}` placeholders in strings, lists, and dicts.

    Normalizes `{{baseUrl}}/` so a trailing slash in `baseUrl` never creates `//`.
    """
    vars_map: dict[str, str] = {}
    if isinstance(variables, dict):
        for k, v in variables.items():
            vars_map[str(k)] = "" if v is None else str(v)

    def _replace_str(text: str) -> str:
        # Handle `{{baseUrl}}/` cleanly when baseUrl already ends with `/`.
        base_url = vars_map.get("baseUrl", "")
        if base_url.endswith("/"):
            text = re.sub(
                r"\{\{\s*baseUrl\s*\}\}/+",
                base_url.rstrip("/") + "/",
                text,
            )

        def _repl(match: re.Match[str]) -> str:
            key = match.group(1)
            return vars_map.get(key, "")

        return _VAR_PATTERN.sub(_repl, text)

    if isinstance(value, str):
        return _replace_str(value)
    if isinstance(value, list):
        return [substitute_variables(item, vars_map) for item in value]
    if isinstance(value, dict):
        return {
            _replace_str(str(k)) if isinstance(k, str) else k: substitute_variables(v, vars_map)
            for k, v in value.items()
        }
    return value


class QuotaJSRunner:
    """Executes CC Switch compatible JS quota scripts in an isolated Node.js VM."""

    def __init__(self, node_path: str | None = None) -> None:
        self._node_path = node_path

    def _resolve_node(self) -> str:
        if self._node_path:
            return self._node_path
        found = shutil.which("node")
        if not found:
            raise QuotaScriptError("Node.js runtime ('node') not found in PATH.")
        return found

    def _invoke(self, payload: dict[str, Any], timeout: float) -> Any:
        node_bin = self._resolve_node()
        timeout_sec = max(0.5, min(35.0, float(timeout)))
        payload_with_timeout = dict(payload)
        payload_with_timeout["timeoutMs"] = int(round(timeout_sec * 1000))

        try:
            proc = subprocess.run(
                [node_bin, "-e", _NODE_SANDBOX_DRIVER],
                input=json.dumps(payload_with_timeout, ensure_ascii=False),
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=timeout_sec + 2.0,
                creationflags=_CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired as exc:
            raise QuotaScriptError(f"JS script execution timed out after {timeout_sec:.1f}s") from exc
        except OSError as exc:
            raise QuotaScriptError(f"Failed to start Node.js runtime: {exc}") from exc

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        if not stdout:
            detail = stderr or f"exit code {proc.returncode}"
            raise QuotaScriptError(f"JS sandbox produced no output ({detail})")

        try:
            result = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise QuotaScriptError(f"JS sandbox returned invalid JSON: {stdout[:200]}") from exc

        if not isinstance(result, dict) or not result.get("ok"):
            err_msg = result.get("error") if isinstance(result, dict) else "Unknown JS error"
            raise QuotaScriptError(str(err_msg or "JS script execution failed"))

        return result.get("data")

    def build_request(
        self,
        script: str,
        variables: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        """Evaluate `script` and return the validated, placeholder-substituted HTTP request spec."""
        raw_req = self._invoke(
            {
                "mode": "build_request",
                "script": script,
                "variables": variables or {},
            },
            timeout=timeout,
        )
        if not isinstance(raw_req, dict):
            raise QuotaScriptError("Script request must be an object.")

        resolved = substitute_variables(raw_req, variables or {})
        url = str(resolved.get("url") or "").strip()
        if not url:
            raise QuotaScriptError("Script request.url is required.")
        if not (url.startswith("http://") or url.startswith("https://")):
            raise QuotaScriptError(f"Script request.url must use http:// or https:// (got: {url!r})")

        method = str(resolved.get("method") or "GET").strip().upper()
        headers_raw = resolved.get("headers")
        headers: dict[str, str] = {}
        if isinstance(headers_raw, dict):
            for k, v in headers_raw.items():
                if v is not None:
                    headers[str(k)] = str(v)

        body = resolved.get("body")
        return {
            "url": url,
            "method": method,
            "headers": headers,
            "body": body,
        }

    def run_extractor(
        self,
        script: str,
        response_data: Any,
        context: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        """Execute `extractor(response, context)` from `script` inside the VM sandbox."""
        extracted = self._invoke(
            {
                "mode": "extract",
                "script": script,
                "response": response_data,
                "context": context or {},
            },
            timeout=timeout,
        )
        if not isinstance(extracted, dict):
            raise QuotaScriptError("extractor(response) must return a plain object.")
        return extracted
