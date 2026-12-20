"""Real PyUSB/libusb enumeration, metadata parsing, backend diagnostics, and hotplug diffing."""

from __future__ import annotations

import errno
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.core.logger import get_logger
from app.core.paths import get_bundle_root, get_runtime_root
from app.models.device import (
    ConnectionStatus,
    DeviceMode,
    USBDeviceInfo,
    USBEndpointInfo,
    USBInterfaceInfo,
)

try:
    import usb.core
    import usb.util
    import usb.backend.libusb1 as libusb1_backend

    PYUSB_AVAILABLE = True
except ImportError:
    usb = None  # type: ignore[assignment]
    libusb1_backend = None  # type: ignore[assignment]
    PYUSB_AVAILABLE = False


USB_CLASS_NAMES: dict[int, str] = {
    0x00: "Defined at Interface Level",
    0x01: "Audio",
    0x02: "Communications / CDC Control",
    0x03: "HID",
    0x05: "Physical",
    0x06: "Still Imaging",
    0x07: "Printer",
    0x08: "Mass Storage",
    0x09: "Hub",
    0x0A: "CDC-Data",
    0x0B: "Smart Card",
    0x0D: "Content Security",
    0x0E: "Video",
    0x0F: "Personal Healthcare",
    0x10: "Audio/Video",
    0xDC: "Diagnostic Device",
    0xE0: "Wireless Controller",
    0xEF: "Miscellaneous (Composite)",
    0xFE: "Application Specific",
    0xFF: "Vendor Specific",
}

ENDPOINT_TRANSFER_TYPES: dict[int, str] = {
    0x00: "Control",
    0x01: "Isochronous",
    0x02: "Bulk",
    0x03: "Interrupt",
}


class USBError(RuntimeError):
    """Base error for USB enumeration or backend failures."""


class USBBackendMissingError(USBError):
    """Raised when PyUSB or a usable libusb backend library is unavailable."""


class USBPermissionError(USBError):
    """Raised when the OS denies access to USB descriptors or bus nodes."""


@dataclass
class USBScanDiff:
    """Changes detected between two USB enumeration scans."""

    connected: list[USBDeviceInfo] = field(default_factory=list)
    disconnected: list[USBDeviceInfo] = field(default_factory=list)
    retained: list[USBDeviceInfo] = field(default_factory=list)


@dataclass
class USBBackendStatus:
    """Diagnostic status of PyUSB and the libusb native backend."""

    pyusb_installed: bool
    backend_available: bool
    backend_name: str
    library_path: str | None = None
    message: str = ""
    platform: str = sys.platform


def _bcd_to_version(bcd: int | None) -> str | None:
    if bcd is None:
        return None
    major = (bcd >> 8) & 0xFF
    minor_hi = (bcd >> 4) & 0x0F
    minor_lo = bcd & 0x0F
    return f"{major:x}.{minor_hi:x}{minor_lo:x}"


def _class_name(code: int) -> str:
    return USB_CLASS_NAMES.get(code, f"Unknown (0x{code:02X})")


def infer_device_mode(
    device_class: int, interfaces: list[USBInterfaceInfo]
) -> DeviceMode:
    """Infer high-level operating mode from USB descriptors without inventing chipset facts."""
    iface_classes = {iface.interface_class for iface in interfaces}
    if not iface_classes and device_class:
        iface_classes = {device_class}

    has_msc = 0x08 in iface_classes
    has_vendor = 0xFF in iface_classes
    has_hid = 0x03 in iface_classes
    has_audio = 0x01 in iface_classes
    has_cdc = 0x02 in iface_classes or 0x0A in iface_classes

    if has_vendor and not has_msc:
        return DeviceMode.VENDOR_SPECIFIC_CANDIDATE
    if has_msc and len(iface_classes) == 1:
        return DeviceMode.NORMAL_MASS_STORAGE
    if has_msc and has_vendor:
        return DeviceMode.COMPOSITE
    if has_msc:
        return DeviceMode.NORMAL_MASS_STORAGE
    if has_hid and len(iface_classes) == 1:
        return DeviceMode.HID
    if has_audio and len(iface_classes) <= 2:
        return DeviceMode.AUDIO
    if has_cdc and len(iface_classes) <= 2:
        return DeviceMode.CDC_SERIAL
    if device_class == 0xEF or len(iface_classes) > 1:
        return DeviceMode.COMPOSITE
    return DeviceMode.UNKNOWN


