"""Typer + Rich command-line interface for AS Firmware Extractor (ASFE)."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from app import __app_name__, __version__
from app.core.backup_manager import BackupManager
from app.core.device_identifier import DeviceIdentifier
from app.core.firmware_analyzer import FirmwareAnalyzer, compute_hashes
from app.core.logger import get_logger
from app.core.paths import get_backups_dir, get_database_dir
from app.core.protocol_manager import ProtocolManager
from app.core.usb_manager import USBError, USBManager
from app.protocols.base import ProtocolError

app = typer.Typer(
    name="asfe",
    help=f"{__app_name__} v{__version__} — Read-only USB inspection, firmware analysis, and backup CLI.",
    no_args_is_help=True,
)
backups_app = typer.Typer(help="Manage and verify stored firmware backups.")
app.add_typer(backups_app, name="backups")

console = Console()


def _create_services(
    backup_dir: Path | None = None,
    database_dir: Path | None = None,
) -> tuple[USBManager, DeviceIdentifier, ProtocolManager, FirmwareAnalyzer, BackupManager]:
    return (
        USBManager(),
        DeviceIdentifier(database_dir=database_dir or get_database_dir()),
        ProtocolManager(),
        FirmwareAnalyzer(),
        BackupManager(backup_root=backup_dir or get_backups_dir()),
    )


@app.command()
def scan(
    json_output: bool = typer.Option(False, "--json", help="Emit scan results as JSON."),
    libusb_path: str | None = typer.Option(None, "--libusb", help="Explicit path to libusb-1.0 library."),
) -> None:
    """Enumerate connected USB devices and identify candidate chipsets/modes."""
    usb_mgr = USBManager(libusb_path=libusb_path)
    identifier = DeviceIdentifier()
    protocols = ProtocolManager()
    backend_status = usb_mgr.get_backend_status(refresh=True)

    try:
        devices = usb_mgr.scan(raise_on_error=True)
    except USBError as exc:
        if json_output:
            typer.echo(
                json.dumps(
                    {
                        "error": str(exc),
                        "backend": backend_status.__dict__,
                        "devices": [],
                    },
                    indent=2,
                )
            )
            raise typer.Exit(code=1)
        console.print(Panel(f"[bold red]USB Scan Failed[/bold red]\n\n{exc}", border_style="red"))
        raise typer.Exit(code=1)

    results = []
    for dev in devices:
        ident = identifier.identify(dev)
        ident = protocols.enrich_identification(dev, ident)
        results.append((dev, ident))

    if json_output:
        payload = {
            "backend": backend_status.__dict__,
            "count": len(results),
            "devices": [
                {
                    "device": d.model_dump(mode="json"),
                    "identification": i.model_dump(mode="json"),
                }
                for d, i in results
            ],
        }
        typer.echo(json.dumps(payload, indent=2))
        return

    console.print(
        f"[bold cyan]{__app_name__}[/bold cyan] — Backend: "
        f"[green]{backend_status.backend_name}[/green] | Devices found: [bold]{len(results)}[/bold]"
    )
    if not results:
        console.print("[yellow]No USB devices were enumerated.[/yellow]")
        return

    table = Table(title="Connected USB Devices", show_lines=False)
    table.add_column("VID:PID", style="cyan", no_wrap=True)
    table.add_column("Product / Manufacturer")
    table.add_column("Mode", style="magenta")
    table.add_column("USB Vendor")
    table.add_column("Chipset / Family")
    table.add_column("Confidence")
    table.add_column("Extraction")

    for dev, ident in results:
        chipset_col = (
            ident.chipset_name
            or (f"Family: {ident.suspected_chipset_family}" if ident.suspected_chipset_family else "Unknown")
        )
        ext_style = "green" if ident.extraction_support.value == "supported" else "yellow"
        table.add_row(
            f"{dev.vendor_id_hex}:{dev.product_id_hex}",
            dev.display_name,
            dev.detected_mode.value,
            ident.usb_vendor_name or "-",
            chipset_col,
            ident.confidence.value,
            f"[{ext_style}]{ident.extraction_support.value}[/{ext_style}]",
        )
    console.print(table)


@app.command()
def info(
    target: str | None = typer.Argument(
        None,
        help="Optional VID:PID (e.g. 10D6:1000) or device key filter. Shows all devices if omitted.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Emit detailed info as JSON."),
) -> None:
    """Display detailed USB descriptors, identification evidence, and extraction capability."""
    usb_mgr, identifier, protocols, _, _ = _create_services()
    backend_status = usb_mgr.get_backend_status(refresh=True)

    try:
        devices = usb_mgr.scan(raise_on_error=True)
    except USBError as exc:
        if json_output:
            typer.echo(json.dumps({"backend": backend_status.__dict__, "error": str(exc)}, indent=2))
            raise typer.Exit(code=1)
        console.print(
            Panel(
                f"[bold]{__app_name__} v{__version__}[/bold]\n"
                f"Backend: {backend_status.backend_name} ({backend_status.message})\n\n"
                f"[red]USB Scan Error:[/red] {exc}",
                title="ASFE Environment Info",
                border_style="blue",
            )
        )
        raise typer.Exit(code=1)

    if target:
        flt = target.strip().lower().replace("0x", "")
        devices = [
            d
            for d in devices
            if flt in d.device_key.lower()
            or flt in f"{d.vendor_id:04x}:{d.product_id:04x}"
        ]

    if json_output:
        items = []
        for dev in devices:
            ident = protocols.enrich_identification(dev, identifier.identify(dev))
            cap = protocols.probe_device(dev, ident)
            items.append(
                {
                    "device": dev.model_dump(mode="json"),
                    "identification": ident.model_dump(mode="json"),
                    "protocol_capability": cap.__dict__,
                }
            )
        typer.echo(json.dumps({"backend": backend_status.__dict__, "devices": items}, indent=2))
        return

    console.print(
        Panel(
            f"[bold]{__app_name__} v{__version__}[/bold]\n"
            f"PyUSB installed: {backend_status.pyusb_installed}\n"
            f"Backend: {backend_status.backend_name} (available={backend_status.backend_available})\n"
            f"Library: {backend_status.library_path or 'system default'}\n"
            f"Database entries: {len(identifier.chipsets)} chipsets, {len(identifier.vendors)} vendors, {len(identifier.usb_devices)} exact VID:PID",
            title="ASFE System Status",
            border_style="cyan",
        )
    )

    if not devices:
        console.print("[yellow]No matching USB devices found.[/yellow]")
        return

    for dev in devices:
        ident = protocols.enrich_identification(dev, identifier.identify(dev))
        cap = protocols.probe_device(dev, ident)
        lines = [
            f"[bold]Device Key:[/bold] {dev.device_key}",
            f"[bold]USB Identity:[/bold] {ident.usb_identity} (vendor={ident.usb_vendor_name or 'Unknown'}, verified={ident.usb_vendor_verified})",
            f"[bold]Manufacturer String:[/bold] {dev.manufacturer or '(unavailable)'}",
            f"[bold]Product String:[/bold] {dev.product or '(unavailable)'}",
            f"[bold]Serial Number:[/bold] {dev.serial_number or '(unavailable)'}",
            f"[bold]USB Class:[/bold] {dev.device_class_hex} ({dev.device_class_name})",
            f"[bold]Bus / Address:[/bold] {dev.bus} / {dev.address}",
            f"[bold]Mode:[/bold] {dev.detected_mode.value}",
            f"[bold]Chipset:[/bold] {ident.chipset_name or 'Unidentified'} (family={ident.suspected_chipset_family or 'Unknown'}, confidence={ident.confidence.value})",
            f"[bold]Extraction:[/bold] {ident.extraction_support.value} — {cap.message}",
            f"[bold]Interfaces ({len(dev.interfaces)}):[/bold]",
        ]
        for iface in dev.interfaces:
            ep_desc = ", ".join(
                f"{ep.address_hex} {ep.direction}/{ep.transfer_type}" for ep in iface.endpoints
            ) or "no endpoints"
            lines.append(
                f"  - IF#{iface.interface_number}: {iface.interface_class_hex} "
                f"({iface.interface_class_name}) [{ep_desc}]"
            )
        if ident.evidence:
            lines.append("[bold]Identification Evidence:[/bold]")
            for ev in ident.evidence:
                lines.append(f"  - [{ev.weight}] {ev.source}.{ev.field}={ev.value} → {ev.supports}")
        for warn in ident.warnings:
            lines.append(f"[yellow]Warning:[/yellow] {warn}")
        console.print(Panel("\n".join(lines), title=dev.display_name, border_style="blue"))


@app.command()
def analyze(
    firmware_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Path to firmware binary."),
    preview_bytes: int = typer.Option(256, "--preview-bytes", min=16, max=4096, help="Bytes to show in hex preview."),
    json_output: bool = typer.Option(False, "--json", help="Emit analysis report as JSON."),
    save_report: Path | None = typer.Option(None, "--output", "-o", help="Save Markdown or JSON report to file."),
) -> None:
    """Inspect a firmware binary file (hashes, entropy, hex preview, signatures, anomalies)."""
    analyzer = FirmwareAnalyzer()
    analysis = analyzer.analyze(firmware_file, preview_bytes=preview_bytes)

    if save_report:
        save_report.parent.mkdir(parents=True, exist_ok=True)
        if save_report.suffix.lower() == ".json":
            save_report.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
        else:
            save_report.write_text(analyzer.render_markdown_report(analysis), encoding="utf-8")
        if not json_output:
            console.print(f"[green]Saved analysis report to {save_report}[/green]")

    if json_output:
        typer.echo(analysis.model_dump_json(indent=2))
        return

    summary = (
        f"[bold]File:[/bold] {analysis.file_name}\n"
        f"[bold]Size:[/bold] {analysis.file_size_bytes:,} bytes\n"
        f"[bold]MD5:[/bold] {analysis.md5}\n"
        f"[bold]SHA-256:[/bold] {analysis.sha256}\n"
        f"[bold]Shannon Entropy:[/bold] {analysis.shannon_entropy:.4f} / 8.0\n"
        f"[bold]0x00 / 0xFF Ratio:[/bold] {analysis.null_byte_ratio * 100:.2f}% / {analysis.ff_byte_ratio * 100:.2f}%\n"
        f"[dim]{analysis.disclaimer}[/dim]"
    )
    console.print(Panel(summary, title="Firmware Analysis Summary", border_style="cyan"))

    if analysis.signatures:
        sig_table = Table(title="Detected Signatures & Heuristic Markers")
        sig_table.add_column("Offset", style="cyan")
        sig_table.add_column("Name")
        sig_table.add_column("Category", style="magenta")
        sig_table.add_column("Bytes")
        for sig in analysis.signatures:
            sig_table.add_row(sig.offset_hex, sig.name, sig.category, sig.matched_hex)
        console.print(sig_table)
    else:
        console.print("[dim]No known signatures or heuristic markers detected.[/dim]")

    if analysis.candidate_headers:
        hdr_table = Table(title="Candidate Header Fields (Unconfirmed unless verified)")
        hdr_table.add_column("Parser", style="cyan")
        hdr_table.add_column("Status", style="yellow")
        hdr_table.add_column("Fields")
        for hdr in analysis.candidate_headers:
            fields_str = ", ".join(f"{k}={v}" for k, v in hdr.fields.items())
            hdr_table.add_row(hdr.parser_name, hdr.status, fields_str)
        console.print(hdr_table)

    if analysis.anomalies:
        for anom in analysis.anomalies:
            color = {"error": "red", "warning": "yellow", "info": "cyan"}.get(anom.severity, "white")
            console.print(f"[{color}][{anom.severity.upper()}] {anom.code}:[/{color}] {anom.message}")

    console.print(Panel(analysis.hex_preview, title="Hex / ASCII Preview (0x00000000)", border_style="blue"))


@app.command(name="hash")
def hash_file(
    firmware_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Path to firmware file."),
    json_output: bool = typer.Option(False, "--json", help="Emit hashes as JSON."),
) -> None:
    """Calculate file size, MD5, and SHA-256 checksums for a firmware file."""
    md5_hex, sha256_hex, size = compute_hashes(firmware_file)
    if json_output:
        typer.echo(
            json.dumps(
                {
                    "file": str(firmware_file.resolve()),
                    "size_bytes": size,
                    "md5": md5_hex,
                    "sha256": sha256_hex,
                },
                indent=2,
            )
        )
        return
    console.print(f"[bold]File:[/bold]    {firmware_file}")
    console.print(f"[bold]Size:[/bold]    {size:,} bytes")
    console.print(f"[bold]MD5:[/bold]     {md5_hex}")
    console.print(f"[bold]SHA-256:[/bold] {sha256_hex}")


@app.command()
def compare(
    first: Path = typer.Argument(..., exists=True, dir_okay=False, help="First firmware binary."),
    second: Path = typer.Argument(..., exists=True, dir_okay=False, help="Second firmware binary."),
    chunk_size: int = typer.Option(4096, "--chunk-size", min=64, help="Chunk size in bytes."),
    json_output: bool = typer.Option(False, "--json", help="Emit comparison result as JSON."),
) -> None:
    """Compare two firmware files byte-by-byte and chunk-by-chunk."""
    analyzer = FirmwareAnalyzer()
    result = analyzer.compare(first, second, chunk_size=chunk_size)

    if json_output:
        typer.echo(result.model_dump_json(indent=2))
        return

    status = "[bold green]IDENTICAL[/bold green]" if result.identical else "[bold yellow]DIFFERENT[/bold yellow]"
    console.print(
        Panel(
            f"Status: {status}\n"
            f"First:  {result.first_path} ({result.first_size:,} bytes, sha256={result.first_sha256[:16]}...)\n"
            f"Second: {result.second_path} ({result.second_size:,} bytes, sha256={result.second_sha256[:16]}...)\n"
            f"Size delta: {result.size_delta:+d} bytes | Differing bytes: {result.differing_bytes:,} | "
            f"Similarity: {result.similarity_percent:.2f}%\n"
            f"Chunks ({result.chunk_size}B): {result.differing_chunks} / {result.total_chunks} differ",
            title="Firmware Comparison",
            border_style="cyan",
        )
    )
    if result.diff_regions:
        table = Table(title="Differing Offset Regions")
        table.add_column("Start", style="cyan")
        table.add_column("End", style="cyan")
        table.add_column("Length", justify="right")
        table.add_column("First (sample)")
        table.add_column("Second (sample)")
        for reg in result.diff_regions[:20]:
            table.add_row(
                reg.start_hex,
                reg.end_hex,
                f"{reg.length:,}",
                reg.first_sample_hex,
                reg.second_sample_hex,
            )
        console.print(table)
        if result.truncated_region_count or len(result.diff_regions) > 20:
            console.print(
                f"[dim]... additional differing regions omitted "
                f"(shown up to 20; truncated={result.truncated_region_count}).[/dim]"
            )


@backups_app.command("list")
def backups_list(
    backup_dir: Path | None = typer.Option(None, "--backup-dir", help="Override backup root directory."),
    json_output: bool = typer.Option(False, "--json", help="Emit backup list as JSON."),
) -> None:
    """List stored firmware backups."""
    mgr = BackupManager(backup_root=backup_dir or get_backups_dir())
    records = mgr.list_backups()
    if json_output:
        typer.echo(json.dumps([r.model_dump(mode="json") for r in records], indent=2))
        return
    if not records:
        console.print(f"[yellow]No backups found in {mgr.backup_root}.[/yellow]")
        return

    table = Table(title=f"Stored Backups ({mgr.backup_root})")
    table.add_column("Backup ID", style="cyan")
    table.add_column("Device")
    table.add_column("Size", justify="right")
    table.add_column("SHA-256")
    table.add_column("Source", style="magenta")
    table.add_column("Duplicate Of")
    for rec in records:
        table.add_row(
            rec.backup_id,
            rec.device_name,
            f"{rec.file_size_bytes:,}",
            f"{rec.sha256[:16]}...",
            rec.source_type,
            rec.duplicate_of or "-",
        )
    console.print(table)


@backups_app.command("verify")
def backups_verify(
    target_dir: Path = typer.Argument(..., exists=True, file_okay=False, help="Backup directory to verify."),
    json_output: bool = typer.Option(False, "--json", help="Emit verification result as JSON."),
) -> None:
    """Verify integrity of a backup directory against metadata.json and sha256.txt."""
    mgr = BackupManager()
    res = mgr.verify_backup(target_dir)
    if json_output:
        typer.echo(res.model_dump_json(indent=2))
        if not res.ok:
            raise typer.Exit(code=1)
        return
    if res.ok:
        console.print(f"[bold green]VERIFIED OK[/bold green]: {res.backup_dir} (sha256={res.actual_sha256})")
    else:
        console.print(f"[bold red]VERIFICATION FAILED[/bold red]: {res.backup_dir}")
        for err in res.errors:
            console.print(f"  - [red]{err}[/red]")
        raise typer.Exit(code=1)


@backups_app.command("add")
def backups_add(
    source_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Firmware binary to back up."),
    device: str = typer.Option(..., "--device", "-d", help="Device label used to organize backup."),
    chipset_id: str | None = typer.Option(None, "--chipset", help="Optional chipset ID metadata."),
    notes: str = typer.Option("", "--notes", help="Optional notes for metadata.json."),
    backup_dir: Path | None = typer.Option(None, "--backup-dir", help="Override backup root directory."),
) -> None:
    """Create a verified, immutable backup copy from an existing firmware file."""
    mgr = BackupManager(backup_root=backup_dir or get_backups_dir())
    rec = mgr.create_backup_from_file(
        source_file,
        device_name=device,
        chipset_id=chipset_id,
        notes=notes,
    )
    console.print(
        f"[bold green]Backup saved & verified:[/bold green] {rec.backup_dir}\n"
        f"  SHA-256: {rec.sha256}\n"
        f"  Size:    {rec.file_size_bytes:,} bytes"
    )
    if rec.duplicate_of:
        console.print(f"[yellow]Note: Identical SHA-256 already exists in {rec.duplicate_of}.[/yellow]")


@app.command()
def report(
    output: Path = typer.Option(Path("asfe_report.md"), "--output", "-o", help="Output report file path."),
    fmt: str = typer.Option("markdown", "--format", "-f", help="Report format: markdown or json."),
    backup_dir: Path | None = typer.Option(None, "--backup-dir", help="Override backup root directory."),
) -> None:
    """Export a consolidated backup and metadata report."""
    mgr = BackupManager(backup_root=backup_dir or get_backups_dir())
    out = mgr.export_report(output, fmt=fmt)
    get_logger("cli").info("Exported backup report to %s", out)
    console.print(f"[green]Exported {fmt} backup report to {out}[/green]")


@app.command()
def extract(
    device_key: str = typer.Argument(..., help="Device key or VID:PID from `asfe scan`."),
    device_label: str | None = typer.Option(None, "--label", help="Optional backup folder label."),
) -> None:
    """Attempt verified read-only firmware extraction (refuses unsupported protocols)."""
    usb_mgr, identifier, protocols, _, backup_mgr = _create_services()
    try:
        devices = usb_mgr.scan(raise_on_error=True)
    except USBError as exc:
        console.print(f"[bold red]USB Error:[/bold red] {exc}")
        raise typer.Exit(code=1)

    flt = device_key.strip().lower().replace("0x", "")
    match = next(
        (
            d
            for d in devices
            if flt in d.device_key.lower() or flt == f"{d.vendor_id:04x}:{d.product_id:04x}"
        ),
        None,
    )
    if match is None:
        console.print(f"[red]No connected device matched '{device_key}'.[/red]")
        raise typer.Exit(code=1)

    ident = protocols.enrich_identification(match, identifier.identify(match))
    try:
        record, _ = protocols.acquire_and_backup(
            match, ident, backup_mgr, device_label=device_label
        )
    except ProtocolError as exc:
        console.print(Panel(f"[bold yellow]{exc}[/bold yellow]", title="Extraction Not Performed", border_style="yellow"))
        raise typer.Exit(code=2)

    console.print(f"[bold green]Extraction verified & saved:[/bold green] {record.backup_dir}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
