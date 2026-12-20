"""Backup Manager panel: list, import, verify SHA-256, detect duplicates, export reports."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.backup_manager import BackupManager
from app.models.firmware import BackupRecord


class BackupPanel(QWidget):
    """GUI management panel for verified immutable firmware backups."""

    backups_changed = Signal()

    def __init__(self, backup_manager: BackupManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._manager = backup_manager
        self._records: list[BackupRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Backup Manager")
        title.setObjectName("PageTitle")
        self._subtitle = QLabel(f"Backup root: {self._manager.backup_root}")
        self._subtitle.setObjectName("PageSubtitle")
        tbox.addWidget(title)
        tbox.addWidget(self._subtitle)
        header.addLayout(tbox, 1)

        btn_import = QPushButton("Import Backup File")
        btn_import.setObjectName("PrimaryButton")
        btn_import.clicked.connect(self._import_file)
        btn_verify = QPushButton("Verify Selected")
        btn_verify.clicked.connect(self._verify_selected)
        btn_dups = QPushButton("Find Duplicates")
        btn_dups.clicked.connect(self._find_duplicates)
        btn_export = QPushButton("Export Report")
        btn_export.clicked.connect(self._export_report)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.clicked.connect(self.refresh)

        header.addWidget(btn_refresh)
        header.addWidget(btn_dups)
        header.addWidget(btn_verify)
        header.addWidget(btn_export)
        header.addWidget(btn_import)
        root.addLayout(header)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["Backup ID", "Device", "Size", "SHA-256", "Source", "Duplicate Of"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.itemSelectionChanged.connect(self._on_select)
        root.addWidget(self._table, 1)

        self._detail = QPlainTextEdit()
        self._detail.setObjectName("MonoView")
        self._detail.setReadOnly(True)
        self._detail.setMaximumHeight(160)
        root.addWidget(self._detail)

        self.refresh()

    def set_backup_manager(self, manager: BackupManager) -> None:
        self._manager = manager
        self._subtitle.setText(f"Backup root: {self._manager.backup_root}")
        self.refresh()

    def refresh(self) -> list[BackupRecord]:
        self._records = self._manager.list_backups()
        self._table.setRowCount(len(self._records))
        for row, rec in enumerate(self._records):
            self._table.setItem(row, 0, QTableWidgetItem(rec.backup_id))
            self._table.setItem(row, 1, QTableWidgetItem(rec.device_name))
            self._table.setItem(row, 2, QTableWidgetItem(f"{rec.file_size_bytes:,} B"))
            self._table.setItem(row, 3, QTableWidgetItem(f"{rec.sha256[:16]}..."))
            self._table.setItem(row, 4, QTableWidgetItem(rec.source_type))
            self._table.setItem(row, 5, QTableWidgetItem(rec.duplicate_of or "-"))
        return self._records

    def _selected_record(self) -> BackupRecord | None:
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return None
        idx = rows[0].row()
        if 0 <= idx < len(self._records):
            return self._records[idx]
        return None

    def _on_select(self) -> None:
        rec = self._selected_record()
        if rec:
            self._detail.setPlainText(rec.model_dump_json(indent=2))

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Firmware File to Back Up", "", "All Files (*)"
        )
        if not path:
            return
        device, ok = QInputDialog.getText(self, "Device Name", "Device label:")
        if not ok or not device.strip():
            return
        try:
            rec = self._manager.create_backup_from_file(path, device_name=device.strip())
            self.refresh()
            self.backups_changed.emit()
            QMessageBox.information(self, "Backup Created", f"Saved and verified:\n{rec.backup_dir}")
        except Exception as exc:
            QMessageBox.critical(self, "Backup Failed", str(exc))

    def _verify_selected(self) -> None:
        rec = self._selected_record()
        if not rec:
            QMessageBox.information(self, "Verify Backup", "Select a backup first.")
            return
        res = self._manager.verify_backup(rec.backup_dir)
        if res.ok:
            QMessageBox.information(
                self, "Verification Passed", f"OK: {rec.backup_id}\nSHA-256: {res.actual_sha256}"
            )
        else:
            QMessageBox.critical(
                self, "Verification Failed", "\n".join(res.errors)
            )

    def _find_duplicates(self) -> None:
        dups = self._manager.find_all_duplicates()
        if not dups:
            QMessageBox.information(self, "Duplicate Check", "No duplicate backups found.")
            return
        lines = []
        for digest, group in dups.items():
            names = ", ".join(r.backup_id for r in group)
            lines.append(f"{digest[:16]}... -> {names}")
        QMessageBox.information(self, "Duplicate Backups", "\n".join(lines))

    def _export_report(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Backup Report",
            "asfe_backups_report.md",
            "Markdown (*.md);;JSON (*.json)",
        )
        if not path:
            return
        out = Path(path)
        fmt = "json" if out.suffix.lower() == ".json" else "markdown"
        self._manager.export_report(out, fmt=fmt)
        QMessageBox.information(self, "Report Exported", f"Exported report to:\n{out}")
