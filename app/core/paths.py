"""Dynamic runtime path resolution (supports source checkouts and PyInstaller bundles)."""

from __future__ import annotations

import sys
from pathlib import Path


def get_bundle_root() -> Path:
    """Return read-only resource root (PyInstaller _MEIPASS when frozen, else repo root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[2]


def get_runtime_root() -> Path:
    """Return writable root directory for backups and logs."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def get_database_dir() -> Path:
    return get_bundle_root() / "database"


def get_backups_dir() -> Path:
    return get_runtime_root() / "backups"


def get_logs_dir() -> Path:
    return get_runtime_root() / "logs"
