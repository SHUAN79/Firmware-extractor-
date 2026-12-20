"""Protocol adapter registry and safe read-only firmware acquisition orchestrator."""

from __future__ import annotations

from datetime import datetime, timezone
from threading import Event

from app import UNSUPPORTED_EXTRACTION_MESSAGE
from app.core.backup_manager import BackupManager
from app.core.firmware_analyzer import compute_bytes_hashes
from app.core.logger import get_logger
from app.models.device import (
    ExtractionSupportStatus,
    IdentificationResult,
    USBDeviceInfo,
)
from app.models.firmware import AcquisitionMetadata, BackupRecord
from app.protocols.actions.adapter import ActionsProtocolAdapter
from app.protocols.base import (
    AcquisitionCancelledError,
    AcquisitionIntegrityError,
    BaseProtocolAdapter,
    ProgressCallback,
    ProtocolCapability,
    UnsupportedProtocolError,
)
from app.protocols.smartlink.adapter import SmartlinkProtocolAdapter


class ProtocolManager:
    """Selects chipset protocol adapters and runs verified read-only acquisitions."""

    def __init__(self, adapters: list[BaseProtocolAdapter] | None = None) -> None:
        self._logger = get_logger("protocol_manager")
        self._adapters: list[BaseProtocolAdapter] = (
            list(adapters)
            if adapters is not None
            else [ActionsProtocolAdapter(), SmartlinkProtocolAdapter()]
        )

    @property
    def adapters(self) -> list[BaseProtocolAdapter]:
        return list(self._adapters)

    def register_adapter(self, adapter: BaseProtocolAdapter) -> None:
        self._adapters.insert(0, adapter)
        self._logger.info(
            "Registered protocol adapter '%s' (verified_read_only=%s)",
            adapter.adapter_name,
            adapter.is_verified_read_only,
        )

    def select_adapter(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> BaseProtocolAdapter | None:
        for adapter in self._adapters:
            if adapter.supports_device(device, identification):
                return adapter
        return None

    def probe_device(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> ProtocolCapability:
        adapter = self.select_adapter(device, identification)
        if adapter is None:
            return ProtocolCapability(
                adapter_name="none",
                protocol_name="none",
                read_only=True,
                is_verified=False,
                can_extract=False,
                detected_interfaces=[
                    f"IF#{i.interface_number}: {i.interface_class_hex} ({i.interface_class_name})"
                    for i in device.interfaces
                ],
                message=UNSUPPORTED_EXTRACTION_MESSAGE,
            )
        return adapter.probe_capabilities(device, identification)

    def enrich_identification(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> IdentificationResult:
        """Align IdentificationResult extraction fields with live registered adapter capability."""
        cap = self.probe_device(device, identification)
        if cap.read_only and cap.is_verified and cap.can_extract:
            identification.protocol_adapter = cap.adapter_name
            identification.extraction_support = ExtractionSupportStatus.SUPPORTED
            identification.extraction_message = cap.message
        else:
            if cap.adapter_name != "none":
                identification.protocol_adapter = cap.adapter_name
            identification.extraction_support = ExtractionSupportStatus.UNSUPPORTED
            identification.extraction_message = cap.message
        return identification

    def acquire_and_backup(
        self,
        device: USBDeviceInfo,
        identification: IdentificationResult,
        backup_manager: BackupManager,
        *,
        device_label: str | None = None,
        progress_callback: ProgressCallback | None = None,
        cancel_event: Event | None = None,
        notes: str = "",
    ) -> tuple[BackupRecord, AcquisitionMetadata]:
        """Execute a strictly read-only verified acquisition and persist an immutable backup."""
        adapter = self.select_adapter(device, identification)
        if adapter is None:
            self._logger.warning(
                "Extraction requested for unsupported device %s (%s:%s)",
                device.display_name,
                device.vendor_id_hex,
                device.product_id_hex,
            )
            raise UnsupportedProtocolError(UNSUPPORTED_EXTRACTION_MESSAGE)

        capability = adapter.probe_capabilities(device, identification)
        if not (capability.read_only and capability.is_verified and capability.can_extract):
            self._logger.warning(
                "Adapter '%s' cannot perform verified read-only extraction on %s:%s",
                adapter.adapter_name,
                device.vendor_id_hex,
                device.product_id_hex,
            )
            raise UnsupportedProtocolError(capability.message or UNSUPPORTED_EXTRACTION_MESSAGE)

        if cancel_event and cancel_event.is_set():
            raise AcquisitionCancelledError("Acquisition cancelled before start.")

        started_at = datetime.now(timezone.utc)
        output = adapter.extract_firmware(
            device,
            identification,
            progress_callback=progress_callback,
            cancel_event=cancel_event,
        )
        completed_at = datetime.now(timezone.utc)

        if cancel_event and cancel_event.is_set():
            raise AcquisitionCancelledError("Acquisition cancelled after read; output discarded.")

        if not output.data:
            raise AcquisitionIntegrityError("Acquisition returned 0 bytes; refusing to save empty firmware.")

        if output.expected_bytes is not None and len(output.data) != output.expected_bytes:
            raise AcquisitionIntegrityError(
                f"Incomplete acquisition detected: expected {output.expected_bytes} bytes, "
                f"received {len(output.data)} bytes."
            )

        md5_hex, sha256_hex = compute_bytes_hashes(output.data)
        label = device_label or device.product or f"{device.vendor_id_hex}_{device.product_id_hex}"

        acq_meta = AcquisitionMetadata(
            device_key=device.device_key,
            device_label=label,
            vendor_id_hex=device.vendor_id_hex,
            product_id_hex=device.product_id_hex,
            chipset_id=identification.chipset_id,
            chipset_name=identification.chipset_name,
            protocol_adapter=adapter.adapter_name,
            protocol_name=output.protocol_name,
            protocol_verified=capability.is_verified,
            bytes_acquired=len(output.data),
            expected_bytes=output.expected_bytes,
            sha256=sha256_hex,
            md5=md5_hex,
            started_at=started_at,
            completed_at=completed_at,
            verified=True,
            is_simulated=output.is_simulated,
            notes=output.notes or notes,
        )

        record = backup_manager.create_backup_from_bytes(
            output.data,
            device_name=label,
            chipset_id=identification.chipset_id,
            chipset_name=identification.chipset_name,
            vendor_id_hex=device.vendor_id_hex,
            product_id_hex=device.product_id_hex,
            source_type=(
                "simulated_acquisition" if output.is_simulated else "device_acquisition"
            ),
            notes=notes or output.notes,
            extra={"acquisition": acq_meta.model_dump(mode="json")},
        )

        # Double-check saved backup file integrity before ever reporting success.
        verification = backup_manager.verify_backup(record.backup_dir)
        if not verification.ok:
            raise AcquisitionIntegrityError(
                f"Saved backup failed verification: {'; '.join(verification.errors)}"
            )

        return record, acq_meta
