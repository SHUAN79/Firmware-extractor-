"""Unit tests for protocol adapters, unsupported handling, and safe acquisition lifecycle."""

from __future__ import annotations

from pathlib import Path
from threading import Event

import pytest

from app import UNSUPPORTED_EXTRACTION_MESSAGE
from app.core.backup_manager import BackupManager
from app.core.device_identifier import DeviceIdentifier
from app.core.protocol_manager import ProtocolManager
from app.core.usb_manager import parse_usb_device
from app.protocols.base import (
    AcquisitionCancelledError,
    AcquisitionIntegrityError,
    AcquisitionProgress,
    BaseProtocolAdapter,
    ProgressCallback,
    ProtocolCapability,
    RawAcquisitionOutput,
    UnsupportedProtocolError,
)


class _SimulatedReadOnlyAdapter(BaseProtocolAdapter):
    """Test-only simulated adapter used exclusively to verify acquisition orchestration."""

    adapter_name = "sim_test"
    display_name = "Simulated Test Adapter"
    protocol_name = "simulated_ro_v1"
    is_verified_read_only = True

    def __init__(self, payload: bytes, expected_bytes: int | None = None) -> None:
        self._payload = payload
        self._expected_bytes = expected_bytes

    def supports_device(self, device, identification) -> bool:
        return device.is_simulated

    def probe_capabilities(self, device, identification) -> ProtocolCapability:
        return ProtocolCapability(
            adapter_name=self.adapter_name,
            protocol_name=self.protocol_name,
            read_only=True,
            is_verified=True,
            can_extract=True,
            detected_interfaces=["IF#0: 0xFF (Vendor Specific)"],
            message="Simulated read-only protocol ready (test fixture).",
        )

    def extract_firmware(
        self,
        device,
        identification,
        progress_callback: ProgressCallback | None = None,
        cancel_event: Event | None = None,
    ) -> RawAcquisitionOutput:
        chunk = 128
        buf = bytearray()
        for off in range(0, len(self._payload), chunk):
            if cancel_event and cancel_event.is_set():
                raise AcquisitionCancelledError("Cancelled in test adapter.")
            buf.extend(self._payload[off : off + chunk])
            if progress_callback:
                progress_callback(
                    AcquisitionProgress(
                        bytes_read=len(buf),
                        total_bytes=len(self._payload),
                        stage="reading",
                        message="Simulated read",
                    )
                )
        return RawAcquisitionOutput(
            data=bytes(buf),
            expected_bytes=self._expected_bytes,
            protocol_name=self.protocol_name,
            is_simulated=True,
            notes="Synthetic payload for unit test.",
        )


def test_real_actions_adapter_reports_unsupported(tmp_path: Path, actions_msc_device):
    pm = ProtocolManager()
    identifier = DeviceIdentifier()
    backups = BackupManager(backup_root=tmp_path / "backups")

    dev = parse_usb_device(actions_msc_device, is_simulated=True)
    ident = pm.enrich_identification(dev, identifier.identify(dev))
    cap = pm.probe_device(dev, ident)

    assert cap.adapter_name == "actions"
    assert cap.is_verified is False
    assert cap.can_extract is False
    assert UNSUPPORTED_EXTRACTION_MESSAGE in cap.message

    with pytest.raises(UnsupportedProtocolError) as exc_info:
        pm.acquire_and_backup(dev, ident, backups)
    assert UNSUPPORTED_EXTRACTION_MESSAGE in str(exc_info.value)


def test_real_smartlink_adapter_reports_unsupported(tmp_path: Path, smartlink_device):
    pm = ProtocolManager()
    identifier = DeviceIdentifier()
    backups = BackupManager(backup_root=tmp_path / "backups")

    dev = parse_usb_device(smartlink_device, is_simulated=True)
    ident = pm.enrich_identification(dev, identifier.identify(dev))
    cap = pm.probe_device(dev, ident)

    assert cap.adapter_name == "smartlink"
    assert cap.can_extract is False
    with pytest.raises(UnsupportedProtocolError):
        pm.acquire_and_backup(dev, ident, backups)


def test_acquisition_engine_progress_cancel_and_integrity(tmp_path: Path, actions_vendor_device):
    payload = bytes(range(256)) * 2  # 512 bytes
    sim_adapter = _SimulatedReadOnlyAdapter(payload=payload, expected_bytes=512)
    pm = ProtocolManager(adapters=[sim_adapter])
    identifier = DeviceIdentifier()
    backups = BackupManager(backup_root=tmp_path / "backups")

    dev = parse_usb_device(actions_vendor_device, is_simulated=True)
    ident = pm.enrich_identification(dev, identifier.identify(dev))

    seen_progress: list[AcquisitionProgress] = []
    rec, acq = pm.acquire_and_backup(
        dev,
        ident,
        backups,
        device_label="Sim2157",
        progress_callback=seen_progress.append,
    )
    assert len(seen_progress) == 4
    assert seen_progress[-1].percent == 100.0
    assert rec.verified is True
    assert rec.source_type == "simulated_acquisition"
    assert acq.bytes_acquired == 512
    assert backups.verify_backup(rec.backup_dir).ok is True

    # Cancellation
    cancel = Event()
    cancel.set()
    with pytest.raises(AcquisitionCancelledError):
        pm.acquire_and_backup(dev, ident, backups, cancel_event=cancel)

    # Incomplete acquisition detection
    short_adapter = _SimulatedReadOnlyAdapter(payload=b"short", expected_bytes=512)
    pm_short = ProtocolManager(adapters=[short_adapter])
    with pytest.raises(AcquisitionIntegrityError):
        pm_short.acquire_and_backup(dev, ident, backups)
