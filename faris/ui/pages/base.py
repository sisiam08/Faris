"""Base class and small helpers shared by workspace pages."""
from __future__ import annotations

from PySide6.QtWidgets import QLayout, QVBoxLayout, QWidget


class Page(QWidget):
    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(parent)
        self.main_window = window

    def refresh(self) -> None:
        pass

    def shutdown(self) -> None:
        pass


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        else:
            child = item.layout()
            if child is not None:
                clear_layout(child)


def page_body_layout(page: QWidget) -> QVBoxLayout:
    lay = QVBoxLayout(page)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    return lay
