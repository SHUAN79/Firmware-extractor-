"""Desktop GUI theme tokens and Qt Style Sheet (QSS) for AS Firmware Extractor."""

from __future__ import annotations

# Design language:
# - Dark charcoal background (#111419)
# - Deep navy panels (#161C26 / #1B2330)
# - Electric blue accent (#2F81F7)
# - Subtle slate borders (#283244)
# - Minimal technical typography, no unnecessary gradients.

COLORS = {
    "bg_root": "#111419",
    "bg_sidebar": "#0D1117",
    "bg_panel": "#161C26",
    "bg_panel_alt": "#1B2330",
    "bg_input": "#0F141D",
    "border": "#283244",
    "border_strong": "#3B4B66",
    "accent": "#2F81F7",
    "accent_hover": "#4493F8",
    "accent_dim": "#1A355C",
    "text_primary": "#E6EDF3",
    "text_secondary": "#9BA7B4",
    "text_muted": "#6E7B8A",
    "ok": "#2EA043",
    "warn": "#D29922",
    "error": "#F85149",
}

QSS = f"""
QWidget {{
    background-color: {COLORS['bg_root']};
    color: {COLORS['text_primary']};
    font-family: "Segoe UI", "Inter", "Consolas", sans-serif;
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background-color: {COLORS['bg_root']};
}}

#Sidebar {{
    background-color: {COLORS['bg_sidebar']};
    border-right: 1px solid {COLORS['border']};
}}

#BrandTitle {{
    color: {COLORS['text_primary']};
    font-size: 16px;
    font-weight: 700;
    letter-spacing: 0.5px;
    background: transparent;
}}

#BrandSubtitle {{
    color: {COLORS['text_muted']};
    font-size: 11px;
    background: transparent;
}}

QPushButton#NavButton {{
    background-color: transparent;
    color: {COLORS['text_secondary']};
    border: none;
    border-left: 3px solid transparent;
    border-radius: 0px;
    text-align: left;
    padding: 10px 16px;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#NavButton:hover {{
    background-color: {COLORS['bg_panel']};
    color: {COLORS['text_primary']};
}}

QPushButton#NavButton:checked {{
    background-color: {COLORS['bg_panel']};
    color: {COLORS['text_primary']};
    border-left: 3px solid {COLORS['accent']};
    font-weight: 600;
}}

QFrame#Card, QGroupBox {{
    background-color: {COLORS['bg_panel']};
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
}}

QGroupBox {{
    margin-top: 10px;
    padding-top: 14px;
    font-weight: 600;
    color: {COLORS['text_secondary']};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: {COLORS['bg_panel']};
}}

QLabel {{
    background: transparent;
}}

QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {COLORS['text_primary']};
}}

QLabel#PageSubtitle {{
    font-size: 12px;
    color: {COLORS['text_secondary']};
}}

QLabel#MetricValue {{
    font-size: 22px;
    font-weight: 700;
    color: {COLORS['text_primary']};
}}

QLabel#MetricLabel {{
    font-size: 11px;
    font-weight: 600;
    color: {COLORS['text_muted']};
    text-transform: uppercase;
}}

QPushButton {{
    background-color: {COLORS['bg_panel_alt']};
    color: {COLORS['text_primary']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 4px;
    padding: 6px 14px;
    font-weight: 500;
}}

QPushButton:hover {{
    border-color: {COLORS['accent']};
    background-color: {COLORS['accent_dim']};
}}

QPushButton:disabled {{
    color: {COLORS['text_muted']};
    border-color: {COLORS['border']};
    background-color: {COLORS['bg_panel']};
}}

QPushButton#PrimaryButton {{
    background-color: {COLORS['accent']};
    border: 1px solid {COLORS['accent']};
    color: #FFFFFF;
    font-weight: 600;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {COLORS['accent_hover']};
}}

QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
    background-color: {COLORS['bg_input']};
    border: 1px solid {COLORS['border']};
    border-radius: 4px;
    padding: 5px 8px;
    color: {COLORS['text_primary']};
    selection-background-color: {COLORS['accent']};
}}

QPlainTextEdit#MonoView, QTextEdit#MonoView {{
    font-family: "Cascadia Code", "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 12px;
}}

QTableWidget {{
    background-color: {COLORS['bg_panel']};
    alternate-background-color: {COLORS['bg_panel_alt']};
    border: 1px solid {COLORS['border']};
    border-radius: 4px;
    gridline-color: {COLORS['border']};
    selection-background-color: {COLORS['accent_dim']};
    selection-color: {COLORS['text_primary']};
}}

QHeaderView::section {{
    background-color: {COLORS['bg_sidebar']};
    color: {COLORS['text_secondary']};
    border: none;
    border-bottom: 1px solid {COLORS['border']};
    border-right: 1px solid {COLORS['border']};
    padding: 6px 8px;
    font-weight: 600;
    font-size: 12px;
}}

QTabWidget::pane {{
    border: 1px solid {COLORS['border']};
    background-color: {COLORS['bg_panel']};
    border-radius: 4px;
}}

QTabBar::tab {{
    background-color: {COLORS['bg_sidebar']};
    color: {COLORS['text_secondary']};
    border: 1px solid {COLORS['border']};
    border-bottom: none;
    padding: 7px 14px;
    margin-right: 2px;
}}

QTabBar::tab:selected {{
    background-color: {COLORS['bg_panel']};
    color: {COLORS['text_primary']};
    border-top: 2px solid {COLORS['accent']};
}}

QStatusBar {{
    background-color: {COLORS['bg_sidebar']};
    border-top: 1px solid {COLORS['border']};
    color: {COLORS['text_secondary']};
    font-size: 12px;
}}

QScrollBar:vertical {{
    background: {COLORS['bg_sidebar']};
    width: 10px;
}}

QScrollBar::handle:vertical {{
    background: {COLORS['border_strong']};
    border-radius: 4px;
    min-height: 24px;
}}
"""


def status_color(status_key: str) -> str:
    mapping = {
        "connected": COLORS["ok"],
        "verified": COLORS["ok"],
        "supported": COLORS["ok"],
        "high": COLORS["ok"],
        "manual": COLORS["accent"],
        "medium": COLORS["warn"],
        "low": COLORS["warn"],
        "uncertain": COLORS["warn"],
        "unsupported": COLORS["warn"],
        "disconnected": COLORS["error"],
        "error": COLORS["error"],
        "unknown": COLORS["text_muted"],
    }
    return mapping.get(status_key.lower(), COLORS["text_secondary"])