def build_device_key(
    vendor_id: int,
    product_id: int,
    bus: int | None = None,
    address: int | None = None,
    serial_number: str | None = None,
) -> str:
    """Build a stable identifier key for tracking connections/disconnections."""
    if serial_number:
        clean_sn = "".join(c if c.isalnum() or c in "-_" else "_" for c in serial_number.strip())
        if clean_sn:
            return f"{vendor_id:04x}:{product_id:04x}:sn={clean_sn}"
    if bus is not None and address is not None:
        return f"{vendor_id:04x}:{product_id:04x}:bus{bus}-addr{address}"
    return f"{vendor_id:04x}:{product_id:04x}"


def _find_candidate_libusb_paths() -> list[Path]:
    candidates: list[Path] = []
    env_path = os.environ.get("ASFE_LIBUSB_PATH")
    if env_path:
        candidates.append(Path(env_path))

    bundle = get_bundle_root()
    runtime = get_runtime_root()
    if sys.platform == "win32":
        candidates.extend(
            [
                bundle / "libusb-1.0.dll",
                bundle / "drivers" / "libusb-1.0.dll",
                runtime / "libusb-1.0.dll",
                runtime / "drivers" / "libusb-1.0.dll",
            ]
        )
    else:
        prefix = os.environ.get("PREFIX", "")
        if prefix:
            candidates.append(Path(prefix) / "lib" / "libusb-1.0.so")
            candidates.append(Path(prefix) / "lib" / "libusb-1.0.so.0")
        candidates.extend(
            [
                Path("/usr/lib/libusb-1.0.so"),
                Path("/usr/lib/aarch64-linux-gnu/libusb-1.0.so.0"),
                Path("/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0"),
                bundle / "libusb-1.0.so",
            ]
        )
    return candidates


def _resolve_libusb_backend(
    explicit_lib_path: str | None = None,
) -> tuple[Any | None, USBBackendStatus]:
    if not PYUSB_AVAILABLE:
        return None, USBBackendStatus(
            pyusb_installed=False,
            backend_available=False,
            backend_name="none",
            message=(
                "PyUSB is not installed. Run `pip install pyusb` and ensure libusb-1.0 is available."
            ),
        )

    assert libusb1_backend is not None

    if explicit_lib_path:
        backend = libusb1_backend.get_backend(find_library=lambda _name: explicit_lib_path)
        if backend is not None:
            return backend, USBBackendStatus(
                pyusb_installed=True,
                backend_available=True,
                backend_name="libusb1",
                library_path=explicit_lib_path,
                message="Loaded libusb1 backend from explicit path.",
            )

    # First let PyUSB try standard OS resolution.
    backend = libusb1_backend.get_backend()
    if backend is not None:
        return backend, USBBackendStatus(
            pyusb_installed=True,
            backend_available=True,
            backend_name="libusb1",
            message="Loaded system libusb1 backend.",
        )

    # Next check bundled / platform-specific fallback locations.
    found_but_failed: list[str] = []
    for path in _find_candidate_libusb_paths():
        if path.exists():
            resolved = str(path)
            backend = libusb1_backend.get_backend(find_library=lambda _name, p=resolved: p)
            if backend is not None:
                return backend, USBBackendStatus(
                    pyusb_installed=True,
                    backend_available=True,
                    backend_name="libusb1",
                    library_path=resolved,
                    message=f"Loaded libusb1 backend from {resolved}.",
                )
            found_but_failed.append(resolved)

    hint = (
        "On Windows 10/11, place libusb-1.0.dll next to asfe.exe (or install the WinUSB driver via Zadig for vendor-specific devices)."
        if sys.platform == "win32"
        else "Install libusb (e.g. `pkg install libusb` or `apt install libusb-1.0-0`) and ensure /dev/bus/usb access."
    )
    if found_but_failed:
        return None, USBBackendStatus(
            pyusb_installed=True,
            backend_available=False,
            backend_name="libusb1 (init failed)",
            library_path=found_but_failed[0],
            message=(
                f"Found libusb library at {found_but_failed[0]}, but libusb_init() failed "
                f"(typically OS/sandbox USB permission restriction on /dev/bus/usb or /sys/bus/usb/devices). {hint}"
            ),
        )
    return None, USBBackendStatus(
        pyusb_installed=True,
        backend_available=False,
        backend_name="none",
        message=f"No usable libusb1 backend was found. {hint}",
    )


