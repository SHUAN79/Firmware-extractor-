"""Base interface and data contracts for read-only chipset protocol adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from threading import Event
from typing import Callable

from app import UNSUPPORTED_EXTRACTION_MESSAGE
from app.models.device import IdentificationResult, USBDeviceInfo


class ProtocolError(RuntimeError):
    """Base exception for protocol adapter operations."""


class UnsupportedProtocolError(ProtocolError):
    """Raised when no verified read-only firmware extraction protocol exists."""

    def __init__(self, message: str = UNSUPPORTED_EXTRACTION_MESSAGE) -> None:
        super().__init__(message)


class AcquisitionCancelledError(ProtocolError):
    """Raised when a read-only firmware acquisition is cancelled by the user."""


class AcquisitionIntegrityError(ProtocolError):
    """Raised when acquired data is empty, truncated, or fails integrity checks."""


@dataclass(frozen=True)
class AcquisitionProgress:
    """Progress snapshot reported during read-only acquisition."""

    bytes_read: int
    total_bytes: int | None
    stage: str
    message: str = ""

    @property
    def percent(self) -> float | None:
        if self.total_bytes and self.total_bytes > 0:
            return min(100.0, round((self.bytes_read / self.total_bytes) * 100.0, 2))
        return None


@dataclass(frozen=True)
class ProtocolCapability:
    """Explicit capability report for a device/adapter pair."""

    adapter_name: str
    protocol_name: str
    read_only: bool
    is_verified: bool
    can_extract: bool
    detected_interfaces: list[str]
    message: str


@dataclass(frozen=True)
class RawAcquisitionOutput:
    """Raw unmodified binary returned by a verified read-only protocol adapter."""

    data: bytes
    expected_bytes: int | None = None
    protocol_name: str = "unspecified"
    is_simulated: bool = False
    notes: str = ""


ProgressCallback = Callable[[AcquisitionProgress], None]


class BaseProtocolAdapter(ABC):
    """Abstract base class for read-only chipset-specific firmware adapters.

    Safety contract:
    - Adapters MUST be strictly read-only (no write, erase, unlock, or flash modification).
    - Adapters MUST NOT send undocumented commands to physical USB hardware.
    - If a verified read-only protocol is not implemented, ``is_verified_read_only``
      must be ``False`` and ``extract_firmware`` must raise ``UnsupportedProtocolError``.
    """

    adapter_name: str = "base"
    display_name: str = "Base Protocol Adapter"
    protocol_name: str = "none"
    is_verified_read_only: bool = False

    @abstractmethod
    def supports_device(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> bool:
        """Return True if this adapter is responsible for inspecting this device."""

    @abstractmethod
    def probe_capabilities(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> ProtocolCapability:
        """Passively inspect descriptor metadata and report extraction capability."""

    def can_extract(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> bool:
        """Return True only when a verified read-only acquisition path is available."""
        cap = self.probe_capabilities(device, identification)
        return bool(cap.read_only and cap.is_verified and cap.can_extract)

    @abstractmethod
    def extract_firmware(
        self,
        device: USBDeviceInfo,
        identification: IdentificationResult,
        progress_callback: ProgressCallback | None = None,
        cancel_event: Event | None = None,
    ) -> RawAcquisitionOutput:
        """Acquire raw firmware bytes in read-only mode, or raise UnsupportedProtocolError."""
