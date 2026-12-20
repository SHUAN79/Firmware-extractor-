"""Unit tests for BackupManager: no overwrite, SHA-256 verification, corruption & duplicate detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.backup_manager import BackupManager


def test_create_verify_and_no_silent_overwrite(tmp_path: Path, sample_firmware_file: Path):
    mgr = BackupManager(backup_root=tmp_path / "backups")
    rec1 = mgr.create_backup_from_file(sample_firmware_file, device_name="YP3 C2")
    assert rec1.verified is True
    assert Path(rec1.backup_dir).is_dir()
    assert (Path(rec1.backup_dir) / "metadata.json").is_file()
    assert (Path(rec1.backup_dir) / "sha256.txt").is_file()

    verify1 = mgr.verify_backup(rec1.backup_dir)
    assert verify1.ok is True
    assert verify1.errors == []

    # Second backup must NOT overwrite first backup; it allocates a new dir and flags duplicate.
    rec2 = mgr.create_backup_from_file(sample_firmware_file, device_name="YP3 C2")
    assert rec2.backup_dir != rec1.backup_dir
    assert rec2.duplicate_of == rec1.backup_id

    dups = mgr.find_all_duplicates()
    assert len(dups) == 1
    assert len(next(iter(dups.values()))) == 2


def test_disallow_duplicate_raises(tmp_path: Path, sample_firmware_file: Path):
    mgr = BackupManager(backup_root=tmp_path / "backups")
    mgr.create_backup_from_file(sample_firmware_file, device_name="DeviceA")
    with pytest.raises(FileExistsError):
        mgr.create_backup_from_file(
            sample_firmware_file, device_name="DeviceA", allow_duplicate=False
        )


def test_detects_corrupted_backup(tmp_path: Path, sample_firmware_file: Path):
    mgr = BackupManager(backup_root=tmp_path / "backups")
    rec = mgr.create_backup_from_file(sample_firmware_file, device_name="PlayerX")
    fw = Path(rec.backup_dir) / rec.firmware_file
    raw = bytearray(fw.read_bytes())
    raw[0] ^= 0xFF
    fw.write_bytes(bytes(raw))

    res = mgr.verify_backup(rec.backup_dir)
    assert res.ok is False
    assert any("SHA-256 mismatch" in e for e in res.errors)


def test_export_report_markdown_and_json(tmp_path: Path, sample_firmware_file: Path):
    mgr = BackupManager(backup_root=tmp_path / "backups")
    mgr.create_backup_from_file(sample_firmware_file, device_name="ReportTest")

    md_path = mgr.export_report(tmp_path / "report.md", fmt="markdown")
    json_path = mgr.export_report(tmp_path / "report.json", fmt="json")
    assert "ASFE Backup Report" in md_path.read_text(encoding="utf-8")
    assert "ReportTest" in json_path.read_text(encoding="utf-8")