def _safe_read_string_descriptor(
    raw_dev: Any, index: int, warnings: list[str], label: str
) -> str | None:
    if not index:
        return None
    # Support both real PyUSB devices and lightweight test doubles.
    try:
        if hasattr(raw_dev, label) and isinstance(getattr(raw_dev, label), str):
            return getattr(raw_dev, label)
        if PYUSB_AVAILABLE and hasattr(raw_dev, "ctrl_transfer"):
            value = usb.util.get_string(raw_dev, index)
            return value.strip() if value else None
    except Exception as exc:
        err_no = getattr(exc, "errno", None)
        if err_no in (errno.EACCES, errno.EPERM):
            warnings.append(f"Permission denied reading USB {label} string descriptor.")
        elif err_no in (errno.ENODEV, errno.ENOENT):
            warnings.append(f"Device disconnected while reading {label} string descriptor.")
        else:
            warnings.append(f"Unable to read {label} descriptor: {exc}")
    return None


def _parse_endpoint(ep: Any) -> USBEndpointInfo:
    address = int(getattr(ep, "bEndpointAddress", 0))
    attrs = int(getattr(ep, "bmAttributes", 0))
    max_packet = int(getattr(ep, "wMaxPacketSize", 0))
    direction = "IN" if (address & 0x80) else "OUT"
    transfer_type = ENDPOINT_TRANSFER_TYPES.get(attrs & 0x03, "Unknown")
    return USBEndpointInfo(
        address=address,
        address_hex=f"0x{address:02X}",
        direction=direction,
        transfer_type=transfer_type,
        max_packet_size=max_packet,
    )


