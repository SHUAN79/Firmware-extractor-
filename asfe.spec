# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building AS Firmware Extractor (Windows 10/11)."""

from pathlib import Path

block_cipher = None
project_root = Path(SPECPATH)

datas = [
    (str(project_root / "database" / "chipset_database.json"), "database"),
    (str(project_root / "database" / "usb_database.json"), "database"),
]

# Optionally bundle libusb-1.0.dll if placed in drivers/ or project root before building.
binaries = []
for candidate in (
    project_root / "libusb-1.0.dll",
    project_root / "drivers" / "libusb-1.0.dll",
):
    if candidate.is_file():
        binaries.append((str(candidate), "."))
        break

hiddenimports = [
    "usb",
    "usb.core",
    "usb.util",
    "usb.backend.libusb1",
    "pydantic",
    "construct",
    "typer",
    "rich",
]

a = Analysis(
    [str(project_root / "app" / "main.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="ASFE",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
)
