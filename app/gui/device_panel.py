"""Connected Devices panel with complete USB descriptors, evidence, manual override, and safe probe."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.device_identifier import DeviceIdentifier
from app.core.protocol_manager import ProtocolManager
from app.gui.theme import COLORS, status_color
from app.models.device import IdentificationResult, USBDeviceInfo


class DevicePanel(QWidget):
    """Displays full USB device metadata, identification evidence, and manual chipset override."""

    refresh_requested = Signal()
    manual_override_changed = Signal()

    def __init__(
        self,
        identifier: DeviceIdentifier,
        protocols: ProtocolManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._identifier = identifier
        self._protocols = protocols
        self._entries: list[tuple[USBDeviceInfo, IdentificationResult]] = []
        self._selected_key: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Connected Devices")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Complete USB enumeration metadata, separate vendor/chipset identity layers, and extraction capability checks."
        )
        subtitle.setObjectName("PageSubtitle")
        tbox.addWidget(title)
        tbox.addWidget(subtitle)
        header.addLayout(tbox, 1)

        btn_refresh = QPushButton("Refresh Devices")
        btn_refresh.setObjectName("PrimaryButton")
        btn_refresh.clicked.connect(self.refresh_requested.emit)
        header.addWidget(btn_refresh)
        root.addLayout(header)

        self._banner = QLabel("")
        self._banner.setVisible(False)
        self._banner.setWordWrap(True)
        self._banner.setStyleSheet(
            f"background-color: {COLORS['bg_panel']}; border: 1px solid {COLORS['error']}; "
            f"border-radius: 4px; padding: 8px; color: {COLORS['error']};"
        )
        root.addWidget(self._banner)

        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)

        # Left: device list
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Status", "VID:PID", "Device", "Mode", "Chipset"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        splitter.addWidget(self._table)

        # Right: detail inspector
        detail_widget = QWidget()
        dlayout = QVBoxLayout(detail_widget)
        dlayout.setContentsMargins(10, 0, 0, 0)
        dlayout.setSpacing(10)

        self._status_pills = QLabel("Select a device to inspect its descriptors.")
        self._status_pills.setWordWrap(True)
        dlayout.addWidget(self._status_pills)

        info_box = QGroupBox("USB Descriptor & Identity Details")
        form = QFormLayout(info_box)
        self._lbl_vid_pid = QLabel("-")
        self._lbl_usb_vendor = QLabel("-")
        self._lbl_mfg = QLabel("-")
        self._lbl_prod = QLabel("-")
        self._lbl_serial = QLabel("-")
        self._lbl_class = QLabel("-")
        self._lbl_mode = QLabel("-")
        self._lbl_chipset = QLabel("-")
        self._lbl_confidence = QLabel("-")
        self._lbl_extract = QLabel("-")
        self._lbl_extract.setWordWrap(True)

        form.addRow("VID:PID:", self._lbl_vid_pid)
        form.addRow("USB Vendor Identity:", self._lbl_usb_vendor)
        form.addRow("Descriptor Manufacturer:", self._lbl_mfg)
        form.addRow("Descriptor Product:", self._lbl_prod)
        form.addRow("Serial Number:", self._lbl_serial)
        form.addRow("USB Device Class:", self._lbl_class)
        form.addRow("Detected Mode:", self._lbl_mode)
        form.addRow("Chipset / Family:", self._lbl_chipset)
        form.addRow("Confidence:", self._lbl_confidence)
        form.addRow("Extraction Status:", self._lbl_extract)
        dlayout.addWidget(info_box)

        # Manual override controls
        override_box = QGroupBox("Manual Chipset Identification")
        ov_layout = QHBoxLayout(override_box)
        self._chipset_combo = QComboBox()
        self._reload_chipset_choices()
        self._override_note = QLineEdit()
        self._override_note.setPlaceholderText("Evidence note (e.g. PCB marking)")
        btn_apply = QPushButton("Apply Override")
        btn_apply.clicked.connect(self._apply_override)
        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self._clear_override)
        ov_layout.addWidget(self._chipset_combo, 2)
        ov_layout.addWidget(self._override_note, 2)
        ov_layout.addWidget(btn_apply)
        ov_layout.addWidget(btn_clear)
        dlayout.addWidget(override_box)

        # Action button for read-only capability probe / extraction attempt
        act_row = QHBoxLayout()
        self._btn_probe = QPushButton("Check Read-Only Extraction Support")
        self._btn_probe.setObjectName("PrimaryButton")
        self._btn_probe.clicked.connect(self._check_extraction_capability)
        act_row.addWidget(self._btn_probe)
        act_row.addStretch(1)
        dlayout.addLayout(act_row)

        # Evidence & interfaces text
        self._evidence_view = QPlainTextEdit()
        self._evidence_view.setObjectName("MonoView")
        self._evidence_view.setReadOnly(True)
        dlayout.addWidget(self._evidence_view, 1)

        splitter.addWidget(detail_widget)
        splitter.setSizes([480, 560])
        root.addWidget(splitter, 1)

    def _reload_chipset_choices(self) -> None:
        self._chipset_combo.clear()
        for cs in self._identifier.chipsets:
            self._chipset_combo.addItem(f"{cs.chipset_name} ({cs.family})", cs.chipset_id)

    def update_devices(
        self,
        entries: list[tuple[USBDeviceInfo, IdentificationResult]],
        usb_error: str | None = None,
    ) -> None:
        self._entries = entries
        if usb_error:
            self._banner.setText(f"USB enumeration notice: {usb_error}")
            self._banner.setVisible(True)
        else:
            self._banner.setVisible(False)

        self._table.setRowCount(len(entries))
        selected_row = -1
        for row, (dev, ident) in enumerate(entries):
            if dev.device_key == self._selected_key:
                selected_row = row
            self._table.setItem(row, 0, QTableWidgetItem(dev.connection_status.value))
            self._table.setItem(row, 1, QTableWidgetItem(f"{dev.vendor_id_hex}:{dev.product_id_hex}"))
            self._table.setItem(row, 2, QTableWidgetItem(dev.display_name))
            self._table.setItem(row, 3, QTableWidgetItem(dev.detected_mode.value))
            self._table.setItem(
                row,
                4,
                QTableWidgetItem(ident.chipset_name or ident.suspected_chipset_family or "Unknown"),
            )

        if selected_row >= 0:
            self._table.selectRow(selected_row)
            self._show_entry(*entries[selected_row])
        elif entries:
            self._table.selectRow(0)
            self._show_entry(*entries[0])
        else:
            self._selected_key = None
            self._clear_details()

    def _on_selection_changed(self) -> None:
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row()
        if 0 <= idx < len(self._entries):
            dev, ident = self._entries[idx]
            self._selected_key = dev.device_key
            self._show_entry(dev, ident)

    def _show_entry(self, dev: USBDeviceInfo, ident: IdentificationResult) -> None:
        conn_c = status_color(dev.connection_status.value)
        conf_c = status_color(ident.confidence.value)
        ext_c = status_color(ident.extraction_support.value)
        id_label = "Identified" if ident.is_verified else "Identification uncertain"
        self._status_pills.setText(
            f"<span style='color:{conn_c}; font-weight:700;'>● {dev.connection_status.value.title()}</span>"
            f" &nbsp;|&nbsp; <span style='color:{conf_c}; font-weight:700;'>● {id_label} ({ident.confidence.value})</span>"
            f" &nbsp;|&nbsp; <span style='color:{ext_c}; font-weight:700;'>● Extraction {ident.extraction_support.value}</span>"
        )
        self._lbl_vid_pid.setText(f"{dev.vendor_id_hex}:{dev.product_id_hex}")
        self._lbl_usb_vendor.setText(
            f"{ident.usb_vendor_name or 'Unregistered'} (verified={ident.usb_vendor_verified})"
        )
        self._lbl_mfg.setText(dev.manufacturer or "(unavailable)")
        self._lbl_prod.setText(dev.product or "(unavailable)")
        self._lbl_serial.setText(dev.serial_number or "(unavailable)")
        self._lbl_class.setText(f"{dev.device_class_hex} ({dev.device_class_name})")
        self._lbl_mode.setText(dev.detected_mode.value)
        self._lbl_chipset.setText(
            ident.chipset_name
            or (f"Family candidate: {ident.suspected_chipset_family}" if ident.suspected_chipset_family else "Unknown")
        )
        self._lbl_confidence.setText(ident.confidence.value)
        self._lbl_extract.setText(ident.extraction_message)

        lines = [f"Device Key: {dev.device_key}", f"Bus / Address: {dev.bus} / {dev.address}", ""]
        lines.append(f"=== Interfaces ({len(dev.interfaces)}) ===")
        for iface in dev.interfaces:
            lines.append(
                f"IF#{iface.interface_number} alt={iface.alternate_setting} "
                f"class={iface.interface_class_hex} ({iface.interface_class_name}) "
                f"sub=0x{iface.interface_subclass:02X} proto=0x{iface.interface_protocol:02X}"
            )
            for ep in iface.endpoints:
                lines.append(
                    f"   EP {ep.address_hex} {ep.direction} {ep.transfer_type} maxPkt={ep.max_packet_size}"
                )
        lines.append("")
        lines.append("=== Identification Evidence ===")
        for ev in ident.evidence:
            lines.append(f"[{ev.weight}] {ev.source} :: {ev.field}={ev.value} -> {ev.supports}")
        if ident.warnings:
            lines.append("")
            lines.append("=== Warnings ===")
            for w in ident.warnings:
                lines.append(f"! {w}")
        self._evidence_view.setPlainText("\n".join(lines))

    def _clear_details(self) -> None:
        self._status_pills.setText("No USB devices connected.")
        for lbl in (
            self._lbl_vid_pid,
            self._lbl_usb_vendor,
            self._lbl_mfg,
            self._lbl_prod,
            self._lbl_serial,
            self._lbl_class,
            self._lbl_mode,
            self._lbl_chipset,
            self._lbl_confidence,
            self._lbl_extract,
        ):
            lbl.setText("-")
        self._evidence_view.clear()

    def _apply_override(self) -> None:
        if not self._selected_key:
            return
        chipset_id = self._chipset_combo.currentData()
        if not chipset_id:
            return
        self._identifier.set_manual_override(
            self._selected_key, chipset_id, note=self._override_note.text().strip() or None
        )
        self.manual_override_changed.emit()

    def _clear_override(self) -> None:
        if not self._selected_key:
            return
        self._identifier.clear_manual_override(self._selected_key)
        self.manual_override_changed.emit()

    def _check_extraction_capability(self) -> None:
        if not self._selected_key:
            QMessageBox.information(self, "Extraction Check", "Select a connected USB device first.")
            return
        pair = next(((d, i) for d, i in self._entries if d.device_key == self._selected_key), None)
        if not pair:
            return
        dev, ident = pair
        cap = self._protocols.probe_device(dev, ident)
        QMessageBox.information(
            self,
            "Read-Only Extraction Capability",
            f"Adapter: {cap.adapter_name}\n"
            f"Protocol: {cap.protocol_name}\n"
            f"Read-Only: {cap.read_only}\n"
            f"Verified: {cap.is_verified}\n"
            f"Extraction Available: {cap.can_extract}\n\n"
            f"{cap.message}",
        )
