"""Modular USB and chipset identification engine separating vendor, USB, and chipset identities."""

from __future__ import annotations

import json
from pathlib import Path

from app import UNSUPPORTED_EXTRACTION_MESSAGE
from app.core.logger import get_logger
from app.core.paths import get_database_dir
from app.models.device import (
    ChipsetDefinition,
    ExtractionSupportStatus,
    IdentificationConfidence,
    IdentificationEvidence,
    IdentificationResult,
    USBClassHint,
    USBDeviceEntry,
    USBDeviceInfo,
    USBVendorEntry,
)


def _norm_hex(value: str | int) -> str:
    if isinstance(value, int):
        return f"0x{value:04X}"
    raw = value.strip().lower()
    if raw.startswith("0x"):
        raw = raw[2:]
    return f"0x{int(raw, 16):04X}"


def _norm_class_hex(value: str | int) -> str:
    if isinstance(value, int):
        return f"0x{value:02X}"
    raw = value.strip().lower()
    if raw.startswith("0x"):
        raw = raw[2:]
    return f"0x{int(raw, 16):02X}"


class DeviceIdentifier:
    """Identifies USB devices using JSON databases while keeping identity layers distinct.

    Design rules:
    - Never infer a specific chipset model from VID/PID alone unless the database entry
      explicitly states ``verification_status == 'verified'``.
    - Keep USB identity (VID:PID & USB-IF vendor), manufacturer identity, and chipset
      identity separate.
    - Support manual chipset assignment when automatic identification is inconclusive.
    """

    def __init__(self, database_dir: Path | None = None) -> None:
        self._logger = get_logger("device_identifier")
        self._database_dir = database_dir or get_database_dir()
        self._chipsets: dict[str, ChipsetDefinition] = {}
        self._vendors: dict[str, USBVendorEntry] = {}
        self._devices: dict[tuple[str, str], USBDeviceEntry] = {}
        self._class_hints: dict[str, USBClassHint] = {}
        self._manual_overrides: dict[str, tuple[str, str | None]] = {}
        self.reload()

    def reload(self) -> None:
        """Load chipset and USB identification databases from disk."""
        chipset_path = self._database_dir / "chipset_database.json"
        usb_path = self._database_dir / "usb_database.json"

        self._chipsets.clear()
        self._vendors.clear()
        self._devices.clear()
        self._class_hints.clear()

        if chipset_path.exists():
            data = json.loads(chipset_path.read_text(encoding="utf-8"))
            for item in data.get("chipsets", []):
                entry = ChipsetDefinition.model_validate(item)
                self._chipsets[entry.chipset_id] = entry
        else:
            self._logger.warning("Chipset database not found at %s", chipset_path)

        if usb_path.exists():
            data = json.loads(usb_path.read_text(encoding="utf-8"))
            for item in data.get("vendors", []):
                entry = USBVendorEntry.model_validate(item)
                self._vendors[_norm_hex(entry.vendor_id)] = entry
            for item in data.get("devices", []):
                entry = USBDeviceEntry.model_validate(item)
                self._devices[(_norm_hex(entry.vendor_id), _norm_hex(entry.product_id))] = entry
            for item in data.get("usb_class_hints", []):
                entry = USBClassHint.model_validate(item)
                self._class_hints[_norm_class_hex(entry.class_code)] = entry
        else:
            self._logger.warning("USB database not found at %s", usb_path)

    @property
    def chipsets(self) -> list[ChipsetDefinition]:
        return list(self._chipsets.values())

    @property
    def vendors(self) -> list[USBVendorEntry]:
        return list(self._vendors.values())

    @property
    def usb_devices(self) -> list[USBDeviceEntry]:
        return list(self._devices.values())

    @property
    def class_hints(self) -> list[USBClassHint]:
        return list(self._class_hints.values())

    def get_chipset(self, chipset_id: str) -> ChipsetDefinition | None:
        return self._chipsets.get(chipset_id)

    def search_chipsets(self, query: str) -> list[ChipsetDefinition]:
        q = query.strip().lower()
        if not q:
            return self.chipsets
        return [
            c
            for c in self._chipsets.values()
            if q in c.chipset_id.lower()
            or q in c.chipset_name.lower()
            or q in c.manufacturer.lower()
            or q in c.family.lower()
            or q in c.notes.lower()
        ]

    def set_manual_override(
        self, device_key: str, chipset_id: str, note: str | None = None
    ) -> None:
        """Manually assign a chipset to a device key when auto-detection is inconclusive."""
        if chipset_id not in self._chipsets:
            raise ValueError(f"Unknown chipset_id: {chipset_id}")
        self._manual_overrides[device_key] = (chipset_id, note)
        self._logger.info("Manual chipset override set for %s -> %s", device_key, chipset_id)

    def clear_manual_override(self, device_key: str) -> None:
        self._manual_overrides.pop(device_key, None)

    def get_manual_override(self, device_key: str) -> tuple[str, str | None] | None:
        return self._manual_overrides.get(device_key)

    def identify(self, device: USBDeviceInfo) -> IdentificationResult:
        """Identify a USB device with full evidence trail and explicit verification status."""
        vid_hex = _norm_hex(device.vendor_id)
        pid_hex = _norm_hex(device.product_id)
        usb_identity = f"{vid_hex}:{pid_hex}"

        evidence: list[IdentificationEvidence] = []
        warnings: list[str] = list(device.descriptor_warnings)

        # Layer 1: USB Vendor Identity (independent of chipset)
        vendor_entry = self._vendors.get(vid_hex)
        usb_vendor_name = vendor_entry.vendor_name if vendor_entry else None
        usb_vendor_verified = (
            vendor_entry is not None
            and vendor_entry.verification_status in ("verified", "verified_usb_if_vid")
        )
        if vendor_entry:
            evidence.append(
                IdentificationEvidence(
                    source="usb_database.json",
                    field="vendor_id",
                    value=vid_hex,
                    supports=f"USB vendor: {vendor_entry.vendor_name} (vendor-only identity)",
                    weight="medium" if usb_vendor_verified else "low",
                )
            )
            if device.usb_vendor_identity is None:
                device.usb_vendor_identity = vendor_entry.vendor_name

        # Layer 2: USB descriptor strings (Manufacturer / Product)
        manufacturer_identity = device.manufacturer.strip() if device.manufacturer else None
        descriptor_blob = " ".join(
            part.strip().lower()
            for part in (device.manufacturer or "", device.product or "")
            if part and part.strip()
        )
        if manufacturer_identity:
            evidence.append(
                IdentificationEvidence(
                    source="usb_descriptor",
                    field="iManufacturer",
                    value=manufacturer_identity,
                    supports="Reported USB manufacturer string (not chipset confirmation)",
                    weight="info",
                )
            )
        if device.product:
            evidence.append(
                IdentificationEvidence(
                    source="usb_descriptor",
                    field="iProduct",
                    value=device.product.strip(),
                    supports="Reported USB product string",
                    weight="info",
                )
            )

        # Layer 3: Interface class hints
        for iface in device.interfaces:
            hint = self._class_hints.get(_norm_class_hex(iface.interface_class))
            if hint:
                evidence.append(
                    IdentificationEvidence(
                        source="usb_class_hints",
                        field=f"interface[{iface.interface_number}].bInterfaceClass",
                        value=f"{iface.interface_class_hex} ({hint.name})",
                        supports=f"Mode hint: {hint.mode_hint}",
                        weight="info",
                    )
                )

        # Layer 4: Manual override takes precedence for chipset selection, never fabricates verification.
        override = self._manual_overrides.get(device.device_key)
        if override is not None:
            override_id, override_note = override
            chipset = self._chipsets[override_id]
            evidence.append(
                IdentificationEvidence(
                    source="user_override",
                    field="manual_chipset_selection",
                    value=chipset.chipset_name,
                    supports="Manually selected chipset by user (requires hardware verification)",
                    weight="manual",
                )
            )
            extraction_support = (
                ExtractionSupportStatus.SUPPORTED
                if chipset.extraction_protocol_verified
                else ExtractionSupportStatus.UNSUPPORTED
            )
            return IdentificationResult(
                device_key=device.device_key,
                usb_identity=usb_identity,
                usb_vendor_name=usb_vendor_name,
                usb_vendor_verified=usb_vendor_verified,
                manufacturer_identity=manufacturer_identity or chipset.manufacturer,
                chipset_id=chipset.chipset_id,
                chipset_name=chipset.chipset_name,
                suspected_chipset_family=chipset.family,
                detected_mode=device.detected_mode,
                confidence=IdentificationConfidence.MANUAL,
                is_verified=False,
                is_manual_override=True,
                manual_note=override_note,
                protocol_adapter=chipset.protocol_adapter,
                extraction_support=extraction_support,
                extraction_message=(
                    f"Protocol available: {chipset.documented_read_only_protocol}"
                    if chipset.extraction_protocol_verified and chipset.documented_read_only_protocol
                    else UNSUPPORTED_EXTRACTION_MESSAGE
                ),
                evidence=evidence,
                warnings=warnings,
            )

        # Layer 5: Exact VID:PID entry in usb_database.json (only trusted if verified).
        exact = self._devices.get((vid_hex, pid_hex))
        if exact is not None:
            exact_verified = exact.verification_status == "verified"
            evidence.append(
                IdentificationEvidence(
                    source="usb_database.json",
                    field="vendor_id:product_id",
                    value=usb_identity,
                    supports=(
                        f"Matched {exact.product_label} (status={exact.verification_status})"
                    ),
                    weight="high" if exact_verified else "low",
                )
            )
            chipset = self._chipsets.get(exact.chipset_id) if exact.chipset_id else None
            if chipset is not None:
                is_verified = exact_verified and chipset.verification_status == "verified"
                extraction_support = (
                    ExtractionSupportStatus.SUPPORTED
                    if is_verified and chipset.extraction_protocol_verified
                    else ExtractionSupportStatus.UNSUPPORTED
                )
                return IdentificationResult(
                    device_key=device.device_key,
                    usb_identity=usb_identity,
                    usb_vendor_name=usb_vendor_name,
                    usb_vendor_verified=usb_vendor_verified,
                    manufacturer_identity=manufacturer_identity or exact.manufacturer_name,
                    chipset_id=chipset.chipset_id,
                    chipset_name=chipset.chipset_name,
                    suspected_chipset_family=chipset.family,
                    detected_mode=device.detected_mode,
                    confidence=(
                        IdentificationConfidence.VERIFIED
                        if is_verified
                        else IdentificationConfidence.MEDIUM
                    ),
                    is_verified=is_verified,
                    protocol_adapter=chipset.protocol_adapter,
                    extraction_support=extraction_support,
                    extraction_message=(
                        f"Verified read-only protocol: {chipset.documented_read_only_protocol}"
                        if extraction_support == ExtractionSupportStatus.SUPPORTED
                        else UNSUPPORTED_EXTRACTION_MESSAGE
                    ),
                    evidence=evidence,
                    warnings=warnings,
                )

        # Layer 6: Specific chipset keyword match in descriptor strings (still unverified!).
        specific_matches: list[ChipsetDefinition] = []
        family_matches: list[ChipsetDefinition] = []
        if descriptor_blob:
            for chipset in self._chipsets.values():
                keywords = [
                    str(k).lower()
                    for k in chipset.identification_hints.get("string_keywords", [])
                ]
                matched = [k for k in keywords if k in descriptor_blob]
                if matched:
                    evidence.append(
                        IdentificationEvidence(
                            source="chipset_database.json",
                            field="descriptor_keyword",
                            value=", ".join(matched),
                            supports=(
                                f"Descriptor text mentions {chipset.chipset_name} "
                                "(unverified heuristic)"
                            ),
                            weight="medium"
                            if chipset.verification_status != "family_placeholder"
                            else "low",
                        )
                    )
                    if chipset.verification_status == "family_placeholder":
                        family_matches.append(chipset)
                    else:
                        specific_matches.append(chipset)

        if len(specific_matches) == 1:
            chipset = specific_matches[0]
            warnings.append(
                f"Chipset {chipset.chipset_name} inferred from USB string descriptor only; "
                "confirm via PCB marking before treating as verified."
            )
            return IdentificationResult(
                device_key=device.device_key,
                usb_identity=usb_identity,
                usb_vendor_name=usb_vendor_name,
                usb_vendor_verified=usb_vendor_verified,
                manufacturer_identity=manufacturer_identity or chipset.manufacturer,
                chipset_id=chipset.chipset_id,
                chipset_name=chipset.chipset_name,
                suspected_chipset_family=chipset.family,
                detected_mode=device.detected_mode,
                confidence=IdentificationConfidence.MEDIUM,
                is_verified=False,
                protocol_adapter=chipset.protocol_adapter,
                extraction_support=ExtractionSupportStatus.UNSUPPORTED,
                extraction_message=UNSUPPORTED_EXTRACTION_MESSAGE,
                evidence=evidence,
                warnings=warnings,
            )

        if len(specific_matches) > 1:
            warnings.append(
                "Multiple candidate chipsets matched descriptor text; manual identification required."
            )

        # Layer 7: Vendor-only match -> suspected family ONLY, never claim exact chipset!
        if vendor_entry and vendor_entry.suspected_chipset_family:
            matched_family = next(
                (
                    c
                    for c in self._chipsets.values()
                    if c.family == vendor_entry.suspected_chipset_family
                    and c.verification_status == "family_placeholder"
                ),
                None,
            )
            warnings.append(
                f"USB VID {vid_hex} identifies vendor ({vendor_entry.vendor_name}) only. "
                "Specific chipset model cannot be determined from VID alone."
            )
            return IdentificationResult(
                device_key=device.device_key,
                usb_identity=usb_identity,
                usb_vendor_name=usb_vendor_name,
                usb_vendor_verified=usb_vendor_verified,
                manufacturer_identity=manufacturer_identity,
                chipset_id=None,
                chipset_name=None,
                suspected_chipset_family=vendor_entry.suspected_chipset_family,
                detected_mode=device.detected_mode,
                confidence=IdentificationConfidence.LOW,
                is_verified=False,
                protocol_adapter=matched_family.protocol_adapter if matched_family else None,
                extraction_support=ExtractionSupportStatus.UNSUPPORTED,
                extraction_message=UNSUPPORTED_EXTRACTION_MESSAGE,
                evidence=evidence,
                warnings=warnings,
            )

        if family_matches:
            fam = family_matches[0]
            warnings.append(
                "Only a chipset family keyword matched USB descriptor strings; "
                "specific chipset remains unidentified."
            )
            return IdentificationResult(
                device_key=device.device_key,
                usb_identity=usb_identity,
                usb_vendor_name=usb_vendor_name,
                usb_vendor_verified=usb_vendor_verified,
                manufacturer_identity=manufacturer_identity,
                chipset_id=None,
                chipset_name=None,
                suspected_chipset_family=fam.family,
                detected_mode=device.detected_mode,
                confidence=IdentificationConfidence.LOW,
                is_verified=False,
                protocol_adapter=fam.protocol_adapter,
                extraction_support=ExtractionSupportStatus.UNSUPPORTED,
                extraction_message=UNSUPPORTED_EXTRACTION_MESSAGE,
                evidence=evidence,
                warnings=warnings,
            )

        # Fallback: Unknown device
        return IdentificationResult(
            device_key=device.device_key,
            usb_identity=usb_identity,
            usb_vendor_name=usb_vendor_name,
            usb_vendor_verified=usb_vendor_verified,
            manufacturer_identity=manufacturer_identity,
            chipset_id=None,
            chipset_name=None,
            suspected_chipset_family=None,
            detected_mode=device.detected_mode,
            confidence=IdentificationConfidence.UNKNOWN,
            is_verified=False,
            protocol_adapter=None,
            extraction_support=ExtractionSupportStatus.UNSUPPORTED,
            extraction_message=UNSUPPORTED_EXTRACTION_MESSAGE,
            evidence=evidence,
            warnings=warnings,
        )
