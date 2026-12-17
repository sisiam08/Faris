"""Honest placeholder workspace for capabilities that arrive in later phases.
Shows what is stored locally right now (real SQLite counts) and says plainly
that the workspace itself is not implemented yet."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea,
                               QVBoxLayout, QWidget)

from faris.ui.pages.base import Page
from faris.ui.widgets import Badge, Card, EmptyState


class PlaceholderPage(Page):
    def __init__(self, window, *, key: str, icon_name: str, phase: str,
                 summary: str, planned: list[str], stats: list[tuple[str, str]],
                 parent: QWidget | None = None):
        super().__init__(window, parent)
        self.key = key
        self.icon_name = icon_name
        self.stats = stats

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)

        tokens = self.main_window.palette_tokens
        banner = Card(primary=True)
        brow = QHBoxLayout()
        badge = Badge(f"NOT IMPLEMENTED YET · {phase.upper()}", "warn")
        brow.addWidget(badge)
        brow.addStretch(1)
        banner.body.addLayout(brow)
        title = QLabel(summary)
        title.setObjectName("CardHint")
        title.setWordWrap(True)
        banner.body.addWidget(title)
        lay.addWidget(banner)

        plan_card = Card("Planned in this workspace")
        for item in planned:
            row = QHBoxLayout()
            row.setSpacing(10)
            dot = QLabel("◆")
            dot.setObjectName("Bullet")
            lbl = QLabel(item)
            lbl.setObjectName("RowLabel")
            lbl.setWordWrap(True)
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(lbl, 1)
            plan_card.body.addLayout(row)
        lay.addWidget(plan_card)

        self._stat_labels: dict[str, QLabel] = {}
        if stats:
            store_card = Card("Stored locally now",
                              "Real counts from the SQLite database — nothing here is simulated.")
            for label, sql in stats:
                row = QHBoxLayout()
                left = QLabel(label)
                left.setObjectName("RowValue")
                value = QLabel("0")
                value.setObjectName("RowLabel")
                row.addWidget(left)
                row.addStretch(1)
                row.addWidget(value)
                self._stat_labels[sql] = value
                store_card.body.addLayout(row)
            lay.addWidget(store_card)

        self._empty = EmptyState(
            icon_name, f"{phase} workspace",
            "This page is intentionally empty until it is built — no sample "
            "data and no simulated features.", color=tokens.accent)
        self._empty.setMinimumHeight(190)
        lay.addWidget(self._empty)
        lay.addStretch(1)

        scroll.setWidget(body)
        root.addWidget(scroll)
        self.refresh()

    def apply_palette(self, tokens) -> None:
        self._empty.set_icon_color(tokens.accent)

    def refresh(self) -> None:
        store = self.main_window.store
        for sql, value_label in self._stat_labels.items():
            try:
                with store._lock:
                    row = store.conn.execute(sql).fetchone()
                value_label.setText(str(row[0] if row else 0))
            except Exception:  # noqa: BLE001
                value_label.setText("—")
