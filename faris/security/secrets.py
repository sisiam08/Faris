"""Secret protection at rest.

Windows: DPAPI (CryptProtectData) in the current-user scope, with the setting
name + app id bound in as extra entropy so a blob copied between settings
does not open. Other platforms: AES-256-GCM with a random key kept in a
0600 file under the data dir (or the OS keyring when one is added later).

    protect("sk-...", "provider:openai") -> "dpapi1:<base64>" | "aead1:<base64>" | ""
    reveal(stored, name)                -> plaintext, or "" if it cannot open here

An empty input stays empty. If protection is unavailable the value is
returned unchanged by protect() so a key is never lost — callers that care
should check available() and warn the user.
"""
from __future__ import annotations

import base64
import os
import sys

from faris import paths

_DPAPI = "dpapi1:"
_AEAD = "aead1:"
_PREFIX = _DPAPI if sys.platform == "win32" else _AEAD
_NONCE = 12


def _entropy(name: str) -> bytes:
    return f"{paths.APP_ID}|{name}".encode("utf-8")


def available() -> bool:
    if sys.platform == "win32":
        return True
    try:
        return _vault_key() is not None
    except Exception:
        return False


def is_protected(stored: str) -> bool:
    return isinstance(stored, str) and stored.startswith((_DPAPI, _AEAD))


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p
    _UI_FORBIDDEN = 0x1

    def _blob(data: bytes) -> tuple[_Blob, ctypes.Array]:
        buf = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _call(fn, data: bytes, name: str) -> bytes:
        inp, _k1 = _blob(data)
        ent, _k2 = _blob(_entropy(name))
        out = _Blob()
        if not fn(ctypes.byref(inp), None, ctypes.byref(ent), None, None,
                  _UI_FORBIDDEN, ctypes.byref(out)):
            raise OSError(ctypes.get_last_error(), "DPAPI refused")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

    def _protect(data: bytes, name: str) -> bytes:
        return _call(_crypt32.CryptProtectData, data, name)

    def _unprotect(data: bytes, name: str) -> bytes:
        return _call(_crypt32.CryptUnprotectData, data, name)

else:
    def _vault_key() -> bytes | None:
        path = paths.key_file()
        if path.exists():
            raw = path.read_bytes()
            return raw if len(raw) == 32 else None
        try:
            key = os.urandom(32)
            path.write_bytes(key)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            return key
        except OSError:
            return None

    def _aead():
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        key = _vault_key()
        if key is None:
            raise OSError("no vault key")
        return AESGCM(key)

    def _protect(data: bytes, name: str) -> bytes:
        nonce = os.urandom(_NONCE)
        return nonce + _aead().encrypt(nonce, data, _entropy(name))

    def _unprotect(data: bytes, name: str) -> bytes:
        from cryptography.exceptions import InvalidTag
        if len(data) <= _NONCE:
            raise OSError("too short")
        try:
            return _aead().decrypt(data[:_NONCE], data[_NONCE:], _entropy(name))
        except InvalidTag:
            raise OSError("does not open with this key/setting") from None


def protect(value: str, name: str) -> str:
    """The storable form of `value` under setting `name`. "" stays ""."""
    if not value or not available():
        return value
    try:
        return _PREFIX + base64.b64encode(
            _protect(value.encode("utf-8"), name)).decode("ascii")
    except Exception:
        return value


def reveal(stored: str, name: str) -> str:
    """The plaintext behind `stored`, or "" when it cannot be opened here."""
    if not isinstance(stored, str) or not stored:
        return ""
    if not is_protected(stored):
        return stored
    if not stored.startswith(_PREFIX) or not available():
        return ""
    try:
        raw = base64.b64decode(stored[len(_PREFIX):], validate=True)
        return _unprotect(raw, name).decode("utf-8")
    except Exception:
        return ""


def is_plain(value: str) -> bool:
    """True when a non-empty value is stored unprotected (needs migration)."""
    return bool(value) and not is_protected(value)
