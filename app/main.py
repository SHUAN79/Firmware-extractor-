"""Desktop GUI entrypoint for AS Firmware Extractor (ASFE)."""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        sys.stderr.write(
            "PySide6 is not installed in this environment.\n"
            "Install desktop dependencies on Windows 10/11 with:\n"
            "  pip install -r requirements.txt\n"
            "Or run the CLI directly:\n"
            "  python -m app.cli --help\n"
        )
        return 1

    from app import __app_name__, __version__
    from app.core.logger import setup_logging
    from app.gui.theme import QSS
    from app.gui.window import MainWindow

    setup_logging()
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName(__app_name__)
    qt_app.setApplicationVersion(__version__)
    qt_app.setStyleSheet(QSS)

    window = MainWindow()
    window.show()
    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
