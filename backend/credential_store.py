"""Secure credential storage for Agent quota API keys and tokens.

Uses Python `keyring` (Windows Credential Manager) when available, with a
zero-dependency native Win32 Credential Manager (`advapi32`) fallback on Windows.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
import ctypes
from ctypes import wintypes
import json
import logging
import sys
import threading
from typing import Any

logger = logging.getLogger(__name__)

SERVICE_NAME = "LuminaFlux"

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class CredentialStore(ABC):
    """Abstract base interface for storing sensitive provider secrets."""

    @abstractmethod
    def get_secret(self, key: str) -> str | None:
        """Retrieve a raw secret string by key, or None if absent."""

    @abstractmethod
    def set_secret(self, key: str, value: str) -> None:
        """Persist a raw secret string under key."""

    @abstractmethod
    def delete_secret(self, key: str) -> None:
        """Delete a secret by key if it exists."""

    def has_secret(self, key: str) -> bool:
        val = self.get_secret(key)
        return bool(val)

    def get_credentials(self, key: str) -> dict[str, str]:
        """Load structured credential fields ({apiKey, accessToken, userId, cookie, ...}).

        Plain non-JSON strings are tolerated and mapped to `{"apiKey": raw}`.
        """
        if not key:
            return {}
        raw = self.get_secret(key)
        if not raw:
            return {}
        stripped = raw.strip()
        if not stripped:
            return {}
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return {
                        str(k): str(v)
                        for k, v in parsed.items()
                        if v is not None and str(v) != ""
                    }
            except json.JSONDecodeError:
                pass
        return {"apiKey": stripped}

    def set_credentials(self, key: str, data: dict[str, Any]) -> None:
        """Store structured credential fields as JSON under a single key."""
        if not key:
            raise ValueError("credential key must not be empty")
        if not isinstance(data, dict):
            raise ValueError("credentials data must be a dict")
        cleaned = {
            str(k): str(v)
            for k, v in data.items()
            if v is not None and str(v) != ""
        }
        if not cleaned:
            self.delete_secret(key)
            return
        self.set_secret(key, json.dumps(cleaned, ensure_ascii=False))


class InMemoryCredentialStore(CredentialStore):
    """Thread-safe in-memory credential store for isolated unit tests."""

    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, str] = {}
        if initial:
            for key, value in initial.items():
                if isinstance(value, dict):
                    self.set_credentials(key, value)
                elif value is not None:
                    self.set_secret(key, str(value))

    def get_secret(self, key: str) -> str | None:
        with self._lock:
            return self._data.get(key)

    def set_secret(self, key: str, value: str) -> None:
        if not key:
            raise ValueError("credential key must not be empty")
        with self._lock:
            self._data[key] = str(value)

    def delete_secret(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", wintypes.DWORD),
        ("dwHighDateTime", wintypes.DWORD),
    ]


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", _FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


_PCREDENTIALW = ctypes.POINTER(_CREDENTIALW)


class _Win32CredentialBackend:
    """Zero-dependency Windows Credential Manager wrapper via advapi32."""

    def __init__(self, service_name: str = SERVICE_NAME) -> None:
        self._service_name = service_name
        self._advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

        self._advapi32.CredWriteW.argtypes = [_PCREDENTIALW, wintypes.DWORD]
        self._advapi32.CredWriteW.restype = wintypes.BOOL

        self._advapi32.CredReadW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(_PCREDENTIALW),
        ]
        self._advapi32.CredReadW.restype = wintypes.BOOL

        self._advapi32.CredDeleteW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        self._advapi32.CredDeleteW.restype = wintypes.BOOL

        self._advapi32.CredFree.argtypes = [ctypes.c_void_p]
        self._advapi32.CredFree.restype = None

    def _target(self, key: str) -> str:
        return f"{self._service_name}:{key}"

    def get_secret(self, key: str) -> str | None:
        target = self._target(key)
        cred_ptr = _PCREDENTIALW()
        ok = self._advapi32.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr))
        if not ok:
            err = ctypes.get_last_error()
            if err == ERROR_NOT_FOUND:
                return None
            raise OSError(err, f"CredReadW failed for target {target}")
        try:
            cred = cred_ptr.contents
            size = int(cred.CredentialBlobSize)
            if size <= 0 or not cred.CredentialBlob:
                return ""
            raw_bytes = ctypes.string_at(cred.CredentialBlob, size)
            return raw_bytes.decode("utf-16-le")
        finally:
            self._advapi32.CredFree(cred_ptr)

    def set_secret(self, key: str, value: str) -> None:
        target = self._target(key)
        blob = value.encode("utf-16-le")
        blob_size = len(blob)
        buf = (ctypes.c_ubyte * max(1, blob_size))()
        if blob_size > 0:
            ctypes.memmove(buf, blob, blob_size)

        cred = _CREDENTIALW()
        cred.Flags = 0
        cred.Type = CRED_TYPE_GENERIC
        cred.TargetName = target
        cred.Comment = f"{self._service_name} Agent quota credential"
        cred.CredentialBlobSize = blob_size
        cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE
        cred.AttributeCount = 0
        cred.Attributes = None
        cred.TargetAlias = None
        cred.UserName = key

        ok = self._advapi32.CredWriteW(ctypes.byref(cred), 0)
        if not ok:
            err = ctypes.get_last_error()
            raise OSError(err, f"CredWriteW failed for target {target}")

    def delete_secret(self, key: str) -> None:
        target = self._target(key)
        ok = self._advapi32.CredDeleteW(target, CRED_TYPE_GENERIC, 0)
        if not ok:
            err = ctypes.get_last_error()
            if err != ERROR_NOT_FOUND:
                raise OSError(err, f"CredDeleteW failed for target {target}")


class WindowsCredentialStore(CredentialStore):
    """Windows Credential Manager store backed by `keyring` or Win32 `advapi32`."""

    def __init__(self, service_name: str = SERVICE_NAME) -> None:
        self._service_name = service_name
        self._keyring = None
        self._win32: _Win32CredentialBackend | None = None

        try:
            import keyring  # type: ignore[import-not-found]
            import keyring.errors  # type: ignore[import-not-found]

            self._keyring = keyring
            self._keyring_errors = keyring.errors
        except Exception:
            self._keyring = None
            self._keyring_errors = None

        if sys.platform == "win32":
            try:
                self._win32 = _Win32CredentialBackend(service_name=service_name)
            except Exception as exc:
                logger.debug("Win32 credential backend unavailable: %s", exc)
                self._win32 = None

    @property
    def backend_name(self) -> str:
        if self._keyring is not None:
            return "keyring"
        if self._win32 is not None:
            return "win32_credman"
        return "unavailable"

    def get_secret(self, key: str) -> str | None:
        if not key:
            return None
        if self._keyring is not None:
            try:
                return self._keyring.get_password(self._service_name, key)
            except Exception as exc:
                if self._win32 is None:
                    raise
                logger.debug("keyring get_password failed for %s, falling back to win32: %s", key, exc)
        if self._win32 is not None:
            return self._win32.get_secret(key)
        return None

    def set_secret(self, key: str, value: str) -> None:
        if not key:
            raise ValueError("credential key must not be empty")
        if self._keyring is not None:
            try:
                self._keyring.set_password(self._service_name, key, str(value))
                return
            except Exception as exc:
                if self._win32 is None:
                    raise
                logger.debug("keyring set_password failed for %s, falling back to win32: %s", key, exc)
        if self._win32 is not None:
            self._win32.set_secret(key, str(value))
            return
        raise RuntimeError("No credential storage backend is available on this platform.")

    def delete_secret(self, key: str) -> None:
        if not key:
            return
        if self._keyring is not None:
            try:
                self._keyring.delete_password(self._service_name, key)
                return
            except Exception as exc:
                if self._keyring_errors is not None and isinstance(
                    exc, getattr(self._keyring_errors, "PasswordDeleteError", ())
                ):
                    return
                if self._win32 is None:
                    logger.debug("keyring delete_password failed for %s: %s", key, exc)
                    return
                logger.debug("keyring delete_password failed for %s, falling back to win32: %s", key, exc)
        if self._win32 is not None:
            self._win32.delete_secret(key)
