"""Shared pytest fixtures including realistic simulated USB devices and firmware samples."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import pytest


@dataclass
class FakeEndpoint:
    bEndpointAddress: int
    bmAttributes: int = 0x02  # Bulk
    wMaxPacketSize: int = 512


@dataclass
class FakeInterface:
    bInterfaceNumber: int
    bInterfaceClass: int
    bAlternateSetting: int = 0
    bInterfaceSubClass: int = 0x06
    bInterfaceProtocol: int = 0x50
    iInterface: int = 0
    description: str | None = None
    endpoints: list[FakeEndpoint] = field(default_factory=list)

    def __iter__(self) -> Iterator[FakeEndpoint]:
        return iter(self.endpoints)


@dataclass
class FakeConfig:
    interfaces: list[FakeInterface] = field(default_factory=list)

    def __iter__(self) -> Iterator[FakeInterface]:
        return iter(self.interfaces)


@dataclass
class FakeUSBDevice:
    """PyUSB-compatible simulated USB device for testing without hardware."""

    idVendor: int
    idProduct: int
    bus: int = 1
    address: int = 2
    port_numbers: tuple[int, ...] = (1,)
    bcdDevice: int = 0x0100
    bcdUSB: int = 0x0200
    bDeviceClass: int = 0x00
    bDeviceSubClass: int = 0x00
    bDeviceProtocol: int = 0x00
    iManufacturer: int = 1
    iProduct: int = 2
    iSerialNumber: int = 3
    manufacturer: str | None = None
    product: str | None = None
    serial_number: str | None = None
    configs: list[FakeConfig] = field(default_factory=list)
    is_simulated: bool = True

    def __iter__(self) -> Iterator[FakeConfig]:
        return iter(self.configs)


@pytest.fixture
def actions_msc_device() -> FakeUSBDevice:
    return FakeUSBDevice(
        idVendor=0x10D6,
        idProduct=0x1000,
        bus=1,
        address=4,
        manufacturer="Actions Semiconductor",
        product="USB Mass Storage Player",
        serial_number="SN-ACT-001",
        configs=[
            FakeConfig(
                interfaces=[
                    FakeInterface(
                        bInterfaceNumber=0,
                        bInterfaceClass=0x08,
                        endpoints=[
                            FakeEndpoint(0x81, 0x02, 512),
                            FakeEndpoint(0x02, 0x02, 512),
                        ],
                    )
                ]
            )
        ],
    )


@pytest.fixture
def actions_vendor_device() -> FakeUSBDevice:
    return FakeUSBDevice(
        idVendor=0x10D6,
        idProduct=0x2000,
        bus=1,
        address=5,
        manufacturer="Actions",
        product="ATJ2157 Research Sample",
        serial_number="SN-2157-001",
        bDeviceClass=0xFF,
        configs=[
            FakeConfig(
                interfaces=[
                    FakeInterface(
                        bInterfaceNumber=0,
                        bInterfaceClass=0xFF,
                        bInterfaceSubClass=0x00,
                        bInterfaceProtocol=0x00,
                        endpoints=[
                            FakeEndpoint(0x81, 0x02, 512),
                            FakeEndpoint(0x01, 0x02, 512),
                        ],
                    )
                ]
            )
        ],
    )


@pytest.fixture
def smartlink_device() -> FakeUSBDevice:
    return FakeUSBDevice(
        idVendor=0x1234,
        idProduct=0x5678,
        bus=2,
        address=3,
        manufacturer="Smartlink",
        product="SL6801 Audio Player",
        serial_number="SN-SL-001",
        configs=[
            FakeConfig(
                interfaces=[
                    FakeInterface(
                        bInterfaceNumber=0,
                        bInterfaceClass=0x08,
                        endpoints=[FakeEndpoint(0x81, 0x02, 512)],
                    )
                ]
            )
        ],
    )


@pytest.fixture
def sample_firmware_file(tmp_path: Path) -> Path:
    data = bytearray(1024)
    data[0:4] = b"\x27\x05\x19\x56"  # uImage magic
    data[4:8] = b"\x11\x22\x33\x44"
    data[8:12] = b"\x55\x66\x77\x88"
    data[12:16] = (512).to_bytes(4, "big")
    data[256:260] = b"AFI "
    data[510:512] = b"\x55\xaa"
    for i in range(600, 1024):
        data[i] = (i * 37) % 256
    fw_path = tmp_path / "sample_fw.bin"
    fw_path.write_bytes(bytes(data))
    return fw_path
