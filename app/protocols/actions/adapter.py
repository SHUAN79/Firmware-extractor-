"""Actions Semiconductor read-only adapter (placeholder awaiting verified protocol spec)."""

from __future__ import annotations

from threading import Event

from app import UNSUPPORTED_EXTRACTION_MESSAGE
from app.models.device import DeviceMode, IdentificationResult, USBDeviceInfo
from app.protocols.base import (
    BaseProtocolAdapter,
    ProgressCallback,
    ProtocolCapability,
    RawAcquisitionOutput,
    UnsupportedProtocolError,
)


class ActionsProtocolAdapter(BaseProtocolAdapter):
    """Adapter for Actions Semiconductor devices (ATJ2157, ATJ2158, and related families).

    IMPORTANT:
    No verified, documented read-only firmware extraction protocol is currently implemented
    for Actions Semiconductor devices in this build. This adapter performs passive
    descriptor inspection ONLY and NEVER transmits undocumented USB commands or treats
    accessible mass-storage files as internal firmware.
    """

    adapter_name = "actions"
    display_name = "Actions Semiconductor Adapter"
    protocol_name = "actions_unimplemented"
    is_verified_read_only = False

    def supports_device(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> bool:
        if identification.protocol_adapter == self.adapter_name:
            return True
        if device.vendor_id == 0x10D6:
            return True
        family = (identification.suspected_chipset_family or "").lower()
        return "actions" in family or "atj" in family

    def probe_capabilities(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> ProtocolCapability:
        iface_labels = [
            f"IF#{iface.interface_number}: {iface.interface_class_hex} ({iface.interface_class_name})"
            for iface in device.interfaces
        ]
        if device.detected_mode == DeviceMode.NORMAL_MASS_STORAGE:
            detail = (
                f"{UNSUPPORTED_EXTRACTION_MESSAGE} "
                "Device is in standard USB Mass Storage mode; user-accessible storage files "
                "are NOT internal device firmware."
            )
        else:
            detail = (
                f"{UNSUPPORTED_EXTRACTION_MESSAGE} "
                "No verified read-only Actions Semiconductor extraction protocol is registered."
            )
        return ProtocolCapability(
            adapter_name=self.adapter_name,
            protocol_name=self.protocol_name,
            read_only=True,
            is_verified=False,
            can_extract=False,
            detected_interfaces=iface_labels,
            message=detail,
        )

    def extract_firmware(
        self,
        device: USBDeviceInfo,
        identification: IdentificationResult,
        progress_callback: ProgressCallback | None = None,
        cancel_event: Event | None = None,
    ) -> RawAcquisitionOutput:
        # Never send undocumented USB commands to hardware.
        raise UnsupportedProtocolError(UNSUPPORTED_EXTRACTION_MESSAGE)
