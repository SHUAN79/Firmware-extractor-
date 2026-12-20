"""Smartlink read-only adapter (placeholder awaiting verified protocol spec)."""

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


class SmartlinkProtocolAdapter(BaseProtocolAdapter):
    """Adapter for Smartlink-based players and SL6801 research targets.

    IMPORTANT:
    No verified, documented read-only firmware extraction protocol is currently implemented
    for Smartlink devices in this build. This adapter inspects descriptors passively and
    never sends undocumented commands to connected USB hardware.
    """

    adapter_name = "smartlink"
    display_name = "Smartlink Adapter"
    protocol_name = "smartlink_unimplemented"
    is_verified_read_only = False

    def supports_device(
        self, device: USBDeviceInfo, identification: IdentificationResult
    ) -> bool:
        if identification.protocol_adapter == self.adapter_name:
            return True
        family = (identification.suspected_chipset_family or "").lower()
        chipset = (identification.chipset_name or "").lower()
        return "smartlink" in family or "sl6801" in chipset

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
                "Device exposes USB Mass Storage only; copying accessible files does NOT "
                "extract internal firmware."
            )
        else:
            detail = (
                f"{UNSUPPORTED_EXTRACTION_MESSAGE} "
                "No verified read-only Smartlink extraction protocol is registered."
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
