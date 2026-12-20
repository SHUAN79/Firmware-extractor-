"""Structured Pydantic models for firmware analysis, comparisons, and backups."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class FirmwareSignatureMatch(BaseModel):
    """Detected magic bytes or heuristic marker (not a confirmed partition)."""

    name: str
    offset: int
    offset_hex: str
    matched_hex: str
    category: str  # "container_magic" | "filesystem_boot_sector" | "heuristic_marker"
    confirmed_layout: bool = False
    description: str = ""


class HeaderCandidate(BaseModel):
    """Candidate header fields parsed via Construct — strictly unconfirmed unless spec-verified."""

    parser_name: str
    offset: int = 0
    fields: dict[str, Any] = Field(default_factory=dict)
    status: str = "candidate_unconfirmed"
    notes: str = ""


class FirmwareAnomaly(BaseModel):
    """Warning about suspicious, truncated, erased, or anomalous binary content."""

    code: str
    severity: str  # "info" | "warning" | "error"
    message: str


class FirmwareAnalysis(BaseModel):
    """Complete read-only analysis report for a firmware binary file."""

    file_path: str
    file_name: str
    file_size_bytes: int
    md5: str
    sha256: str
    shannon_entropy: float
    null_byte_ratio: float
    ff_byte_ratio: float
    signatures: list[FirmwareSignatureMatch] = Field(default_factory=list)
    candidate_headers: list[HeaderCandidate] = Field(default_factory=list)
    anomalies: list[FirmwareAnomaly] = Field(default_factory=list)
    hex_preview: str = ""
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    disclaimer: str = (
        "Unknown binary structures and heuristic markers are NOT confirmed firmware partitions."
    )


class DiffRegion(BaseModel):
    """Contiguous differing byte range between two binary files."""

    start_offset: int
    end_offset: int
    length: int
    start_hex: str
    end_hex: str
    first_sample_hex: str
    second_sample_hex: str


class BinaryComparison(BaseModel):
    """Detailed byte- and chunk-level comparison between two firmware binaries."""

    first_path: str
    second_path: str
    first_size: int
    second_size: int
    size_delta: int
    first_sha256: str
    second_sha256: str
    identical: bool
    bytes_compared: int
    differing_bytes: int
    similarity_percent: float
    chunk_size: int
    differing_chunks: int
    total_chunks: int
    diff_regions: list[DiffRegion] = Field(default_factory=list)
    truncated_region_count: int = 0
    compared_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AcquisitionMetadata(BaseModel):
    """Metadata saved alongside any read-only firmware acquisition."""

    device_key: str
    device_label: str
    vendor_id_hex: str
    product_id_hex: str
    chipset_id: str | None = None
    chipset_name: str | None = None
    protocol_adapter: str
    protocol_name: str
    protocol_verified: bool
    bytes_acquired: int
    expected_bytes: int | None = None
    sha256: str
    md5: str
    started_at: datetime
    completed_at: datetime
    verified: bool
    is_simulated: bool = False
    notes: str = ""


class BackupRecord(BaseModel):
    """Metadata record stored in backups/<device>/.../metadata.json."""

    backup_id: str
    device_name: str
    backup_dir: str
    firmware_file: str
    original_source_path: str | None = None
    file_size_bytes: int
    sha256: str
    md5: str
    verified: bool
    chipset_id: str | None = None
    chipset_name: str | None = None
    vendor_id_hex: str | None = None
    product_id_hex: str | None = None
    source_type: str = "file_import"  # "file_import" | "device_acquisition" | "simulated_acquisition"
    duplicate_of: str | None = None
    notes: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    extra: dict[str, Any] = Field(default_factory=dict)


class BackupVerificationResult(BaseModel):
    """Result of verifying a stored backup directory against metadata.json & sha256.txt."""

    backup_dir: str
    backup_id: str | None = None
    ok: bool
    firmware_exists: bool
    metadata_exists: bool
    sha256_file_exists: bool
    expected_sha256: str | None = None
    actual_sha256: str | None = None
    expected_size: int | None = None
    actual_size: int | None = None
    errors: list[str] = Field(default_factory=list)
