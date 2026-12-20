"""Safe firmware backup creation, SHA-256 verification, duplicate detection, and reporting."""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.firmware_analyzer import compute_hashes
from app.core.logger import get_logger
from app.core.paths import get_backups_dir
from app.models.firmware import BackupRecord, BackupVerificationResult


def _sanitize_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip()).strip("._")
    return cleaned or "unknown_device"


class BackupManager:
    """Manages immutable, verified firmware backups organized by device and timestamp.

    Safety guarantees:
    - Never silently overwrites an existing backup directory or binary.
    - Copies raw firmware bytes without modification.
    - Writes metadata.json and sha256.txt alongside the firmware image.
    - Verifies SHA-256 after saving before returning success.
    """

    def __init__(self, backup_root: Path | None = None) -> None:
        self._logger = get_logger("backup_manager")
        self.backup_root = Path(backup_root) if backup_root else get_backups_dir()
        self.backup_root.mkdir(parents=True, exist_ok=True)

    def _allocate_backup_dir(self, device_name: str, timestamp: datetime) -> tuple[str, Path]:
        safe_device = _sanitize_name(device_name)
        device_dir = self.backup_root / safe_device
        device_dir.mkdir(parents=True, exist_ok=True)

        base_id = timestamp.strftime("%Y%m%d_%H%M%S")
        candidate_id = f"{safe_device}_{base_id}"
        candidate_dir = device_dir / base_id
        suffix = 1
        while candidate_dir.exists():
            candidate_id = f"{safe_device}_{base_id}_{suffix:02d}"
            candidate_dir = device_dir / f"{base_id}_{suffix:02d}"
            suffix += 1
        return candidate_id, candidate_dir

    def find_duplicates_by_sha256(self, sha256: str) -> list[BackupRecord]:
        target = sha256.lower()
        return [b for b in self.list_backups() if b.sha256.lower() == target]

    def create_backup_from_file(
        self,
        source_file: str | Path,
        device_name: str,
        *,
        chipset_id: str | None = None,
        chipset_name: str | None = None,
        vendor_id_hex: str | None = None,
        product_id_hex: str | None = None,
        source_type: str = "file_import",
        notes: str = "",
        extra: dict[str, Any] | None = None,
        allow_duplicate: bool = True,
        firmware_filename: str = "firmware_backup.bin",
    ) -> BackupRecord:
        """Store a verified copy of an existing firmware file without altering it."""
        src = Path(source_file).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Source firmware file not found: {src}")

        src_md5, src_sha256, src_size = compute_hashes(src)
        existing_dups = self.find_duplicates_by_sha256(src_sha256)
        duplicate_of = existing_dups[0].backup_id if existing_dups else None
        if duplicate_of and not allow_duplicate:
            raise FileExistsError(
                f"Duplicate backup already exists with identical SHA-256 ({duplicate_of})."
            )

        now = datetime.now(timezone.utc)
        backup_id, target_dir = self._allocate_backup_dir(device_name, now)
        target_dir.mkdir(parents=True, exist_ok=False)

        safe_fw_name = _sanitize_name(firmware_filename)
        dest_fw = target_dir / safe_fw_name
        if dest_fw.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {dest_fw}")

        # Copy unmodified raw bytes (preserving timestamps where supported).
        shutil.copy2(src, dest_fw)

        # Immediately re-hash the saved copy to verify integrity.
        dst_md5, dst_sha256, dst_size = compute_hashes(dest_fw)
        if dst_sha256 != src_sha256 or dst_size != src_size:
            raise IOError(
                f"Backup integrity verification failed immediately after save "
                f"(expected sha256={src_sha256}, got {dst_sha256})."
            )

        record = BackupRecord(
            backup_id=backup_id,
            device_name=device_name,
            backup_dir=str(target_dir),
            firmware_file=safe_fw_name,
            original_source_path=str(src),
            file_size_bytes=dst_size,
            sha256=dst_sha256,
            md5=dst_md5,
            verified=True,
            chipset_id=chipset_id,
            chipset_name=chipset_name,
            vendor_id_hex=vendor_id_hex,
            product_id_hex=product_id_hex,
            source_type=source_type,
            duplicate_of=duplicate_of,
            notes=notes,
            created_at=now,
            extra=extra or {},
        )

        metadata_path = target_dir / "metadata.json"
        sha_path = target_dir / "sha256.txt"
        metadata_path.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        sha_path.write_text(f"{dst_sha256}  {safe_fw_name}\n", encoding="utf-8")

        self._logger.info(
            "Created verified backup %s (%d bytes, sha256=%s...%s)",
            backup_id,
            dst_size,
            dst_sha256[:12],
            f", duplicate of {duplicate_of}" if duplicate_of else "",
        )
        return record

    def create_backup_from_bytes(
        self,
        data: bytes,
        device_name: str,
        *,
        chipset_id: str | None = None,
        chipset_name: str | None = None,
        vendor_id_hex: str | None = None,
        product_id_hex: str | None = None,
        source_type: str = "device_acquisition",
        notes: str = "",
        extra: dict[str, Any] | None = None,
        firmware_filename: str = "firmware_backup.bin",
    ) -> BackupRecord:
        """Write raw acquired bytes safely to a new backup folder and verify SHA-256."""
        import hashlib

        if not data:
            raise ValueError("Refusing to save an empty (0-byte) firmware backup.")

        expected_sha = hashlib.sha256(data).hexdigest()
        expected_md5 = hashlib.md5(data).hexdigest()
        expected_size = len(data)
        existing_dups = self.find_duplicates_by_sha256(expected_sha)
        duplicate_of = existing_dups[0].backup_id if existing_dups else None

        now = datetime.now(timezone.utc)
        backup_id, target_dir = self._allocate_backup_dir(device_name, now)
        target_dir.mkdir(parents=True, exist_ok=False)

        safe_fw_name = _sanitize_name(firmware_filename)
        dest_fw = target_dir / safe_fw_name
        if dest_fw.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {dest_fw}")

        dest_fw.write_bytes(data)
        actual_md5, actual_sha, actual_size = compute_hashes(dest_fw)
        if actual_sha != expected_sha or actual_size != expected_size:
            raise IOError(
                f"Backup verification failed after writing {dest_fw} "
                f"(expected {expected_sha}, got {actual_sha})."
            )

        record = BackupRecord(
            backup_id=backup_id,
            device_name=device_name,
            backup_dir=str(target_dir),
            firmware_file=safe_fw_name,
            original_source_path=None,
            file_size_bytes=actual_size,
            sha256=actual_sha,
            md5=expected_md5,
            verified=True,
            chipset_id=chipset_id,
            chipset_name=chipset_name,
            vendor_id_hex=vendor_id_hex,
            product_id_hex=product_id_hex,
            source_type=source_type,
            duplicate_of=duplicate_of,
            notes=notes,
            created_at=now,
            extra=extra or {},
        )
        (target_dir / "metadata.json").write_text(
            record.model_dump_json(indent=2), encoding="utf-8"
        )
        (target_dir / "sha256.txt").write_text(
            f"{actual_sha}  {safe_fw_name}\n", encoding="utf-8"
        )
        self._logger.info(
            "Saved verified acquisition backup %s (%d bytes, sha256=%s...)",
            backup_id,
            actual_size,
            actual_sha[:12],
        )
        return record

    def list_backups(self) -> list[BackupRecord]:
        """Discover and return all valid backup metadata records sorted newest first."""
        if not self.backup_root.exists():
            return []
        records: list[BackupRecord] = []
        for meta_path in self.backup_root.rglob("metadata.json"):
            try:
                raw = json.loads(meta_path.read_text(encoding="utf-8"))
                record = BackupRecord.model_validate(raw)
                records.append(record)
            except Exception as exc:
                self._logger.warning("Skipping unreadable backup metadata %s: %s", meta_path, exc)
        records.sort(key=lambda r: r.created_at, reverse=True)
        return records

    def verify_backup(self, backup_dir: str | Path) -> BackupVerificationResult:
        """Verify firmware file integrity against metadata.json and sha256.txt."""
        bdir = Path(backup_dir)
        meta_path = bdir / "metadata.json"
        sha_path = bdir / "sha256.txt"
        errors: list[str] = []

        meta_exists = meta_path.is_file()
        sha_exists = sha_path.is_file()
        if not meta_exists:
            errors.append("Missing metadata.json.")
        if not sha_exists:
            errors.append("Missing sha256.txt.")

        record: BackupRecord | None = None
        if meta_exists:
            try:
                record = BackupRecord.model_validate_json(meta_path.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"Corrupted metadata.json: {exc}")

        fw_path = bdir / record.firmware_file if record else bdir / "firmware_backup.bin"
        fw_exists = fw_path.is_file()
        if not fw_exists:
            errors.append(f"Missing firmware file: {fw_path.name}")

        expected_sha = record.sha256.lower() if record else None
        expected_size = record.file_size_bytes if record else None
        actual_sha: str | None = None
        actual_size: int | None = None

        if fw_exists:
            _, actual_sha, actual_size = compute_hashes(fw_path)
            if expected_sha and actual_sha != expected_sha:
                errors.append(
                    f"SHA-256 mismatch vs metadata.json (expected {expected_sha}, got {actual_sha})."
                )
            if expected_size is not None and actual_size != expected_size:
                errors.append(
                    f"File size mismatch (expected {expected_size} bytes, got {actual_size} bytes)."
                )

        if sha_exists and actual_sha:
            line = sha_path.read_text(encoding="utf-8").strip().splitlines()
            if line:
                recorded_sha = line[0].split()[0].lower()
                if recorded_sha != actual_sha:
                    errors.append(
                        f"SHA-256 mismatch vs sha256.txt (expected {recorded_sha}, got {actual_sha})."
                    )
            else:
                errors.append("sha256.txt is empty.")

        return BackupVerificationResult(
            backup_dir=str(bdir),
            backup_id=record.backup_id if record else None,
            ok=len(errors) == 0,
            firmware_exists=fw_exists,
            metadata_exists=meta_exists,
            sha256_file_exists=sha_exists,
            expected_sha256=expected_sha,
            actual_sha256=actual_sha,
            expected_size=expected_size,
            actual_size=actual_size,
            errors=errors,
        )

    def find_all_duplicates(self) -> dict[str, list[BackupRecord]]:
        """Group backups sharing identical SHA-256 hashes (only groups with >1 entry)."""
        grouped: dict[str, list[BackupRecord]] = {}
        for rec in self.list_backups():
            grouped.setdefault(rec.sha256.lower(), []).append(rec)
        return {h: recs for h, recs in grouped.items() if len(recs) > 1}

    def export_report(self, output_path: str | Path, fmt: str = "markdown") -> Path:
        """Export a summary report of all backups as Markdown or JSON."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        backups = self.list_backups()
        duplicates = self.find_all_duplicates()

        if fmt.lower() == "json":
            payload = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "backup_root": str(self.backup_root),
                "total_backups": len(backups),
                "duplicate_groups": {h: [r.backup_id for r in recs] for h, recs in duplicates.items()},
                "backups": [r.model_dump(mode="json") for r in backups],
            }
            out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            return out

        lines = [
            "# ASFE Backup Report",
            "",
            f"- **Generated:** {datetime.now(timezone.utc).isoformat()}",
            f"- **Backup Root:** `{self.backup_root}`",
            f"- **Total Backups:** {len(backups)}",
            f"- **Duplicate Hash Groups:** {len(duplicates)}",
            "",
        ]
        if backups:
            lines.append("| Backup ID | Device | Size (bytes) | SHA-256 | Source | Duplicate Of |")
            lines.append("| :--- | :--- | ---: | :--- | :--- | :--- |")
            for rec in backups:
                lines.append(
                    f"| `{rec.backup_id}` | {rec.device_name} | {rec.file_size_bytes:,} | "
                    f"`{rec.sha256[:16]}...` | `{rec.source_type}` | {rec.duplicate_of or '-'} |"
                )
        else:
            lines.append("_No backups stored yet._")

        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return out
