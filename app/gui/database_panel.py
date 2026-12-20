"""Chipset and USB Database viewer panel."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.device_identifier import DeviceIdentifier


class DatabasePanel(QWidget):
    """Searchable viewer for chipset_database.json and usb_database.json."""

    def __init__(self, identifier: DeviceIdentifier, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._identifier = identifier

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Chipset Database")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Verified vendor IDs and research targets. Unverified entries never assert extraction support."
        )
        subtitle.setObjectName("PageSubtitle")
        tbox.addWidget(title)
        tbox.addWidget(subtitle)
        header.addLayout(tbox, 1)

        btn_reload = QPushButton("Reload JSON Databases")
        btn_reload.clicked.connect(self.reload_data)
        header.addWidget(btn_reload)
        root.addLayout(header)

        search_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter chipsets by name, manufacturer, family, or notes...")
        self._search.textChanged.connect(self._populate_chipsets)
        search_row.addWidget(self._search)
        root.addLayout(search_row)

        tabs = QTabWidget()

        self._chipset_table = QTableWidget(0, 6)
        self._chipset_table.setHorizontalHeaderLabels(
            ["Chipset", "Manufacturer", "Family", "Status", "Protocol Verified", "Notes"]
        )
        self._chipset_table.setAlternatingRowColors(True)
        self._chipset_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._chipset_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabs.addTab(self._chipset_table, "Chipsets")

        self._vendor_table = QTableWidget(0, 5)
        self._vendor_table.setHorizontalHeaderLabels(
            ["Vendor ID", "Vendor Name", "Identity Level", "Verification", "Suspected Family"]
        )
        self._vendor_table.setAlternatingRowColors(True)
        self._vendor_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._vendor_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabs.addTab(self._vendor_table, "USB Vendors")

        self._device_table = QTableWidget(0, 5)
        self._device_table.setHorizontalHeaderLabels(
            ["VID:PID", "Product Label", "Chipset ID", "Mode", "Verification"]
        )
        self._device_table.setAlternatingRowColors(True)
        self._device_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._device_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabs.addTab(self._device_table, "Verified USB Devices")

        root.addWidget(tabs, 1)
        self._populate_all()

    def reload_data(self) -> None:
        self._identifier.reload()
        self._populate_all()

    def _populate_all(self) -> None:
        self._populate_chipsets(self._search.text())
        vendors = self._identifier.vendors
        self._vendor_table.setRowCount(len(vendors))
        for row, v in enumerate(vendors):
            self._vendor_table.setItem(row, 0, QTableWidgetItem(v.vendor_id))
            self._vendor_table.setItem(row, 1, QTableWidgetItem(v.vendor_name))
            self._vendor_table.setItem(row, 2, QTableWidgetItem(v.identity_level))
            self._vendor_table.setItem(row, 3, QTableWidgetItem(v.verification_status))
            self._vendor_table.setItem(row, 4, QTableWidgetItem(v.suspected_chipset_family or "-"))

        usb_devs = self._identifier.usb_devices
        self._device_table.setRowCount(len(usb_devs))
        for row, d in enumerate(usb_devs):
            self._device_table.setItem(row, 0, QTableWidgetItem(f"{d.vendor_id}:{d.product_id}"))
            self._device_table.setItem(row, 1, QTableWidgetItem(d.product_label))
            self._device_table.setItem(row, 2, QTableWidgetItem(d.chipset_id or "-"))
            self._device_table.setItem(row, 3, QTableWidgetItem(d.operating_mode))
            self._device_table.setItem(row, 4, QTableWidgetItem(d.verification_status))

    def _populate_chipsets(self, query: str = "") -> None:
        items = self._identifier.search_chipsets(query)
        self._chipset_table.setRowCount(len(items))
        for row, cs in enumerate(items):
            self._chipset_table.setItem(row, 0, QTableWidgetItem(cs.chipset_name))
            self._chipset_table.setItem(row, 1, QTableWidgetItem(cs.manufacturer))
            self._chipset_table.setItem(row, 2, QTableWidgetItem(cs.family))
            self._chipset_table.setItem(row, 3, QTableWidgetItem(cs.verification_status))
            self._chipset_table.setItem(
                row, 4, QTableWidgetItem("Yes" if cs.extraction_protocol_verified else "No")
            )
            self._chipset_table.setItem(row, 5, QTableWidgetItem(cs.notes))
