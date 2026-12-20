"""Structured Pydantic models for USB devices, chipsets, and identification."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class DeviceMode(str, Enum):
    """Detected operating mode inferred from USB interface descriptors."""

    NORMAL_MASS_STORAGE = "normal_mass_storage"
    VENDOR_SPECIFIC_CANDIDATE = "vendor_specific_or_bootloader_candidate"
    BOOTLOADER_VERIFIED = "bootloader_verified"
    HID = "hid_control"
    AUDIO = "usb_audio"
    CDC_SERIAL = "cdc_serial"
    COMPOSITE = "composite"
    UNKNOWN = "unknown"


class ConnectionStatus(str, Enum):
    """Live USB connection state."""

    CONNECTED = "connected"
    DISCONNECTED = "disconnected"


class IdentificationConfidence(str, Enum):
    """Confidence level for chipset / device identification."""

    VERIFIED = "verified"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"
    MANUAL = "manual"


class ExtractionSupportStatus(str, Enum):
    """Whether a verified read-only firmware extraction protocol is available."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class USBEndpointInfo(BaseModel):
    """Minimal endpoint descriptor metadata."""

    address: int
    address_hex: str
    direction: str
    transfer_type: str
    max_packet_size: int


class USBInterfaceInfo(BaseModel):
    """USB interface descriptor metadata."""

    interface_number: int
    alternate_setting: int = 0
    interface_class: int
    interface_class_hex: str
    interface_class_name: str
    interface_subclass: int = 0
    interface_protocol: int = 0
    description: str | None = None
    endpoints: list[USBEndpointInfo] = Field(default_factory=list)


class USBDeviceInfo(BaseModel):
    """Enumerated USB device metadata, independent of chipset assumptions."""

    device_key: str
    vendor_id: int
    product_id: int
    vendor_id_hex: str
    product_id_hex: str
    bus: int | None = None
    address: int | None = None
    port_numbers: list[int] = Field(default_factory=list)
    bcd_device: str | None = None
    usb_version: str | None = None
    manufacturer: str | None = None
    product: str | None = None
    serial_number: str | None = None
    device_class: int = 0
    device_class_hex: str = "0x00"
    device_class_name: str = "Defined at Interface Level"
    device_subclass: int = 0
    device_protocol: int = 0
    interfaces: list[USBInterfaceInfo] = Field(default_factory=list)
    connection_status: ConnectionStatus = ConnectionStatus.CONNECTED
    detected_mode: DeviceMode = DeviceMode.UNKNOWN
    usb_vendor_identity: str | None = None
    descriptor_warnings: list[str] = Field(default_factory=list)
    first_seen: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_seen: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_simulated: bool = False

    @property
    def display_name(self) -> str:
        parts = []
        if self.manufacturer:
            parts.append(self.manufacturer.strip())
        if self.product:
            parts.append(self.product.strip())
        if parts:
            return " ".join(parts)
        return f"USB Device {self.vendor_id_hex}:{self.product_id_hex}"


class IdentificationEvidence(BaseModel):
    """Single piece of auditable evidence used during identification."""

    source: str
    field: str
    value: str
    supports: str
    weight: str = "info"


class IdentificationResult(BaseModel):
    """Result separating USB identity, manufacturer identity, and chipset identity."""

    device_key: str
    # Separate identity layers
    usb_identity: str
    usb_vendor_name: str | None = None
    usb_vendor_verified: bool = False
    manufacturer_identity: str | None = None
    chipset_id: str | None = None
    chipset_name: str | None = None
    suspected_chipset_family: str | None = None
    # Mode and verification
    detected_mode: DeviceMode = DeviceMode.UNKNOWN
    confidence: IdentificationConfidence = IdentificationConfidence.UNKNOWN
    is_verified: bool = False
    is_manual_override: bool = False
    manual_note: str | None = None
    # Protocol / extraction status
    protocol_adapter: str | None = None
    extraction_support: ExtractionSupportStatus = ExtractionSupportStatus.UNSUPPORTED
    extraction_message: str = (
        "Firmware extraction is not currently supported for this device."
    )
    # Audit trail
    evidence: list[IdentificationEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ChipsetDefinition(BaseModel):
    """Schema for entries in database/chipset_database.json."""

    chipset_id: str
    chipset_name: str
    manufacturer: str
    family: str
    verification_status: str
    extraction_protocol_verified: bool = False
    protocol_adapter: str | None = None
    documented_read_only_protocol: str | None = None
    known_usb_modes: list[str] = Field(default_factory=list)
    identification_hints: dict[str, Any] = Field(default_factory=dict)
    notes: str = ""


class USBVendorEntry(BaseModel):
    """Schema for vendor entries in database/usb_database.json."""

    vendor_id: str
    vendor_name: str
    identity_level: str = "vendor_only"
    verification_status: str = "unverified"
    suspected_chipset_family: str | None = None
    notes: str = ""


class USBDeviceEntry(BaseModel):
    """Schema for verified VID:PID entries in database/usb_database.json."""

    vendor_id: str
    product_id: str
    product_label: str
    manufacturer_name: str | None = None
    chipset_id: str | None = None
    operating_mode: str = "unknown"
    verification_status: str = "unverified"
    source_evidence: str = ""
    notes: str = ""


class USBClassHint(BaseModel):
    """Schema for USB class hints in database/usb_database.json."""

    class_code: str
    name: str
    mode_hint: str
    notes: str = ""
