"""FARIS desktop entry point."""
from __future__ import annotations

import sys

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication


def create_application(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv) if argv is not None else sys.argv)
        app.setStyle("Fusion")
    app.setApplicationName("FARIS")
    app.setApplicationDisplayName("FARIS")
    app.setOrganizationName("FARIS")
    families = set(QFontDatabase.families())
    family = "Segoe UI Variable Text"
    if family not in families:
        family = "Segoe UI" if "Segoe UI" in families else app.font().family()
    font = QFont(family)
    font.setPointSizeF(10.0)
    app.setFont(font)
    return app


def run(argv: list[str] | None = None) -> int:
    # Imported lazily so `faris --version` and the headless CLI work without Qt.
    from faris.ui.window import MainWindow

    app = create_application(argv)
    window = MainWindow()
    window.show()
    return int(app.exec())
