"""Structured logging with rotating file output, in-memory ring buffer, and listeners."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Lock
from typing import Callable

from app.core.paths import get_logs_dir


@dataclass(frozen=True)
class LogEntry:
    """Structured event entry suitable for GUI logs panel and recent dashboard events."""

    timestamp: datetime
    level: str
    logger_name: str
    message: str

    def format_line(self) -> str:
        ts = self.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        return f"[{ts}] [{self.level:<7}] {self.logger_name}: {self.message}"


class _RingBufferHandler(logging.Handler):
    def __init__(self, maxlen: int = 500) -> None:
        super().__init__()
        self._buffer: deque[LogEntry] = deque(maxlen=maxlen)
        self._listeners: list[Callable[[LogEntry], None]] = []
        self._lock = Lock()

    def emit(self, record: logging.LogRecord) -> None:
        entry = LogEntry(
            timestamp=datetime.fromtimestamp(record.created, tz=timezone.utc),
            level=record.levelname,
            logger_name=record.name,
            message=record.getMessage(),
        )
        with self._lock:
            self._buffer.append(entry)
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(entry)
            except Exception:
                # Never allow a UI listener error to break logging.
                pass

    def recent(self, limit: int | None = None, level: str | None = None) -> list[LogEntry]:
        with self._lock:
            items = list(self._buffer)
        if level and level.upper() != "ALL":
            lvl = level.upper()
            items = [item for item in items if item.level == lvl]
        if limit is not None and limit >= 0:
            return items[-limit:]
        return items

    def clear(self) -> None:
        with self._lock:
            self._buffer.clear()

    def add_listener(self, callback: Callable[[LogEntry], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[LogEntry], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)


_ROOT_LOGGER_NAME = "asfe"
_ring_handler: _RingBufferHandler | None = None
_log_file_path: Path | None = None
_init_lock = Lock()


def setup_logging(log_dir: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    """Configure the ASFE root logger idempotently."""
    global _ring_handler, _log_file_path

    with _init_lock:
        logger = logging.getLogger(_ROOT_LOGGER_NAME)
        logger.setLevel(level)
        logger.propagate = False

        if _ring_handler is None:
            _ring_handler = _RingBufferHandler(maxlen=1000)
            logger.addHandler(_ring_handler)

        target_dir = log_dir or get_logs_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        target_file = target_dir / "asfe.log"

        if _log_file_path != target_file:
            for handler in list(logger.handlers):
                if isinstance(handler, RotatingFileHandler):
                    logger.removeHandler(handler)
                    handler.close()
            file_handler = RotatingFileHandler(
                target_file,
                maxBytes=2 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
            )
            logger.addHandler(file_handler)
            _log_file_path = target_file

        return logger


def get_logger(name: str = "") -> logging.Logger:
    """Return a namespaced ASFE logger."""
    setup_logging()
    if not name or name == _ROOT_LOGGER_NAME:
        return logging.getLogger(_ROOT_LOGGER_NAME)
    if name.startswith(f"{_ROOT_LOGGER_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{name}")


def get_recent_logs(limit: int = 100, level: str | None = None) -> list[LogEntry]:
    setup_logging()
    assert _ring_handler is not None
    return _ring_handler.recent(limit=limit, level=level)


def add_log_listener(callback: Callable[[LogEntry], None]) -> None:
    setup_logging()
    assert _ring_handler is not None
    _ring_handler.add_listener(callback)


def remove_log_listener(callback: Callable[[LogEntry], None]) -> None:
    setup_logging()
    assert _ring_handler is not None
    _ring_handler.remove_listener(callback)


def get_log_file_path() -> Path:
    setup_logging()
    assert _log_file_path is not None
    return _log_file_path


def clear_memory_logs() -> None:
    setup_logging()
    assert _ring_handler is not None
    _ring_handler.clear()
