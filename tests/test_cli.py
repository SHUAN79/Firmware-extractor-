"""Integration tests for the Typer CLI commands."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from app.cli import app

runner = CliRunner()


def test_cli_hash_analyze_and_compare(tmp_path: Path, sample_firmware_file: Path):
    res_hash = runner.invoke(app, ["hash", str(sample_firmware_file), "--json"])
    assert res_hash.exit_code == 0
    payload = json.loads(res_hash.stdout)
    assert payload["size_bytes"] == 1024
    assert len(payload["sha256"]) == 64

    res_analyze = runner.invoke(app, ["analyze", str(sample_firmware_file), "--json"])
    assert res_analyze.exit_code == 0
    analysis = json.loads(res_analyze.stdout)
    assert analysis["file_name"] == "sample_fw.bin"
    assert len(analysis["signatures"]) >= 1

    copy_path = tmp_path / "copy.bin"
    copy_path.write_bytes(sample_firmware_file.read_bytes())
    res_cmp = runner.invoke(
        app, ["compare", str(sample_firmware_file), str(copy_path), "--json"]
    )
    assert res_cmp.exit_code == 0
    cmp_data = json.loads(res_cmp.stdout)
    assert cmp_data["identical"] is True


def test_cli_backups_add_list_verify_and_report(tmp_path: Path, sample_firmware_file: Path):
    bdir = tmp_path / "backups"
    res_add = runner.invoke(
        app,
        ["backups", "add", str(sample_firmware_file), "--device", "YP3_C2", "--backup-dir", str(bdir)],
    )
    assert res_add.exit_code == 0

    res_list = runner.invoke(
        app, ["backups", "list", "--backup-dir", str(bdir), "--json"]
    )
    assert res_list.exit_code == 0
    items = json.loads(res_list.stdout)
    assert len(items) == 1

    res_verify = runner.invoke(app, ["backups", "verify", items[0]["backup_dir"], "--json"])
    assert res_verify.exit_code == 0
    assert json.loads(res_verify.stdout)["ok"] is True

    rep_path = tmp_path / "out_report.md"
    res_rep = runner.invoke(
        app, ["report", "--backup-dir", str(bdir), "--output", str(rep_path)]
    )
    assert res_rep.exit_code == 0
    assert rep_path.is_file()
