"""Activity page: the real append-only audit trail from SQLite."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QScrollArea,
                               QStackedWidget, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from faris.ui import icons
from faris.ui.pages.base import Page
from faris.ui.widgets import EmptyState, IconButton


class ActivityPage(Page):
    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(window, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        head = QHBoxLayout()
        self.summary = QLabel("")
        self.summary.setObjectName("Muted")
        head.addWidget(self.summary)
        head.addStretch(1)
        tokens = self.main_window.palette_tokens
        self.refresh_button = IconButton(
            "refresh", "Refresh audit trail", tokens.text_muted)
        self.refresh_button.clicked.connect(self.refresh)
        head.addWidget(self.refresh_button)
        root.addLayout(head)

        self.stack = QStackedWidget()
        self.table = QTableWidget(0, 4)
        self.table.setObjectName("AuditTable")
        self.table.setAccessibleName("Audit trail events")
        self.table.setHorizontalHeaderLabels(["Time", "Event", "Actor", "Detail"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.empty = EmptyState(
            "activity", "No activity recorded yet",
            "Actions you take in FARIS are recorded here: conversations, "
            "settings changes, and (later) tool calls.", color=tokens.accent)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)
        root.addWidget(self.stack, 1)
        self.refresh()

    def apply_palette(self, tokens) -> None:
        self.refresh_button.set_icon_color(tokens.text_muted)
        self.empty.set_icon_color(tokens.accent)

    @staticmethod
    def _short_ts(ts: str) -> str:
        if not ts:
            return ""
        try:
            return ts[:10] + " " + ts[11:19]
        except Exception:  # noqa: BLE001
            return ts[:19]

    def refresh(self) -> None:
        rows = self.main_window.store.audit_recent(200)
        self.summary.setText(f"{len(rows)} recorded event{'s' if len(rows) != 1 else ''} · newest first")
        if not rows:
            self.stack.setCurrentWidget(self.empty)
            return
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            vals = [self._short_ts(row["ts"]), row["kind"], row["actor"],
                    row["detail"] or ""]
            for c, text in enumerate(vals):
                item = QTableWidgetItem(str(text))
                if c == 0:
                    item.setForeground(Qt.GlobalColor.gray)
                self.table.setItem(r, c, item)
        self.table.resizeRowsToContents()
        self.stack.setCurrentWidget(self.table)
