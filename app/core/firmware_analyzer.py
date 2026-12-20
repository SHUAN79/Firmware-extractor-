"""Read-only firmware binary analysis, hashing, Construct header probing, and comparison."""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from pathlib import Path
from typing import Any

from construct import Bytes, Const, Int32ul, Int32ub, Struct, ConstructError

from app.core.logger import get_logger
from app.models.firmware import (
    BinaryComparison,
    DiffRegion,
    FirmwareAnalysis,
    FirmwareAnomaly,
    FirmwareSignatureMatch,
    HeaderCandidate,
)

# Known generic magic signatures (container/filesystem formats) and clearly marked
# heuristic ASCII markers. NONE of these assert confirmed vendor partition layouts.
_GENERIC_SIGNATURES: list[tuple[str, bytes, str, str]] = [
    ("ELF Binary", b"\x7fELF", "container_magic", "Standard ELF executable header magic."),
    ("GZIP Archive", b"\x1f\x8b\x08", "container_magic", "Standard gzip compressed stream header."),
    ("ZIP Archive", b"PK\x03\x04", "container_magic", "Standard ZIP local file header."),
    ("U-Boot uImage", b"\x27\x05\x19\x56", "container_magic", "Legacy U-Boot uImage magic."),
    ("SquashFS (LE)", b"hsqs", "container_magic", "SquashFS little-endian superblock magic."),
    ("SquashFS (BE)", b"sqsh", "container_magic", "SquashFS big-endian superblock magic."),
    ("LZMA/XZ Stream", b"\xfd7zXZ\x00", "container_magic", "XZ compressed stream magic."),
    ("Actions 'AFI' Marker (heuristic)", b"AFI ", "heuristic_marker", "ASCII marker occasionally observed in research samples; NOT a confirmed partition layout."),
    ("ASCII 'FWIMAGE' Marker (heuristic)", b"FWIMAGE", "heuristic_marker", "Unconfirmed ASCII marker."),
]

# Construct parsers strictly for candidate header inspection (labeled unconfirmed).
_GENERIC_HEADER_LE = Struct(
    "magic_bytes" / Bytes(4),
    "field_04_u32le" / Int32ul,
    "field_08_u32le" / Int32ul,
    "field_0c_u32le" / Int32ul,
)

_UIMAGE_HEADER_BE = Struct(
    "magic" / Const(b"\x27\x05\x19\x56"),
    "header_crc" / Int32ub,
    "timestamp" / Int32ub,
    "data_size" / Int32ub,
    "load_addr" / Int32ub,
    "entry_point" / Int32ub,
    "data_crc" / Int32ub,
)

_HASH_CHUNK_SIZE = 1024 * 1024  # 1 MiB


