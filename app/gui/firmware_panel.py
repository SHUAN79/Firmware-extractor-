"""Firmware Analyzer panel: open BIN/IMG, hashes, entropy, signatures, hex viewer, compare, save report."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.backup_manager import BackupManager
from app.core.firmware_analyzer import FirmwareAnalyzer
from app.models.firmware import FirmwareAnalysis


class FirmwarePanel(QWidget):
    """Interactive binary analysis, hex/ASCII viewer, comparison, and report export."""

    backup_created = Signal()

    def __init__(
        self,
        analyzer: FirmwareAnalyzer,
        backup_manager: BackupManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._analyzer = analyzer
        self._backup_manager = backup_manager
        self._current_analysis: FirmwareAnalysis | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Firmware Analyzer")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Read-only BIN/IMG inspection, MD5/SHA-256 hashing, signature heuristics, hex/ASCII viewer, and binary comparison."
        )
        subtitle.setObjectName("PageSubtitle")
        tbox.addWidget(title)
        tbox.addWidget(subtitle)
        header.addLayout(tbox, 1)

        btn_open = QPushButton("Open Firmware File")
        btn_open.setObjectName("PrimaryButton")
        btn_open.clicked.connect(self._open_file)
        btn_backup = QPushButton("Save to Backup Manager")
        btn_backup.clicked.connect(self._save_as_backup)
        btn_export = QPushButton("Export Report")
        btn_export.clicked.connect(self._export_report)
        header.addWidget(btn_export)
        header.addWidget(btn_backup)
        header.addWidget(btn_open)
        root.addLayout(header)

        tabs = QTabWidget()

        # Tab 1: Overview & Signatures
        overview_tab = QWidget()
        ov_layout = QVBoxLayout(overview_tab)
        ov_layout.setContentsMargins(12, 12, 12, 12)

        form = QFormLayout()
        self._lbl_path = QLabel("-")
        self._lbl_size = QLabel("-")
        self._lbl_md5 = QLabel("-")
        self._lbl_sha = QLabel("-")
        self._lbl_entropy = QLabel("-")
        self._lbl_ratios = QLabel("-")
        self._lbl_disclaimer = QLabel(
            "Unknown binary structures and heuristic markers are NOT confirmed firmware partitions."
        )
        self._lbl_disclaimer.setStyleSheet("color: #D29922; font-size: 12px;")
        form.addRow("File:", self._lbl_path)
        form.addRow("Size:", self._lbl_size)
        form.addRow("MD5:", self._lbl_md5)
        form.addRow("SHA-256:", self._lbl_sha)
        form.addRow("Shannon Entropy:", self._lbl_entropy)
        form.addRow("0x00 / 0xFF Ratio:", self._lbl_ratios)
        ov_layout.addLayout(form)
        ov_layout.addWidget(self._lbl_disclaimer)

        self._sig_table = QTableWidget(0, 4)
        self._sig_table.setHorizontalHeaderLabels(["Offset", "Name", "Category", "Bytes"])
        self._sig_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._sig_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        ov_layout.addWidget(self._sig_table, 1)

        self._anomaly_view = QPlainTextEdit()
        self._anomaly_view.setObjectName("MonoView")
        self._anomaly_view.setReadOnly(True)
        self._anomaly_view.setMaximumHeight(130)
        ov_layout.addWidget(self._anomaly_view)
        tabs.addTab(overview_tab, "Overview & Signatures")

        # Tab 2: Hex & ASCII viewer
        hex_tab = QWidget()
        hex_layout = QVBoxLayout(hex_tab)
        hex_layout.setContentsMargins(12, 12, 12, 12)
        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("Offset (hex or dec):"))
        self._hex_offset = QLineEdit("0x0")
        self._hex_offset.setMaximumWidth(140)
        ctrl.addWidget(self._hex_offset)
        ctrl.addWidget(QLabel("Bytes:"))
        self._hex_len = QSpinBox()
        self._hex_len.setRange(64, 16384)
        self._hex_len.setValue(512)
        self._hex_len.setSingleStep(128)
        ctrl.addWidget(self._hex_len)
        btn_load_hex = QPushButton("Load Slice")
        btn_load_hex.clicked.connect(self._load_hex_slice)
        ctrl.addWidget(btn_load_hex)
        ctrl.addStretch(1)
        hex_layout.addLayout(ctrl)

        self._hex_view = QPlainTextEdit()
        self._hex_view.setObjectName("MonoView")
        self._hex_view.setReadOnly(True)
        hex_layout.addWidget(self._hex_view, 1)
        tabs.addTab(hex_tab, "Hex / ASCII Viewer")

        # Tab 3: Compare two binaries
        cmp_tab = QWidget()
        cmp_layout = QVBoxLayout(cmp_tab)
        cmp_layout.setContentsMargins(12, 12, 12, 12)
        row1 = QHBoxLayout()
        self._cmp_a = QLineEdit()
        self._cmp_a.setPlaceholderText("First firmware file...")
        btn_a = QPushButton("Browse A")
        btn_a.clicked.connect(lambda: self._pick_compare_file(self._cmp_a))
        row1.addWidget(self._cmp_a, 1)
        row1.addWidget(btn_a)
        cmp_layout.addLayout(row1)

        row2 = QHBoxLayout()
        self._cmp_b = QLineEdit()
        self._cmp_b.setPlaceholderText("Second firmware file...")
        btn_b = QPushButton("Browse B")
        btn_b.clicked.connect(lambda: self._pick_compare_file(self._cmp_b))
        btn_run_cmp = QPushButton("Compare Files")
        btn_run_cmp.setObjectName("PrimaryButton")
        btn_run_cmp.clicked.connect(self._run_compare)
        row2.addWidget(self._cmp_b, 1)
        row2.addWidget(btn_b)
        row2.addWidget(btn_run_cmp)
        cmp_layout.addLayout(row2)

        self._cmp_output = QPlainTextEdit()
        self._cmp_output.setObjectName("MonoView")
        self._cmp_output.setReadOnly(True)
        cmp_layout.addWidget(self._cmp_output, 1)
        tabs.addTab(cmp_tab, "Compare Binaries")

        root.addWidget(tabs, 1)

    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Firmware Binary",
            "",
            "Firmware Files (*.bin *.img *.fw *.rom *.afi);;All Files (*)",
        )
        if not path:
            return
        try:
            analysis = self._analyzer.analyze(path, preview_bytes=512)
        except Exception as exc:
            QMessageBox.critical(self, "Analysis Failed", str(exc))
            return

        self._current_analysis = analysis
        self._lbl_path.setText(analysis.file_path)
        self._lbl_size.setText(f"{analysis.file_size_bytes:,} bytes")
        self._lbl_md5.setText(analysis.md5)
        self._lbl_sha.setText(analysis.sha256)
        self._lbl_entropy.setText(f"{analysis.shannon_entropy:.4f} / 8.0")
        self._lbl_ratios.setText(
            f"{analysis.null_byte_ratio * 100:.2f}% / {analysis.ff_byte_ratio * 100:.2f}%"
        )

        self._sig_table.setRowCount(len(analysis.signatures))
        for row, sig in enumerate(analysis.signatures):
            self._sig_table.setItem(row, 0, QTableWidgetItem(sig.offset_hex))
            self._sig_table.setItem(row, 1, QTableWidgetItem(sig.name))
            self._sig_table.setItem(row, 2, QTableWidgetItem(sig.category))
            self._sig_table.setItem(row, 3, QTableWidgetItem(sig.matched_hex))

        notes = []
        for hdr in analysis.candidate_headers:
            notes.append(f"[HEADER {hdr.status}] {hdr.parser_name}: {hdr.fields}")
        for anom in analysis.anomalies:
            notes.append(f"[{anom.severity.upper()}] {anom.code}: {anom.message}")
        self._anomaly_view.setPlainText("\n".join(notes) if notes else "No anomalies detected.")
        self._hex_view.setPlainText(analysis.hex_preview)
        self._cmp_a.setText(analysis.file_path)

    def _load_hex_slice(self) -> None:
        if not self._current_analysis:
            QMessageBox.information(self, "Hex Viewer", "Open a firmware file first.")
            return
        raw_off = self._hex_offset.text().strip()
        try:
            offset = int(raw_off, 16) if raw_off.lower().startswith("0x") else int(raw_off, 10)
            text = self._analyzer.read_hex_slice(
                self._current_analysis.file_path,
                offset=offset,
                length=self._hex_len.value(),
            )
            self._hex_view.setPlainText(text)
        except Exception as exc:
            QMessageBox.critical(self, "Hex Slice Error", str(exc))

    def _pick_compare_file(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Firmware Binary", "", "All Files (*)"
        )
        if path:
            target.setText(path)

    def _run_compare(self) -> None:
        p1, p2 = self._cmp_a.text().strip(), self._cmp_b.text().strip()
        if not p1 or not p2:
            QMessageBox.information(self, "Compare", "Select both firmware files.")
            return
        try:
            res = self._analyzer.compare(p1, p2)
        except Exception as exc:
            QMessageBox.critical(self, "Compare Failed", str(exc))
            return

        lines = [
            f"Status:          {'IDENTICAL' if res.identical else 'DIFFERENT'}",
            f"First:           {res.first_path} ({res.first_size:,} B)",
            f"Second:          {res.second_path} ({res.second_size:,} B)",
            f"Size Delta:      {res.size_delta:+d} bytes",
            f"Differing Bytes: {res.differing_bytes:,} ({res.similarity_percent:.2f}% similar)",
            f"Chunks ({res.chunk_size}B): {res.differing_chunks} / {res.total_chunks} differ",
            "",
        ]
        for reg in res.diff_regions:
            lines.append(
                f"{reg.start_hex}..{reg.end_hex} ({reg.length:,} B) | A: {reg.first_sample_hex} | B: {reg.second_sample_hex}"
            )
        if res.truncated_region_count:
            lines.append(f"... {res.truncated_region_count} more differing regions omitted.")
        self._cmp_output.setPlainText("\n".join(lines))

    def _save_as_backup(self) -> None:
        if not self._current_analysis:
            QMessageBox.information(self, "Backup", "Open a firmware file first.")
            return
        device_name, ok = QInputDialog.getText(
            self, "Create Backup", "Device label for backup folder:"
        )
        if not ok or not device_name.strip():
            return
        try:
            rec = self._backup_manager.create_backup_from_file(
                self._current_analysis.file_path,
                device_name=device_name.strip(),
            )
            self.backup_created.emit()
            msg = f"Verified backup saved:\n{rec.backup_dir}\nSHA-256: {rec.sha256}"
            if rec.duplicate_of:
                msg += f"\n\nDuplicate SHA-256 of existing backup: {rec.duplicate_of}"
            QMessageBox.information(self, "Backup Saved", msg)
        except Exception as exc:
            QMessageBox.critical(self, "Backup Error", str(exc))

    def _export_report(self) -> None:
        if not self._current_analysis:
            QMessageBox.information(self, "Export Report", "Open a firmware file first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Analysis Report",
            f"{self._current_analysis.file_name}.report.md",
            "Markdown (*.md);;JSON (*.json)",
        )
        if not path:
            return
        out = Path(path)
        if out.suffix.lower() == ".json":
            out.write_text(self._current_analysis.model_dump_json(indent=2), encoding="utf-8")
        else:
            out.write_text(
                self._analyzer.render_markdown_report(self._current_analysis),
                encoding="utf-8",
            )
        QMessageBox.information(self, "Report Exported", f"Saved report to:\n{out}")
