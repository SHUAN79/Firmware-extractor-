"""Dashboard panel displaying live USB overview, backup history, and recent system events."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.logger import LogEntry
from app.gui.theme import COLORS, status_color
from app.models.device import IdentificationResult, USBDeviceInfo
from app.models.firmware import BackupRecord


class _MetricCard(QFrame):
    def __init__(self, label: str, value: str = "0") -> None:
        super().__init__()
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)
        self._label = QLabel(label)
        self._label.setObjectName("MetricLabel")
        self._value = QLabel(value)
        self._value.setObjectName("MetricValue")
        layout.addWidget(self._label)
        layout.addWidget(self._value)

    def set_value(self, text: str, color: str | None = None) -> None:
        self._value.setText(text)
        if color:
            self._value.setStyleSheet(f"color: {color};")
        else:
            self._value.setStyleSheet(f"color: {COLORS['text_primary']};")


class DashboardPanel(QWidget):
    """Summary overview wired to live USB, identification, backup, and log state."""

    refresh_requested = Signal()
    open_devices_requested = Signal()
    open_analyzer_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        # Header row
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Real-time USB status, identification confidence, extraction support, and backup history."
        )
        subtitle.setObjectName("PageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box, 1)

        btn_refresh = QPushButton("Scan USB")
        btn_refresh.setObjectName("PrimaryButton")
        btn_refresh.clicked.connect(self.refresh_requested.emit)
        btn_analyze = QPushButton("Open Firmware Analyzer")
        btn_analyze.clicked.connect(self.open_analyzer_requested.emit)
        header.addWidget(btn_analyze)
        header.addWidget(btn_refresh)
        root.addLayout(header)

        # Metric cards
        cards = QGridLayout()
        cards.setSpacing(12)
        self._card_devices = _MetricCard("Connected USB Devices", "0")
        self._card_chipset = _MetricCard("Detected Chipset", "None")
        self._card_mode = _MetricCard("Active Mode", "-")
        self._card_extraction = _MetricCard("Extraction Support", "Unsupported")
        self._card_backups = _MetricCard("Stored Backups", "0")
        cards.addWidget(self._card_devices, 0, 0)
        cards.addWidget(self._card_chipset, 0, 1)
        cards.addWidget(self._card_mode, 0, 2)
        cards.addWidget(self._card_extraction, 0, 3)
        cards.addWidget(self._card_backups, 0, 4)
        root.addLayout(cards)

        # Active devices table
        dev_label_row = QHBoxLayout()
        dev_heading = QLabel("Connected Devices Summary")
        dev_heading.setStyleSheet("font-weight: 600; font-size: 14px;")
        dev_label_row.addWidget(dev_heading)
        dev_label_row.addStretch(1)
        btn_view_all = QPushButton("Inspect Devices")
        btn_view_all.clicked.connect(self.open_devices_requested.emit)
        dev_label_row.addWidget(btn_view_all)
        root.addLayout(dev_label_row)

        self._dev_table = QTableWidget(0, 6)
        self._dev_table.setHorizontalHeaderLabels(
            ["VID:PID", "Device", "Mode", "Chipset / Family", "Confidence", "Extraction"]
        )
        self._dev_table.setAlternatingRowColors(True)
        self._dev_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._dev_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._dev_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._dev_table.setMaximumHeight(200)
        root.addWidget(self._dev_table)

        # Bottom split: backups + recent events
        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        backup_col = QVBoxLayout()
        b_title = QLabel("Recent Backups")
        b_title.setStyleSheet("font-weight: 600; font-size: 14px;")
        backup_col.addWidget(b_title)
        self._backup_table = QTableWidget(0, 4)
        self._backup_table.setHorizontalHeaderLabels(["Device", "Size", "SHA-256", "Source"])
        self._backup_table.setAlternatingRowColors(True)
        self._backup_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._backup_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        backup_col.addWidget(self._backup_table)
        bottom.addLayout(backup_col, 1)

        events_col = QVBoxLayout()
        e_title = QLabel("Recent System Events")
        e_title.setStyleSheet("font-weight: 600; font-size: 14px;")
        events_col.addWidget(e_title)
        self._events_view = QPlainTextEdit()
        self._events_view.setObjectName("MonoView")
        self._events_view.setReadOnly(True)
        events_col.addWidget(self._events_view)
        bottom.addLayout(events_col, 1)

        root.addLayout(bottom, 1)

    def update_devices(
        self,
        entries: list[tuple[USBDeviceInfo, IdentificationResult]],
        usb_error: str | None = None,
    ) -> None:
        self._card_devices.set_value(
            str(len(entries)),
            COLORS["ok"] if entries else (COLORS["error"] if usb_error else COLORS["text_secondary"]),
        )
        if entries:
            primary_dev, primary_id = entries[0]
            chip_label = primary_id.chipset_name or primary_id.suspected_chipset_family or "Unknown"
            self._card_chipset.set_value(chip_label)
            self._card_mode.set_value(primary_dev.detected_mode.value.replace("_", " ").title())
            any_supported = any(i.extraction_support.value == "supported" for _, i in entries)
            self._card_extraction.set_value(
                "Supported" if any_supported else "Unsupported",
                COLORS["ok"] if any_supported else COLORS["warn"],
            )
        else:
            self._card_chipset.set_value("Error" if usb_error else "None")
            self._card_mode.set_value("-")
            self._card_extraction.set_value("Unsupported", COLORS["text_muted"])

        self._dev_table.setRowCount(len(entries))
        for row, (dev, ident) in enumerate(entries):
            vals = [
                f"{dev.vendor_id_hex}:{dev.product_id_hex}",
                dev.display_name,
                dev.detected_mode.value,
                ident.chipset_name or ident.suspected_chipset_family or "Unknown",
                ident.confidence.value,
                ident.extraction_support.value,
            ]
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if col in (4, 5):
                    item.setForeground(QColor(status_color(text)))
                self._dev_table.setItem(row, col, item)

    def update_backups(self, backups: list[BackupRecord]) -> None:
        self._card_backups.set_value(str(len(backups)))
        shown = backups[:10]
        self._backup_table.setRowCount(len(shown))
        for row, rec in enumerate(shown):
            self._backup_table.setItem(row, 0, QTableWidgetItem(rec.device_name))
            self._backup_table.setItem(row, 1, QTableWidgetItem(f"{rec.file_size_bytes:,} B"))
            self._backup_table.setItem(row, 2, QTableWidgetItem(f"{rec.sha256[:12]}..."))
            self._backup_table.setItem(row, 3, QTableWidgetItem(rec.source_type))

    def set_events(self, entries: list[LogEntry]) -> None:
        self._events_view.setPlainText("\n".join(e.format_line() for e in entries[-25:]))
        sb = self._events_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def append_event(self, entry: LogEntry) -> None:
        self._events_view.appendPlainText(entry.format_line())
