"""Unit tests for DeviceIdentifier: separate identity layers, evidence, and manual override."""

from __future__ import annotations

import pytest

from app import UNSUPPORTED_EXTRACTION_MESSAGE
from app.core.device_identifier import DeviceIdentifier
from app.core.usb_manager import parse_usb_device
from app.models.device import ExtractionSupportStatus, IdentificationConfidence


def test_vid_only_does_not_claim_specific_chipset(actions_msc_device):
    identifier = DeviceIdentifier()
    dev = parse_usb_device(actions_msc_device, is_simulated=True)
    result = identifier.identify(dev)

    # VID 0x10D6 identifies USB vendor ONLY, never a specific chipset model.
    assert result.usb_vendor_name == "Actions Semiconductor Co., Ltd."
    assert result.usb_vendor_verified is True
    assert result.chipset_id is None
    assert result.chipset_name is None
    assert result.suspected_chipset_family == "Actions SoC Family"
    assert result.confidence == IdentificationConfidence.LOW
    assert result.is_verified is False
    assert result.extraction_support == ExtractionSupportStatus.UNSUPPORTED
    assert result.extraction_message == UNSUPPORTED_EXTRACTION_MESSAGE
    assert len(result.evidence) >= 2


def test_descriptor_keyword_is_unverified_medium_confidence(actions_vendor_device):
    identifier = DeviceIdentifier()
    dev = parse_usb_device(actions_vendor_device, is_simulated=True)
    result = identifier.identify(dev)

    assert result.chipset_id == "actions_atj2157"
    assert result.chipset_name == "ATJ2157"
    assert result.confidence == IdentificationConfidence.MEDIUM
    assert result.is_verified is False
    assert result.extraction_support == ExtractionSupportStatus.UNSUPPORTED


def test_smartlink_sl6801_match(smartlink_device):
    identifier = DeviceIdentifier()
    dev = parse_usb_device(smartlink_device, is_simulated=True)
    result = identifier.identify(dev)

    assert result.chipset_id == "sl6801"
    assert result.usb_vendor_name is None
    assert result.usb_vendor_verified is False
    assert result.is_verified is False
    assert result.extraction_support == ExtractionSupportStatus.UNSUPPORTED


def test_manual_override_works_and_clears(actions_msc_device):
    identifier = DeviceIdentifier()
    dev = parse_usb_device(actions_msc_device, is_simulated=True)
    identifier.set_manual_override(dev.device_key, "actions_atj2158", note="Confirmed on PCB")

    overridden = identifier.identify(dev)
    assert overridden.chipset_id == "actions_atj2158"
    assert overridden.confidence == IdentificationConfidence.MANUAL
    assert overridden.is_manual_override is True
    assert overridden.is_verified is False
    assert overridden.manual_note == "Confirmed on PCB"

    identifier.clear_manual_override(dev.device_key)
    cleared = identifier.identify(dev)
    assert cleared.chipset_id is None
    assert cleared.is_manual_override is False


def test_manual_override_rejects_unknown_chipset():
    identifier = DeviceIdentifier()
    with pytest.raises(ValueError):
        identifier.set_manual_override("10d6:1000", "nonexistent_chip")
