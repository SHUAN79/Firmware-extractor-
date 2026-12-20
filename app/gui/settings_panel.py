"""Settings and USB backend diagnostics panel."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core.usb_manager import USBBackendStatus


class SettingsPanel(QWidget):
    """Runtime settings for auto-refresh interval, backup root, and backend diagnostics."""

    auto_refresh_changed = Signal(bool, int)
    backup_dir_changed = Signal(str)
    recheck_backend_requested = Signal()

    def __init__(
        self,
        backup_root: Path,
        auto_refresh_enabled: bool = True,
        interval_seconds: int = 3,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        subtitle = QLabel("USB polling behavior, backup location, and libusb diagnostics.")
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        usb_box = QGroupBox("USB Auto-Refresh")
        uform = QFormLayout(usb_box)
        self._chk_auto = QCheckBox("Automatically refresh USB devices")
        self._chk_auto.setChecked(auto_refresh_enabled)
        self._chk_auto.toggled.connect(self._emit_refresh_settings)
        self._spin_interval = QSpinBox()
        self._spin_interval.setRange(1, 60)
        self._spin_interval.setValue(interval_seconds)
        self._spin_interval.setSuffix(" s")
        self._spin_interval.valueChanged.connect(self._emit_refresh_settings)
        uform.addRow(self._chk_auto)
        uform.addRow("Polling Interval:", self._spin_interval)
        root.addWidget(usb_box)

        bak_box = QGroupBox("Storage Paths")
        bform = QFormLayout(bak_box)
        row = QHBoxLayout()
        self._backup_edit = QLineEdit(str(backup_root))
        self._backup_edit.setReadOnly(True)
        btn_browse = QPushButton("Change...")
        btn_browse.clicked.connect(self._pick_backup_dir)
        row.addWidget(self._backup_edit, 1)
        row.addWidget(btn_browse)
        bform.addRow("Backup Directory:", row)
        root.addWidget(bak_box)

        diag_box = QGroupBox("libusb / PyUSB Backend Diagnostics")
        dform = QFormLayout(diag_box)
        self._lbl_pyusb = QLabel("-")
        self._lbl_backend = QLabel("-")
        self._lbl_lib = QLabel("-")
        self._lbl_msg = QLabel("-")
        self._lbl_msg.setWordWrap(True)
        dform.addRow("PyUSB Installed:", self._lbl_pyusb)
        dform.addRow("Backend Name:", self._lbl_backend)
        dform.addRow("Library Path:", self._lbl_lib)
        dform.addRow("Status Message:", self._lbl_msg)
        btn_check = QPushButton("Recheck Backend")
        btn_check.clicked.connect(self.recheck_backend_requested.emit)
        dform.addRow(btn_check)
        root.addWidget(diag_box)

        root.addStretch(1)

    def _emit_refresh_settings(self) -> None:
        self.auto_refresh_changed.emit(self._chk_auto.isChecked(), self._spin_interval.value())

    def _pick_backup_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, "Select Backup Directory", self._backup_edit.text()
        )
        if selected:
            self._backup_edit.setText(selected)
            self.backup_dir_changed.emit(selected)

    def update_backend_status(self, status: USBBackendStatus) -> None:
        self._lbl_pyusb.setText("Yes" if status.pyusb_installed else "No")
        self._lbl_backend.setText(
            f"{status.backend_name} ({'ready' if status.backend_available else 'unavailable'})"
        )
        self._lbl_lib.setText(status.library_path or "System default")
        self._lbl_msg.setText(status.message)
