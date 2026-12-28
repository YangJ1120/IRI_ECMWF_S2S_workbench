"""Windows DPAPI-protected IRI credential storage (never stored in the app folder)."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
from typing import Optional
from ctypes import wintypes

from .paths import CREDENTIALS_PATH

_ENTROPY = b"IRI_S2S_Workbench/v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _crypt32():
    if os.name != "nt":
        raise RuntimeError("DPAPI 仅适用于 Windows")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    blob_p = ctypes.POINTER(_DataBlob)
    crypt32.CryptProtectData.argtypes = [
        blob_p, wintypes.LPCWSTR, blob_p, ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, blob_p,
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        blob_p, ctypes.POINTER(wintypes.LPWSTR), blob_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, blob_p,
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32


def _protect(plain: bytes) -> bytes:
    crypt32, kernel32 = _crypt32()
    in_blob, in_buf = _blob(plain)
    ent_blob, ent_buf = _blob(_ENTROPY)
    out = _DataBlob()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob), None, ctypes.byref(ent_blob), None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
    )
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptProtectData failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
        # Keep buffers alive until the call has returned.
        del in_buf, ent_buf


def _unprotect(cipher: bytes) -> bytes:
    crypt32, kernel32 = _crypt32()
    in_blob, in_buf = _blob(cipher)
    ent_blob, ent_buf = _blob(_ENTROPY)
    out = _DataBlob()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, ctypes.byref(ent_blob), None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
    )
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
        del in_buf, ent_buf


def save_credentials(email: str, password: str, path: Optional[Path] = None) -> None:
    """Encrypt for the current Windows user and write atomically."""
    target = Path(path) if path is not None else CREDENTIALS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"email": email.strip(), "password": password}, ensure_ascii=False
    ).encode("utf-8")
    cipher = _protect(payload)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(cipher)
    os.replace(tmp, target)


def load_credentials(path: Optional[Path] = None) -> Optional[dict[str, str]]:
    """Return {'email', 'password'} or None if absent / unreadable for this user."""
    target = Path(path) if path is not None else CREDENTIALS_PATH
    if not target.exists():
        return None
    try:
        obj = json.loads(_unprotect(target.read_bytes()).decode("utf-8"))
        if isinstance(obj, dict) and obj.get("email") and isinstance(obj.get("password"), str):
            return {"email": str(obj["email"]), "password": obj["password"]}
    except Exception:
        return None
    return None


def clear_credentials(path: Optional[Path] = None) -> None:
    target = Path(path) if path is not None else CREDENTIALS_PATH
    try:
        target.unlink()
    except FileNotFoundError:
        pass
