# AS Firmware Extractor (ASFE)

**AS Firmware Extractor (ASFE)** is a read-only USB device inspection, firmware binary analysis, and verified backup utility targeting Actions Semiconductor and Smartlink-based devices on **Windows 10/11** (with cross-platform core and CLI support).

> **Safety & Integrity Policy**
>
> - Strictly **read-only**: ASFE never writes, erases, unlocks, or modifies device flash memory.
> - **No fabricated specs**: Unknown chipsets, USB opcodes, memory addresses, and partition layouts are never invented or assumed.
> - **No undocumented commands**: Production protocol adapters never transmit undocumented USB commands to physical hardware.
> - **Honest extraction status**: When no verified read-only protocol is available, ASFE reports:
>   `"Firmware extraction is not currently supported for this device."`
> - **Mass storage is not firmware**: Copying user-accessible files from a USB Mass Storage interface is never treated as extracting internal device firmware.

---

## Architecture

```text
AS-Firmware-Extractor/
  app/
    main.py                 # PySide6 desktop GUI entrypoint
    cli.py                  # Typer + Rich CLI (`asfe`)
    core/
      paths.py              # Dynamic source / PyInstaller path resolution
      logger.py             # Rotating file logger + live in-memory ring buffer
      usb_manager.py        # Real PyUSB/libusb enumeration & hotplug diffing
      device_identifier.py  # Modular identification engine (separate identity layers)
      firmware_analyzer.py  # Hashing, entropy, hex/ASCII dump, Construct headers, compare
      backup_manager.py     # Immutable backup storage, SHA-256 verification, duplicate check
      protocol_manager.py   # Read-only acquisition orchestrator (progress/cancel/verify)
    protocols/
      base.py               # BaseProtocolAdapter abstract contract
      actions/adapter.py    # Actions Semiconductor adapter (passive / unverified spec)
      smartlink/adapter.py  # Smartlink adapter (passive / unverified spec)
    gui/
      theme.py              # Dark charcoal, deep navy, electric blue QSS theme
      window.py             # Main window (7-section sidebar, auto-refresh timer)
      dashboard.py          # Dashboard panel
      device_panel.py       # Connected Devices + manual chipset override
      firmware_panel.py     # Firmware Analyzer + Hex viewer + Compare
      backup_panel.py       # Backup Manager panel
      database_panel.py     # Chipset & USB Database viewer
      logs_panel.py         # Live Logs panel
      settings_panel.py     # Settings & libusb backend diagnostics
    models/
      device.py             # Pydantic models for USB & identification records
      firmware.py           # Pydantic models for analysis, diffs, acquisitions & backups
  database/
    chipset_database.json   # Chipset research targets (ATJ2157, ATJ2158, SL6801, families)
    usb_database.json       # Verified USB-IF vendor IDs & USB class mode hints
  backups/                  # Stored backups (organized by device and timestamp)
  logs/                     # Rotating diagnostic logs (`asfe.log`)
  tests/                    # Unit & integration tests + simulated USB fixtures
  asfe.spec                 # PyInstaller spec for Windows 10/11 packaging
  build_windows.bat         # Automated Windows build script
  pyproject.toml
  requirements.txt
```

---

## Installation (Windows 10/11)

Requires **Python 3.12+**.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

### USB Backend (`libusb`) on Windows

1. Download the Windows release of `libusb-1.0.dll` (matching your Python architecture, typically `MS64\dll\libusb-1.0.dll`).
2. Place `libusb-1.0.dll` either in the project root, in `drivers\libusb-1.0.dll`, or next to `dist\ASFE.exe`.
   You may also point to it via the `ASFE_LIBUSB_PATH` environment variable.
3. For devices exposing vendor-specific (`0xFF`) or bootloader interfaces where Windows has no libusb-compatible driver bound, install **WinUSB** using [Zadig](https://zadig.akeo.ie/) *only if you intend to inspect that interface with libusb*. Avoid replacing the standard Mass Storage driver unless you understand the side effects.

---

## Command-Line Usage (`asfe`)

```bash
asfe scan
asfe scan --json
asfe info
asfe info 10D6:1000
asfe analyze firmware.bin
asfe analyze firmware.bin --output analysis_report.md
asfe hash firmware.bin
asfe compare first.bin second.bin
asfe backups list
asfe backups add firmware.bin --device YP3_C2
asfe backups verify backups/YP3_C2/<timestamp>
asfe report --output asfe_report.md --format markdown
asfe extract 10D6:1000
```

You can also invoke the CLI directly as `python -m app.cli ...`.

---

## Desktop GUI Usage

```bash
python -m app.main
# or, after `pip install -e .`:
asfe-gui
```

Navigation sections:
1. **Dashboard** — connected devices count, chipset/mode/extraction status, recent backups, live events.
2. **Connected Devices** — complete USB descriptors, endpoints, separate USB vendor/manufacturer/chipset identities, confidence indicator, evidence trail, manual chipset override, and read-only capability check.
3. **Firmware Analyzer** — open BIN/IMG/FW files, MD5/SHA-256, Shannon entropy, heuristic signatures, Construct candidate header inspection, hex/ASCII slice viewer, two-file comparison, save to backups, export report.
4. **Backup Manager** — list backups, import binary files, verify SHA-256 integrity, detect duplicate hashes, export Markdown/JSON reports.
5. **Chipset Database** — search `chipset_database.json` and inspect `usb_database.json` vendor and class tables.
6. **Logs** — filterable live log view + export.
7. **Settings** — polling interval, backup directory path, and `libusb` backend diagnostics.

---

## Protocol Adapter Policy

| Adapter | Status | Read-Only | Notes |
| :--- | :--- | :---: | :--- |
| `actions` (`app/protocols/actions/adapter.py`) | Unimplemented (awaiting verified spec) | Yes | Reports unsupported; never sends undocumented USB commands. |
| `smartlink` (`app/protocols/smartlink/adapter.py`) | Unimplemented (awaiting verified spec) | Yes | Reports unsupported; never sends undocumented USB commands. |

To add a verified read-only protocol later, subclass `BaseProtocolAdapter`, document the exact verified specification, set `is_verified_read_only = True`, register it with `ProtocolManager`, and add unit tests before testing on hardware.

---

## Testing & Windows Packaging

Run the test suite (uses simulated USB fixtures — no physical hardware required):

```bash
pytest -v
```

Build `dist\ASFE.exe` on Windows 10/11:

```bat
build_windows.bat
```
