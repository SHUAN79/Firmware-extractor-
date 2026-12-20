"""Unit tests for FirmwareAnalyzer hashing, entropy, hex dump, signatures, anomalies, and compare."""

from __future__ import annotations

import hashlib
from pathlib import Path

from app.core.firmware_analyzer import FirmwareAnalyzer, compute_hashes, format_hex_dump


def test_compute_hashes_matches_hashlib(sample_firmware_file: Path):
    data = sample_firmware_file.read_bytes()
    md5_hex, sha256_hex, size = compute_hashes(sample_firmware_file)
    assert size == len(data)
    assert md5_hex == hashlib.md5(data).hexdigest()
    assert sha256_hex == hashlib.sha256(data).hexdigest()


def test_analyze_detects_signatures_and_candidate_headers(sample_firmware_file: Path):
    analyzer = FirmwareAnalyzer()
    report = analyzer.analyze(sample_firmware_file)

    assert report.file_size_bytes == 1024
    assert 0.0 < report.shannon_entropy <= 8.0
    names = {s.name for s in report.signatures}
    assert "U-Boot uImage" in names
    assert "Boot Sector Signature (0x55AA)" in names
    assert "Actions 'AFI' Marker (heuristic)" in names
    assert all(s.confirmed_layout is False for s in report.signatures)

    parser_names = {h.parser_name for h in report.candidate_headers}
    assert "generic_first_16_bytes_le" in parser_names
    assert "uimage_legacy_header_be" in parser_names
    assert "27 05 19 56" in report.hex_preview

    md = analyzer.render_markdown_report(report)
    assert "# Firmware Analysis Report" in md
    assert report.sha256 in md


def test_analyze_detects_empty_and_erased_files(tmp_path: Path):
    analyzer = FirmwareAnalyzer()
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    rep_empty = analyzer.analyze(empty)
    assert any(a.code == "EMPTY_FILE" for a in rep_empty.anomalies)

    erased = tmp_path / "erased.bin"
    erased.write_bytes(b"\xff" * 1024)
    rep_erased = analyzer.analyze(erased)
    assert any(a.code == "ALL_FF_CONTENT" for a in rep_erased.anomalies)


def test_compare_identical_and_different_binaries(tmp_path: Path):
    analyzer = FirmwareAnalyzer()
    a = tmp_path / "a.bin"
    b = tmp_path / "b.bin"
    c = tmp_path / "c.bin"
    a.write_bytes(b"\x00" * 128 + b"HELLO" + b"\x00" * 128)
    b.write_bytes(b"\x00" * 128 + b"HELLO" + b"\x00" * 128)
    c.write_bytes(b"\x00" * 128 + b"WORLD" + b"\x00" * 130)

    same = analyzer.compare(a, b)
    assert same.identical is True
    assert same.differing_bytes == 0
    assert same.similarity_percent == 100.0

    diff = analyzer.compare(a, c)
    assert diff.identical is False
    assert diff.size_delta == 2
    assert diff.differing_bytes > 0
    assert len(diff.diff_regions) >= 1


def test_format_hex_dump():
    dump = format_hex_dump(b"ASFE\x00\x01\xff", base_offset=0x10)
    assert dump.startswith("00000010")
    assert "41 53 46 45" in dump
    assert "|ASFE...|" in dump
