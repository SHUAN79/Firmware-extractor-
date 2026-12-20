"""Unit tests for USB metadata parsing, enumeration, hotplug diffing, and error handling."""

from __future__ import annotations

import errno

import pytest

from app.core.usb_manager import (
    USBManager,
    USBPermissionError,
    build_device_key,
    parse_usb_device,
)
from app.models.device import ConnectionStatus, DeviceMode


def test_parse_mass_storage_device(actions_msc_device):
    info = parse_usb_device(actions_msc_device, is_simulated=True)
    assert info.vendor_id == 0x10D6
    assert info.product_id == 0x1000
    assert info.vendor_id_hex == "0x10D6"
    assert info.product_id_hex == "0x1000"
    assert info.manufacturer == "Actions Semiconductor"
    assert info.serial_number == "SN-ACT-001"
    assert info.detected_mode == DeviceMode.NORMAL_MASS_STORAGE
    assert info.connection_status == ConnectionStatus.CONNECTED
    assert len(info.interfaces) == 1
    assert len(info.interfaces[0].endpoints) == 2
    assert info.interfaces[0].endpoints[0].direction == "IN"
    assert info.is_simulated is True


def test_parse_vendor_specific_device(actions_vendor_device):
    info = parse_usb_device(actions_vendor_device, is_simulated=True)
    assert info.detected_mode == DeviceMode.VENDOR_SPECIFIC_CANDIDATE
    assert info.device_class_hex == "0xFF"


def test_scan_with_diff_detects_connect_and_disconnect(actions_msc_device, smartlink_device):
    pool = [actions_msc_device]
    manager = USBManager(device_finder=lambda find_all=True: list(pool))

    devs1, diff1 = manager.scan_with_diff()
    assert len(devs1) == 1
    assert len(diff1.connected) == 1
    assert len(diff1.disconnected) == 0

    # Connect second device
    pool.append(smartlink_device)
    devs2, diff2 = manager.scan_with_diff()
    assert len(devs2) == 2
    assert len(diff2.connected) == 1
    assert diff2.connected[0].product_id == 0x5678
    assert len(diff2.retained) == 1

    # Disconnect first device
    pool.remove(actions_msc_device)
    devs3, diff3 = manager.scan_with_diff()
    assert len(devs3) == 1
    assert len(diff3.disconnected) == 1
    assert diff3.disconnected[0].connection_status == ConnectionStatus.DISCONNECTED
    assert diff3.disconnected[0].vendor_id == 0x10D6


def test_build_device_key_prefers_serial():
    k1 = build_device_key(0x10D6, 0x1000, bus=1, address=2, serial_number="ABC 123")
    assert k1 == "10d6:1000:sn=ABC_123"
    k2 = build_device_key(0x10D6, 0x1000, bus=1, address=2, serial_number=None)
    assert k2 == "10d6:1000:bus1-addr2"


def test_permission_error_is_translated(monkeypatch):
    import app.core.usb_manager as um

    class _FakeCore:
        @staticmethod
        def find(find_all=True, backend=None):
            err = OSError("Access denied")
            err.errno = errno.EACCES
            raise err

    class _FakeUSB:
        core = _FakeCore()

    monkeypatch.setattr(um, "PYUSB_AVAILABLE", True)
    monkeypatch.setattr(um, "usb", _FakeUSB())

    manager = um.USBManager(backend=object())
    with pytest.raises(USBPermissionError):
        manager.scan(raise_on_error=True)

    # Non-raising scan stores readable error
    assert manager.scan(raise_on_error=False) == []
    assert "permission denied" in (manager.last_error or "").lower()


def test_missing_backend_raises_clear_error(monkeypatch):
    import app.core.usb_manager as um

    monkeypatch.setattr(um, "PYUSB_AVAILABLE", False)
    manager = um.USBManager()
    with pytest.raises(um.USBBackendMissingError):
        manager.scan(raise_on_error=True)


def test_descriptor_disconnect_records_warning():
    class _BrokenIterDevice:
        idVendor = 0x10D6
        idProduct = 0x1099
        bus = 1
        address = 9
        bDeviceClass = 0x00
        iManufacturer = 0
        iProduct = 0
        iSerialNumber = 0

        def __iter__(self):
            raise OSError(errno.ENODEV, "No such device")

    info = parse_usb_device(_BrokenIterDevice(), is_simulated=True)
    assert info.interfaces == []
    assert info.descriptor_warnings
    assert "configuration descriptors" in info.descriptor_warnings[0].lower()