def compute_hashes(file_path: str | Path) -> tuple[str, str, int]:
    """Stream-calculate (md5_hex, sha256_hex, size_bytes) without loading whole file in RAM."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Firmware file not found: {path}")

    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_HASH_CHUNK_SIZE)
            if not chunk:
                break
            md5.update(chunk)
            sha256.update(chunk)
            total += len(chunk)
    return md5.hexdigest(), sha256.hexdigest(), total


def compute_bytes_hashes(data: bytes) -> tuple[str, str]:
    """Return (md5_hex, sha256_hex) for an in-memory buffer."""
    return hashlib.md5(data).hexdigest(), hashlib.sha256(data).hexdigest()


def format_hex_dump(
    data: bytes,
    base_offset: int = 0,
    bytes_per_line: int = 16,
    max_lines: int | None = None,
) -> str:
    """Format binary bytes as an offset + hexadecimal + ASCII dump."""
    if not data:
        return "(empty)"
    lines: list[str] = []
    limit = len(data)
    if max_lines is not None:
        limit = min(limit, max_lines * bytes_per_line)

    for rel in range(0, limit, bytes_per_line):
        chunk = data[rel : rel + bytes_per_line]
        hex_parts = [f"{b:02X}" for b in chunk]
        if bytes_per_line == 16:
            left = " ".join(hex_parts[:8])
            right = " ".join(hex_parts[8:])
            hex_col = f"{left:<23}  {right:<23}"
        else:
            hex_col = " ".join(hex_parts).ljust(bytes_per_line * 3 - 1)
        ascii_col = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        lines.append(f"{base_offset + rel:08X}  {hex_col}  |{ascii_col}|")
    return "\n".join(lines)


def calculate_entropy(data: bytes) -> float:
    """Compute Shannon entropy in bits per byte (range 0.0 to 8.0)."""
    if not data:
        return 0.0
    counts = Counter(data)
    total = len(data)
    entropy = 0.0
    for count in counts.values():
        p = count / total
        entropy -= p * math.log2(p)
    return round(entropy, 4)


def _scan_signatures(
    file_path: Path, max_scan_bytes: int = 8 * 1024 * 1024, max_matches: int = 64
) -> list[FirmwareSignatureMatch]:
    matches: list[FirmwareSignatureMatch] = []
    with file_path.open("rb") as fh:
        data = fh.read(max_scan_bytes)

    # Check standard 512-byte boot sector signature (0x55AA at 0x1FE).
    if len(data) >= 512 and data[510:512] == b"\x55\xaa":
        matches.append(
            FirmwareSignatureMatch(
                name="Boot Sector Signature (0x55AA)",
                offset=510,
                offset_hex="0x000001FE",
                matched_hex="55 AA",
                category="filesystem_boot_sector",
                confirmed_layout=False,
                description="Standard x86/MBR/FAT boot sector trailer at offset 0x1FE. Confirm filesystem headers before assuming FAT.",
            )
        )

    for name, magic, category, desc in _GENERIC_SIGNATURES:
        pos = 0
        while len(matches) < max_matches:
            idx = data.find(magic, pos)
            if idx == -1:
                break
            matches.append(
                FirmwareSignatureMatch(
                    name=name,
                    offset=idx,
                    offset_hex=f"0x{idx:08X}",
                    matched_hex=" ".join(f"{b:02X}" for b in magic),
                    category=category,
                    confirmed_layout=False,
                    description=desc,
                )
            )
            pos = idx + max(1, len(magic))
            if len(matches) >= max_matches:
                break

    matches.sort(key=lambda m: (m.offset, m.name))
    return matches


def _inspect_candidate_headers(head: bytes) -> list[HeaderCandidate]:
    candidates: list[HeaderCandidate] = []
    if len(head) >= 16:
        try:
            parsed = _GENERIC_HEADER_LE.parse(head[:16])
            magic_bytes = bytes(parsed.magic_bytes)
            magic_ascii = "".join(chr(b) if 32 <= b <= 126 else "." for b in magic_bytes)
            candidates.append(
                HeaderCandidate(
                    parser_name="generic_first_16_bytes_le",
                    offset=0,
                    fields={
                        "magic_hex": " ".join(f"{b:02X}" for b in magic_bytes),
                        "magic_ascii": magic_ascii,
                        "word_0x04_u32le": f"0x{parsed.field_04_u32le:08X}",
                        "word_0x08_u32le": f"0x{parsed.field_08_u32le:08X}",
                        "word_0x0C_u32le": f"0x{parsed.field_0c_u32le:08X}",
                    },
                    status="candidate_unconfirmed",
                    notes="Raw little-endian inspection of offset 0x00–0x0F. Do NOT assume these words are lengths or addresses without verified chipset documentation.",
                )
            )
        except ConstructError:
            pass

    if len(head) >= 28:
        try:
            uimg = _UIMAGE_HEADER_BE.parse(head[:28])
            candidates.append(
                HeaderCandidate(
                    parser_name="uimage_legacy_header_be",
                    offset=0,
                    fields={
                        "header_crc": f"0x{uimg.header_crc:08X}",
                        "timestamp": uimg.timestamp,
                        "data_size": uimg.data_size,
                        "load_addr": f"0x{uimg.load_addr:08X}",
                        "entry_point": f"0x{uimg.entry_point:08X}",
                        "data_crc": f"0x{uimg.data_crc:08X}",
                    },
                    status="known_container_magic",
                    notes="Matched standard U-Boot legacy uImage magic (0x27051956); CRC verification not yet performed.",
                )
            )
        except ConstructError:
            pass

    return candidates


def _detect_anomalies(
    file_size: int,
    entropy: float,
    null_ratio: float,
    ff_ratio: float,
    file_path: Path,
) -> list[FirmwareAnomaly]:
    anomalies: list[FirmwareAnomaly] = []
    if file_size == 0:
        anomalies.append(
            FirmwareAnomaly(
                code="EMPTY_FILE",
                severity="error",
                message="File is 0 bytes (empty or failed acquisition).",
            )
        )
        return anomalies

    if file_size < 512:
        anomalies.append(
            FirmwareAnomaly(
                code="SUSPICIOUSLY_SMALL",
                severity="warning",
                message=f"File is only {file_size} bytes; likely incomplete, a stub, or not a full firmware image.",
            )
        )

    if null_ratio >= 0.999:
        anomalies.append(
            FirmwareAnomaly(
                code="ALL_ZERO_CONTENT",
                severity="error",
                message="File is virtually all 0x00 bytes (blank buffer or failed read).",
            )
        )
    elif ff_ratio >= 0.999:
        anomalies.append(
            FirmwareAnomaly(
                code="ALL_FF_CONTENT",
                severity="error",
                message="File is virtually all 0xFF bytes (erased flash or unreadable memory).",
            )
        )
    elif null_ratio > 0.85 or ff_ratio > 0.85:
        dominant = "0x00" if null_ratio > ff_ratio else "0xFF"
        ratio = max(null_ratio, ff_ratio)
        anomalies.append(
            FirmwareAnomaly(
                code="HIGH_PADDING_RATIO",
                severity="info",
                message=f"{ratio * 100:.1f}% of sampled bytes are {dominant} (possible flash padding or sparse region).",
            )
        )

    if entropy < 1.0 and file_size >= 512:
        anomalies.append(
            FirmwareAnomaly(
                code="VERY_LOW_ENTROPY",
                severity="warning",
                message=f"Very low Shannon entropy ({entropy:.2f}/8.0); data may be mostly repetitive or blank.",
            )
        )
    elif entropy >= 7.85 and file_size >= 4096:
        anomalies.append(
            FirmwareAnomaly(
                code="HIGH_ENTROPY",
                severity="info",
                message=f"High Shannon entropy ({entropy:.2f}/8.0); content may be compressed, encrypted, or random.",
            )
        )

    if file_size % 512 != 0 and file_size >= 1024:
        anomalies.append(
            FirmwareAnomaly(
                code="UNALIGNED_SIZE",
                severity="info",
                message="File size is not a multiple of 512 bytes (may be a raw file, container, or truncated dump).",
            )
        )

    if file_path.suffix.lower() not in {".bin", ".img", ".fw", ".rom", ".afi", ".dat"}:
        anomalies.append(
            FirmwareAnomaly(
                code="UNUSUAL_EXTENSION",
                severity="info",
                message=f"Unexpected firmware file extension '{file_path.suffix or '(none)'}'.",
            )
        )

    return anomalies


class FirmwareAnalyzer:
    """Performs safe, read-only binary inspection and comparison on firmware files."""

    def __init__(self) -> None:
        self._logger = get_logger("firmware_analyzer")

    def read_hex_slice(
        self, file_path: str | Path, offset: int = 0, length: int = 512
    ) -> str:
        """Read a slice of a binary file and return formatted hex + ASCII output."""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"Firmware file not found: {path}")
        if offset < 0:
            raise ValueError("offset must be >= 0")
        if length <= 0:
            return "(empty slice)"
        with path.open("rb") as fh:
            fh.seek(offset)
            data = fh.read(length)
        return format_hex_dump(data, base_offset=offset)

    def analyze(self, file_path: str | Path, preview_bytes: int = 256) -> FirmwareAnalysis:
        """Analyze a firmware binary file without modifying it."""
        path = Path(file_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Firmware file not found: {path}")

        md5_hex, sha256_hex, file_size = compute_hashes(path)

        # Sample up to 4 MiB for entropy and byte ratios (keeps UI responsive on large images).
        sample_limit = 4 * 1024 * 1024
        with path.open("rb") as fh:
            sample = fh.read(sample_limit)

        head = sample[:preview_bytes]
        entropy = calculate_entropy(sample)
        sample_len = len(sample)
        null_ratio = (sample.count(0x00) / sample_len) if sample_len else 0.0
        ff_ratio = (sample.count(0xFF) / sample_len) if sample_len else 0.0

        signatures = _scan_signatures(path)
        headers = _inspect_candidate_headers(sample[:64])
        anomalies = _detect_anomalies(file_size, entropy, null_ratio, ff_ratio, path)
        hex_preview = format_hex_dump(head, base_offset=0)

        self._logger.info(
            "Analyzed firmware file %s (%d bytes, sha256=%s..., entropy=%.2f)",
            path.name,
            file_size,
            sha256_hex[:12],
            entropy,
        )

        return FirmwareAnalysis(
            file_path=str(path),
            file_name=path.name,
            file_size_bytes=file_size,
            md5=md5_hex,
            sha256=sha256_hex,
            shannon_entropy=entropy,
            null_byte_ratio=round(null_ratio, 6),
            ff_byte_ratio=round(ff_ratio, 6),
            signatures=signatures,
            candidate_headers=headers,
            anomalies=anomalies,
            hex_preview=hex_preview,
        )

    def compare(
        self,
        first_path: str | Path,
        second_path: str | Path,
        chunk_size: int = 4096,
        max_regions: int = 64,
    ) -> BinaryComparison:
        """Compare two firmware files byte-by-byte and chunk-by-chunk."""
        p1 = Path(first_path).resolve()
        p2 = Path(second_path).resolve()
        if not p1.is_file():
            raise FileNotFoundError(f"First firmware file not found: {p1}")
        if not p2.is_file():
            raise FileNotFoundError(f"Second firmware file not found: {p2}")
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")

        _, sha1, size1 = compute_hashes(p1)
        _, sha2, size2 = compute_hashes(p2)
        identical = size1 == size2 and sha1 == sha2

        max_size = max(size1, size2)
        min_size = min(size1, size2)
        total_chunks = math.ceil(max_size / chunk_size) if max_size > 0 else 0

        if identical:
            return BinaryComparison(
                first_path=str(p1),
                second_path=str(p2),
                first_size=size1,
                second_size=size2,
                size_delta=0,
                first_sha256=sha1,
                second_sha256=sha2,
                identical=True,
                bytes_compared=max_size,
                differing_bytes=0,
                similarity_percent=100.0,
                chunk_size=chunk_size,
                differing_chunks=0,
                total_chunks=total_chunks,
                diff_regions=[],
            )

        differing_bytes = abs(size1 - size2)
        differing_chunks = 0
        regions: list[DiffRegion] = []
        truncated_regions = 0

        in_region = False
        reg_start = 0
        reg_b1 = bytearray()
        reg_b2 = bytearray()

        def _flush_region(end_offset: int) -> None:
            nonlocal truncated_regions
            if len(regions) < max_regions:
                regions.append(
                    DiffRegion(
                        start_offset=reg_start,
                        end_offset=end_offset,
                        length=end_offset - reg_start + 1,
                        start_hex=f"0x{reg_start:08X}",
                        end_hex=f"0x{end_offset:08X}",
                        first_sample_hex=" ".join(f"{b:02X}" for b in reg_b1[:16]),
                        second_sample_hex=" ".join(f"{b:02X}" for b in reg_b2[:16]),
                    )
                )
            else:
                truncated_regions += 1

        offset = 0
        with p1.open("rb") as f1, p2.open("rb") as f2:
            while True:
                c1 = f1.read(chunk_size)
                c2 = f2.read(chunk_size)
                if not c1 and not c2:
                    break
                if c1 != c2:
                    differing_chunks += 1
                    overlap = min(len(c1), len(c2))
                    for i in range(overlap):
                        abs_off = offset + i
                        if c1[i] != c2[i]:
                            differing_bytes += 1
                            if not in_region:
                                in_region = True
                                reg_start = abs_off
                                reg_b1 = bytearray([c1[i]])
                                reg_b2 = bytearray([c2[i]])
                            elif len(reg_b1) < 16:
                                reg_b1.append(c1[i])
                                reg_b2.append(c2[i])
                        else:
                            if in_region:
                                _flush_region(abs_off - 1)
                                in_region = False
                    if len(c1) != len(c2):
                        if in_region:
                            _flush_region(offset + overlap - 1)
                            in_region = False
                        tail_start = offset + overlap
                        tail_end = offset + max(len(c1), len(c2)) - 1
                        sample1 = c1[overlap : overlap + 16]
                        sample2 = c2[overlap : overlap + 16]
                        if len(regions) < max_regions:
                            regions.append(
                                DiffRegion(
                                    start_offset=tail_start,
                                    end_offset=tail_end,
                                    length=tail_end - tail_start + 1,
                                    start_hex=f"0x{tail_start:08X}",
                                    end_hex=f"0x{tail_end:08X}",
                                    first_sample_hex=" ".join(f"{b:02X}" for b in sample1),
                                    second_sample_hex=" ".join(f"{b:02X}" for b in sample2),
                                )
                            )
                        else:
                            truncated_regions += 1
                else:
                    if in_region:
                        _flush_region(offset - 1)
                        in_region = False
                offset += max(len(c1), len(c2))

        if in_region:
            _flush_region(min_size - 1)

        similarity = (
            round(((max_size - differing_bytes) / max_size) * 100.0, 2)
            if max_size > 0
            else 100.0
        )

        return BinaryComparison(
            first_path=str(p1),
            second_path=str(p2),
            first_size=size1,
            second_size=size2,
            size_delta=size2 - size1,
            first_sha256=sha1,
            second_sha256=sha2,
            identical=False,
            bytes_compared=max_size,
            differing_bytes=differing_bytes,
            similarity_percent=similarity,
            chunk_size=chunk_size,
            differing_chunks=differing_chunks,
            total_chunks=total_chunks,
            diff_regions=regions,
            truncated_region_count=truncated_regions,
        )

    def render_markdown_report(self, analysis: FirmwareAnalysis) -> str:
        """Render a readable Markdown report for a firmware analysis result."""
        lines = [
            f"# Firmware Analysis Report: {analysis.file_name}",
            "",
            f"- **Path:** `{analysis.file_path}`",
            f"- **Size:** {analysis.file_size_bytes:,} bytes",
            f"- **MD5:** `{analysis.md5}`",
            f"- **SHA-256:** `{analysis.sha256}`",
            f"- **Shannon Entropy:** {analysis.shannon_entropy:.4f} / 8.0",
            f"- **Null (0x00) Ratio:** {analysis.null_byte_ratio * 100:.2f}%",
            f"- **Erased (0xFF) Ratio:** {analysis.ff_byte_ratio * 100:.2f}%",
            f"- **Analyzed At:** {analysis.analyzed_at.isoformat()}",
            "",
            f"> **Note:** {analysis.disclaimer}",
            "",
            "## Detected Signatures / Heuristic Markers",
        ]
        if analysis.signatures:
            lines.append("| Offset | Name | Category | Bytes |")
            lines.append("| :--- | :--- | :--- | :--- |")
            for sig in analysis.signatures:
                lines.append(
                    f"| `{sig.offset_hex}` | {sig.name} | `{sig.category}` | `{sig.matched_hex}` |"
                )
        else:
            lines.append("_No known signatures or heuristic markers detected._")

        lines.extend(["", "## Candidate Header Inspection"])
        if analysis.candidate_headers:
            for hdr in analysis.candidate_headers:
                lines.append(f"### `{hdr.parser_name}` (`{hdr.status}`)")
                for k, v in hdr.fields.items():
                    lines.append(f"- **{k}:** `{v}`")
                if hdr.notes:
                    lines.append(f"- *Notes:* {hdr.notes}")
        else:
            lines.append("_No candidate header parsed._")

        lines.extend(["", "## Anomalies & Warnings"])
        if analysis.anomalies:
            for anom in analysis.anomalies:
                lines.append(f"- **[{anom.severity.upper()}] {anom.code}:** {anom.message}")
        else:
            lines.append("_No anomalies detected._")

        lines.extend(
            [
                "",
                "## Hex Preview (Offset 0x00000000)",
                "```text",
                analysis.hex_preview,
                "```",
            ]
        )
        return "\n".join(lines)
