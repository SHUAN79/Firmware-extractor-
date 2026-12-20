"""Live diagnostic Logs panel with level filter, text search, and export."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.logger import LogEntry, clear_memory_logs, get_log_file_path, get_recent_logs


class LogsPanel(QWidget):
    """Displays structured ASFE events and rotating log file path."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = QHBoxLayout()
        tbox = QVBoxLayout()
        title = QLabel("Logs")
        title.setObjectName("PageTitle")
        subtitle = QLabel(f"Diagnostic log file: {get_log_file_path()}")
        subtitle.setObjectName("PageSubtitle")
        tbox.addWidget(title)
        tbox.addWidget(subtitle)
        header.addLayout(tbox, 1)

        btn_export = QPushButton("Export Logs")
        btn_export.clicked.connect(self._export_logs)
        btn_clear = QPushButton("Clear View")
        btn_clear.clicked.connect(self._clear_logs)
        header.addWidget(btn_clear)
        header.addWidget(btn_export)
        root.addLayout(header)

        filters = QHBoxLayout()
        filters.addWidget(QLabel("Level:"))
        self._level_combo = QComboBox()
        self._level_combo.addItems(["ALL", "INFO", "WARNING", "ERROR"])
        self._level_combo.currentTextChanged.connect(self.refresh)
        filters.addWidget(self._level_combo)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search log messages...")
        self._search.textChanged.connect(self.refresh)
        filters.addWidget(self._search, 1)
        root.addLayout(filters)

        self._view = QPlainTextEdit()
        self._view.setObjectName("MonoView")
        self._view.setReadOnly(True)
        root.addWidget(self._view, 1)
        self.refresh()

    def refresh(self) -> None:
        lvl = self._level_combo.currentText()
        q = self._search.text().strip().lower()
        entries = get_recent_logs(limit=500, level=lvl)
        if q:
            entries = [e for e in entries if q in e.message.lower() or q in e.logger_name.lower()]
        self._view.setPlainText("\n".join(e.format_line() for e in entries))
        sb = self._view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def append_entry(self, entry: LogEntry) -> None:
        lvl = self._level_combo.currentText()
        if lvl != "ALL" and entry.level != lvl:
            return
        q = self._search.text().strip().lower()
        if q and q not in entry.message.lower() and q not in entry.logger_name.lower():
            return
        self._view.appendPlainText(entry.format_line())

    def _clear_logs(self) -> None:
        clear_memory_logs()
        self._view.clear()

    def _export_logs(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Log View", "asfe_logs.txt", "Text Files (*.txt);;All Files (*)"
        )
        if not path:
            return
        Path(path).write_text(self._view.toPlainText(), encoding="utf-8")
        QMessageBox.information(self, "Logs Exported", f"Saved logs to:\n{path}")
