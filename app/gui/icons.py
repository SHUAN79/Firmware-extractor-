"""Minimal crisp inline SVG icons for PySide6 navigation (zero external asset dependencies)."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_PATHS: dict[str, str] = {
    "dashboard": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    "devices": '<path d="M12 2v14"/><path d="M8 6l4-4 4 4"/><circle cx="12" cy="19" r="2.5"/><path d="M7 11v2a5 5 0 0 0 10 0v-2"/><circle cx="7" cy="9.5" r="1.2"/><rect x="15.8" y="8.3" width="2.4" height="2.4"/>',
    "analyzer": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/><path d="M8 11h6"/><path d="M11 8v6"/>',
    "backups": '<path d="M4 6a2 2 0 0 1 2-2h9l5 5v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M8 4v5h7V4"/><rect x="8" y="14" width="8" height="6" rx="1"/>',
    "database": '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.8"/><path d="M4.5 5.5v6.5c0 1.55 3.36 2.8 7.5 2.8s7.5-1.25 7.5-2.8V5.5"/><path d="M4.5 12v6.5c0 1.55 3.36 2.8 7.5 2.8s7.5-1.25 7.5-2.8V12"/>',
    "logs": '<path d="M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/><path d="M8 9h8"/><path d="M8 13h8"/><path d="M8 17h5"/>',
    "settings": '<circle cx="12" cy="12" r="3.2"/><path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1L7 17M17 7l2.1-2.1"/>',
}


def make_icon(name: str, color: str = "#9BA7B4", active_color: str = "#2F81F7", size: int = 18) -> QIcon:
    """Render a crisp dual-state (normal/checked) QIcon from an inline SVG definition."""
    body = _PATHS.get(name, _PATHS["logs"])
    icon = QIcon()
    for state_color, mode in ((color, QIcon.State.Off), (active_color, QIcon.State.On)):
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'fill="none" stroke="{state_color}" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
        )
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        pm = QPixmap(QSize(size, size))
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        renderer.render(painter)
        painter.end()
        icon.addPixmap(pm, QIcon.Mode.Normal, mode)
    return icon