def parse_usb_device(raw_dev: Any, is_simulated: bool = False) -> USBDeviceInfo:
    """Convert a PyUSB Device (or compatible simulated object) into USBDeviceInfo."""
    warnings: list[str] = []
    vid = int(getattr(raw_dev, "idVendor"))
    pid = int(getattr(raw_dev, "idProduct"))
    bus = getattr(raw_dev, "bus", None)
    address = getattr(raw_dev, "address", None)
    port_numbers_raw = getattr(raw_dev, "port_numbers", None)
    port_numbers = list(port_numbers_raw) if port_numbers_raw else []
    dev_class = int(getattr(raw_dev, "bDeviceClass", 0) or 0)
    dev_subclass = int(getattr(raw_dev, "bDeviceSubClass", 0) or 0)
    dev_protocol = int(getattr(raw_dev, "bDeviceProtocol", 0) or 0)
    bcd_device = _bcd_to_version(getattr(raw_dev, "bcdDevice", None))
    usb_version = _bcd_to_version(getattr(raw_dev, "bcdUSB", None))

    # Read optional string descriptors safely without crashing enumeration.
    manufacturer = _safe_read_string_descriptor(
        raw_dev, int(getattr(raw_dev, "iManufacturer", 0) or 0), warnings, "manufacturer"
    )
    if manufacturer is None and isinstance(getattr(raw_dev, "manufacturer", None), str):
        manufacturer = getattr(raw_dev, "manufacturer")

    product = _safe_read_string_descriptor(
        raw_dev, int(getattr(raw_dev, "iProduct", 0) or 0), warnings, "product"
    )
    if product is None and isinstance(getattr(raw_dev, "product", None), str):
        product = getattr(raw_dev, "product")

    serial_number = _safe_read_string_descriptor(
        raw_dev, int(getattr(raw_dev, "iSerialNumber", 0) or 0), warnings, "serial_number"
    )
    if serial_number is None and isinstance(getattr(raw_dev, "serial_number", None), str):
        serial_number = getattr(raw_dev, "serial_number")

    interfaces: list[USBInterfaceInfo] = []
    try:
        configs = list(raw_dev)
    except Exception as exc:
        configs = []
        warnings.append(f"Unable to read USB configuration descriptors: {exc}")

    for cfg in configs:
        try:
            raw_ifaces = list(cfg)
        except Exception as exc:
            warnings.append(f"Unable to iterate USB interfaces: {exc}")
            continue
        for iface in raw_ifaces:
            iface_class = int(getattr(iface, "bInterfaceClass", 0) or 0)
            iface_desc: str | None = None
            idx_iface = int(getattr(iface, "iInterface", 0) or 0)
            if idx_iface:
                iface_desc = _safe_read_string_descriptor(raw_dev, idx_iface, warnings, "interface")
            elif isinstance(getattr(iface, "description", None), str):
                iface_desc = getattr(iface, "description")

            endpoints: list[USBEndpointInfo] = []
            try:
                for ep in list(iface):
                    endpoints.append(_parse_endpoint(ep))
            except Exception as exc:
                warnings.append(f"Unable to read endpoints for interface: {exc}")

            interfaces.append(
                USBInterfaceInfo(
                    interface_number=int(getattr(iface, "bInterfaceNumber", 0) or 0),
                    alternate_setting=int(getattr(iface, "bAlternateSetting", 0) or 0),
                    interface_class=iface_class,
                    interface_class_hex=f"0x{iface_class:02X}",
                    interface_class_name=_class_name(iface_class),
                    interface_subclass=int(getattr(iface, "bInterfaceSubClass", 0) or 0),
                    interface_protocol=int(getattr(iface, "bInterfaceProtocol", 0) or 0),
                    description=iface_desc,
                    endpoints=endpoints,
                )
            )

    now = datetime.now(timezone.utc)
    detected_mode = infer_device_mode(dev_class, interfaces)
    device_key = build_device_key(vid, pid, bus=bus, address=address, serial_number=serial_number)

    return USBDeviceInfo(
        device_key=device_key,
        vendor_id=vid,
        product_id=pid,
        vendor_id_hex=f"0x{vid:04X}",
        product_id_hex=f"0x{pid:04X}",
        bus=bus,
        address=address,
        port_numbers=port_numbers,
        bcd_device=bcd_device,
        usb_version=usb_version,
        manufacturer=manufacturer,
        product=product,
        serial_number=serial_number,
        device_class=dev_class,
        device_class_hex=f"0x{dev_class:02X}",
        device_class_name=_class_name(dev_class),
        device_subclass=dev_subclass,
        device_protocol=dev_protocol,
        interfaces=interfaces,
        connection_status=ConnectionStatus.CONNECTED,
        detected_mode=detected_mode,
        descriptor_warnings=warnings,
        first_seen=now,
        last_seen=now,
        is_simulated=is_simulated,
    )


