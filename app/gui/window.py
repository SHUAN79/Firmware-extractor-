"""Main PySide6 application window wiring all 7 navigation panels to core ASFE services."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from app import __app_name__, __short_name__, __version__
from app.core.backup_manager import BackupManager
from app.core.device_identifier import DeviceIdentifier
from app.core.firmware_analyzer import FirmwareAnalyzer
from app.core.logger import LogEntry, add_log_listener, get_recent_logs, remove_log_listener
from app.core.protocol_manager import ProtocolManager
from app.core.usb_manager import USBManager
from app.gui.backup_panel import BackupPanel
from app.gui.dashboard import DashboardPanel
from app.gui.database_panel import DatabasePanel
from app.gui.device_panel import DevicePanel
from app.gui.firmware_panel import FirmwarePanel
from app.gui.icons import make_icon
from app.gui.logs_panel import LogsPanel
from app.gui.settings_panel import SettingsPanel


class MainWindow(QMainWindow):
    """Primary desktop window for AS Firmware Extractor."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} ({__short_name__}) v{__version__}")
        self.resize(1280, 780)

        # Shared core services (GUI strictly delegates to core layer).
        self._usb = USBManager()
        self._identifier = DeviceIdentifier()
        self._protocols = ProtocolManager()
        self._analyzer = FirmwareAnalyzer()
        self._backups = BackupManager()

        self._build_ui()
        add_log_listener(self._on_log_entry)

        # Automatic USB device polling timer.
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(3000)
        self._poll_timer.timeout.connect(self.refresh_devices)
        self._poll_timer.start()

        self._recheck_backend()
        self.refresh_devices()
        self.refresh_backups()
        self._dashboard.set_events(get_recent_logs(limit=25))

    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar navigation (7 sections)
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(0, 18, 0, 12)
        sb_layout.setSpacing(2)

        brand_box = QVBoxLayout()
        brand_box.setContentsMargins(16, 0, 16, 16)
        brand_title = QLabel("ASFE")
        brand_title.setObjectName("BrandTitle")
        brand_sub = QLabel(f"Firmware Research Toolkit v{__version__}")
        brand_sub.setObjectName("BrandSubtitle")
        brand_box.addWidget(brand_title)
        brand_box.addWidget(brand_sub)
        sb_layout.addLayout(brand_box)

        self._stack = QStackedWidget()
        self._dashboard = DashboardPanel()
        self._device_panel = DevicePanel(self._identifier, self._protocols)
        self._firmware_panel = FirmwarePanel(self._analyzer, self._backups)
        self._backup_panel = BackupPanel(self._backups)
        self._database_panel = DatabasePanel(self._identifier)
        self._logs_panel = LogsPanel()
        self._settings_panel = SettingsPanel(self._backups.backup_root)

        pages = [
            ("Dashboard", "dashboard", self._dashboard),
            ("Connected Devices", "devices", self._device_panel),
            ("Firmware Analyzer", "analyzer", self._firmware_panel),
            ("Backup Manager", "backups", self._backup_panel),
            ("Chipset Database", "database", self._database_panel),
            ("Logs", "logs", self._logs_panel),
            ("Settings", "settings", self._settings_panel),
        ]

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []

        for idx, (label, icon_key, widget) in enumerate(pages):
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavButton")
            btn.setIcon(make_icon(icon_key))
            btn.setIconSize(QSize(18, 18))
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, i=idx: self._stack.setCurrentIndex(i))
            self._nav_group.addButton(btn, idx)
            self._nav_buttons.append(btn)
            sb_layout.addWidget(btn)
            self._stack.addWidget(widget)

        sb_layout.addStretch(1)
        read_only_badge = QLabel("READ-ONLY MODE")
        read_only_badge.setStyleSheet(
            "color: #2EA043; font-size: 11px; font-weight: 700; padding: 8px 16px;"
        )
        sb_layout.addWidget(read_only_badge)

        self._nav_buttons[0].setChecked(True)
        root.addWidget(sidebar)
        root.addWidget(self._stack, 1)
        self.setCentralWidget(central)

        # Status bar
        status = QStatusBar()
        self._status_label = QLabel("Ready.")
        status.addWidget(self._status_label)
        self.setStatusBar(status)

        # Signal wiring
        self._dashboard.refresh_requested.connect(self.refresh_devices)
        self._dashboard.open_devices_requested.connect(lambda: self._navigate(1))
        self._dashboard.open_analyzer_requested.connect(lambda: self._navigate(2))
        self._device_panel.refresh_requested.connect(self.refresh_devices)
        self._device_panel.manual_override_changed.connect(self.refresh_devices)
        self._firmware_panel.backup_created.connect(self.refresh_backups)
        self._backup_panel.backups_changed.connect(self.refresh_backups)
        self._settings_panel.auto_refresh_changed.connect(self._on_auto_refresh_changed)
        self._settings_panel.backup_dir_changed.connect(self._on_backup_dir_changed)
        self._settings_panel.recheck_backend_requested.connect(self._recheck_backend)

    def _navigate(self, index: int) -> None:
        self._nav_buttons[index].setChecked(True)
        self._stack.setCurrentIndex(index)

    def refresh_devices(self) -> None:
        devices, diff = self._usb.scan_with_diff(raise_on_error=False)
        entries = []
        for dev in devices:
            ident = self._protocols.enrich_identification(dev, self._identifier.identify(dev))
            entries.append((dev, ident))

        err = self._usb.last_error
        self._dashboard.update_devices(entries, usb_error=err)
        self._device_panel.update_devices(entries, usb_error=err)

        if err:
            self._status_label.setText(f"USB backend issue: {err}")
        elif diff.connected or diff.disconnected:
            self._status_label.setText(
                f"USB updated: +{len(diff.connected)} connected, -{len(diff.disconnected)} disconnected "
                f"({len(entries)} active)."
            )
        else:
            self._status_label.setText(f"USB scan complete: {len(entries)} device(s) connected.")

    def refresh_backups(self) -> None:
        records = self._backup_panel.refresh()
        self._dashboard.update_backups(records)

    def _recheck_backend(self) -> None:
        status = self._usb.get_backend_status(refresh=True)
        self._settings_panel.update_backend_status(status)

    def _on_auto_refresh_changed(self, enabled: bool, interval_seconds: int) -> None:
        self._poll_timer.setInterval(interval_seconds * 1000)
        if enabled:
            self._poll_timer.start()
        else:
            self._poll_timer.stop()

    def _on_backup_dir_changed(self, new_dir: str) -> None:
        self._backups = BackupManager(backup_root=Path(new_dir))
        self._backup_panel.set_backup_manager(self._backups)
        self._firmware_panel._backup_manager = self._backups
        self.refresh_backups()

    def _on_log_entry(self, entry: LogEntry) -> None:
        self._dashboard.append_event(entry)
        self._logs_panel.append_entry(entry)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._poll_timer.stop()
        remove_log_listener(self._on_log_entry)
        super().closeEvent(event)
