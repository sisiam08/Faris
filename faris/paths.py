"""Where FARIS keeps its files.

Local-first: user data lives in the OS application-data folder
(%LOCALAPPDATA%/FARIS on Windows, ~/Library/Application Support/FARIS on
macOS, $XDG_DATA_HOME/faris on Linux), overridable with FARIS_DATA_DIR for
tests and portable installs.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "FARIS"
APP_ID = "Faris"
LEGACY_APP_IDS: tuple[str, ...] = ("Jarvis",)


def source_root() -> Path:
    return Path(__file__).resolve().parent.parent


def is_compiled() -> bool:
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def app_dir() -> Path:
    return Path(sys.executable).resolve().parent if is_compiled() else source_root()


def data_dir() -> Path:
    env = os.environ.get("FARIS_DATA_DIR")
    if env:
        p = Path(env).expanduser()
    elif sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        p = Path(base) / APP_NAME
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        p = Path(base) / "faris"
    p.mkdir(parents=True, exist_ok=True)
    return p


def settings_file() -> Path:
    return data_dir() / "settings.json"


def db_path() -> Path:
    return data_dir() / "faris.db"


def logs_dir() -> Path:
    d = data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def key_file() -> Path:
    """AES key for non-Windows secret protection (0600 on POSIX)."""
    return data_dir() / "vault.key"