class USBManager:
    """Manages real USB device enumeration, change tracking, and backend diagnostics."""

    def __init__(
        self,
        backend: Any | None = None,
        libusb_path: str | None = None,
        device_finder: Callable[..., Any] | None = None,
    ) -> None:
        self._logger = get_logger("usb_manager")
        self._explicit_backend = backend
        self._libusb_path = libusb_path
        self._device_finder = device_finder
        self._known_devices: dict[str, USBDeviceInfo] = {}
        self._last_error: str | None = None
        self._last_scan_time: datetime | None = None
        self._backend_status: USBBackendStatus | None = None

    @property
    def last_error(self) -> str | None:
        return self._last_error

    @property
    def last_scan_time(self) -> datetime | None:
        return self._last_scan_time

    def get_backend_status(self, refresh: bool = False) -> USBBackendStatus:
        """Inspect and report PyUSB/libusb backend readiness."""
        if self._explicit_backend is not None:
            return USBBackendStatus(
                pyusb_installed=True,
                backend_available=True,
                backend_name=type(self._explicit_backend).__name__,
                message="Using injected USB backend.",
            )
        if self._device_finder is not None:
            return USBBackendStatus(
                pyusb_installed=True,
                backend_available=True,
                backend_name="custom_finder",
                message="Using injected device finder.",
            )
        if self._backend_status is None or refresh:
            _, status = _resolve_libusb_backend(self._libusb_path)
            self._backend_status = status
        return self._backend_status

    def _enumerate_raw_devices(self) -> list[Any]:
        if self._device_finder is not None:
            return list(self._device_finder(find_all=True) or [])

        if not PYUSB_AVAILABLE:
            raise USBBackendMissingError(
                "PyUSB is not installed. Install dependencies with `pip install -r requirements.txt`."
            )

        assert usb is not None
        backend = self._explicit_backend
        if backend is None:
            backend, status = _resolve_libusb_backend(self._libusb_path)
            self._backend_status = status
            if backend is None:
                raise USBBackendMissingError(status.message)

        try:
            devices = usb.core.find(find_all=True, backend=backend)
            return list(devices or [])
        except Exception as exc:
            err_no = getattr(exc, "errno", None)
            msg = str(exc)
            if err_no in (errno.EACCES, errno.EPERM) or "access denied" in msg.lower() or "permission" in msg.lower():
                raise USBPermissionError(
                    "USB permission denied while enumerating devices. "
                    "On Windows, ensure WinUSB/libusb driver access. "
                    "On Linux, configure udev rules or run with appropriate USB permissions."
                ) from exc
            if "no backend available" in msg.lower():
                raise USBBackendMissingError(
                    "No libusb backend available for PyUSB. Ensure libusb-1.0 is installed."
                ) from exc
            raise USBError(f"USB enumeration failed: {exc}") from exc

    def scan(self, raise_on_error: bool = False) -> list[USBDeviceInfo]:
        """Enumerate currently connected USB devices and update tracked state."""
        devices, _ = self.scan_with_diff(raise_on_error=raise_on_error)
        return devices

    def scan_with_diff(
        self, raise_on_error: bool = False
    ) -> tuple[list[USBDeviceInfo], USBScanDiff]:
        """Enumerate devices and report connect/disconnect transitions since previous scan."""
        now = datetime.now(timezone.utc)
        self._last_scan_time = now
        self._last_error = None

        try:
            raw_devices = self._enumerate_raw_devices()
        except USBError as exc:
            self._last_error = str(exc)
            self._logger.error(str(exc))
            if raise_on_error:
                raise
            return [], USBScanDiff()

        current_map: dict[str, USBDeviceInfo] = {}
        for raw_dev in raw_devices:
            try:
                is_sim = bool(getattr(raw_dev, "is_simulated", False))
                info = parse_usb_device(raw_dev, is_simulated=is_sim)
            except Exception as exc:
                self._logger.warning("Failed to parse USB device descriptor: %s", exc)
                continue

            prev = self._known_devices.get(info.device_key)
            if prev is not None:
                info.first_seen = prev.first_seen
            info.last_seen = now
            info.connection_status = ConnectionStatus.CONNECTED
            current_map[info.device_key] = info

        prev_keys = set(self._known_devices.keys())
        curr_keys = set(current_map.keys())

        connected = [current_map[k] for k in sorted(curr_keys - prev_keys)]
        retained = [current_map[k] for k in sorted(curr_keys & prev_keys)]
        disconnected: list[USBDeviceInfo] = []
        for k in sorted(prev_keys - curr_keys):
            old = self._known_devices[k].model_copy(
                update={"connection_status": ConnectionStatus.DISCONNECTED, "last_seen": now}
            )
            disconnected.append(old)

        for dev in connected:
            self._logger.info(
                "USB device connected: %s (%s:%s, mode=%s)",
                dev.display_name,
                dev.vendor_id_hex,
                dev.product_id_hex,
                dev.detected_mode.value,
            )
        for dev in disconnected:
            self._logger.info(
                "USB device disconnected: %s (%s:%s)",
                dev.display_name,
                dev.vendor_id_hex,
                dev.product_id_hex,
            )

        self._known_devices = current_map
        ordered = sorted(current_map.values(), key=lambda d: (d.vendor_id, d.product_id, d.device_key))
        return ordered, USBScanDiff(
            connected=connected,
            disconnected=disconnected,
            retained=retained,
        )

    def get_connected_devices(self) -> list[USBDeviceInfo]:
        return list(self._known_devices.values())

    def get_device(self, device_key: str) -> USBDeviceInfo | None:
        return self._known_devices.get(device_key)
