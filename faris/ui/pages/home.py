"""Home dashboard: holographic AI core, real runtime state and real SQLite data."""
from __future__ import annotations

import datetime as _dt

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import (QBoxLayout, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from faris.system_metrics import SystemMetrics, format_rate
from faris.ui.ai_core import STATE_LABELS, AiCore
from faris.ui.pages.base import Page, clear_layout
from faris.ui.widgets import (Badge, Card, ResponsiveGrid, SectionTitle,
                              StatTile, repolish)
from faris.voice import ptt as ptt_mod
from faris.voice.stt import faster_whisper_available
from faris.voice.tts import sapi_available


class MetricBar(QWidget):
    """Thin luminous meter used by the system vitals panel."""

    def __init__(self, color: str | None = None, color2: str | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._value = 0.0
        self._color = color or "#38D9FF"
        self._color2 = color2 or self._color
        self.setFixedHeight(6)
        self.setMinimumWidth(90)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_colors(self, color: str, color2: str | None = None) -> None:
        self._color = color
        self._color2 = color2 or color
        self.update()

    def set_value(self, value: float) -> None:
        value = max(0.0, min(1.0, float(value)))
        if abs(value - self._value) < 0.002:
            return
        self._value = value
        self.update()

    @property
    def value(self) -> float:
        return self._value

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = r.height() / 2.0
        track = QColor(self._color)
        track.setAlpha(26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, radius, radius)
        if self._value > 0.005:
            fill = QRectF(r.left(), r.top(), max(r.height(), r.width() * self._value), r.height())
            grad = QLinearGradient(fill.topLeft(), fill.topRight())
            c1 = QColor(self._color)
            c2 = QColor(self._color2)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            p.setBrush(grad)
            p.drawRoundedRect(fill, radius, radius)
        p.end()


class _MetricRow(QWidget):
    def __init__(self, label: str, color: str, color2: str | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.name = QLabel(label)
        self.name.setObjectName("MetricName")
        self.value = QLabel("Sampling…")
        self.value.setObjectName("MetricValue")
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.name)
        top.addStretch(1)
        top.addWidget(self.value)
        self.bar = MetricBar(color, color2)
        lay.addLayout(top)
        lay.addWidget(self.bar)


class HomePage(Page):
    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._closing = False
        self._metrics = SystemMetrics()
        self._cpu_ready = False
        self._net_ready = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("PageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("PageBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(26, 22, 26, 28)
        lay.setSpacing(16)

        # ── hero HUD panel ────────────────────────────────────────────────
        self.hero_card = Card(primary=True)
        self.hero_card.body.setContentsMargins(24, 22, 24, 22)
        self.hero_card.body.setSpacing(0)
        self.hero_columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.hero_columns.setSpacing(20)

        # identity / greeting / quick actions
        left = QWidget()
        left.setMinimumWidth(300)
        llay = QVBoxLayout(left)
        llay.setContentsMargins(0, 0, 0, 0)
        llay.setSpacing(8)
        kicker_row = QHBoxLayout()
        kicker_row.setSpacing(8)
        kicker_row.addWidget(SectionTitle("FARIS // AI COMMAND CENTER"))
        kicker_row.addStretch(1)
        kicker_row.addWidget(Badge("LOCAL-FIRST", "local"))
        llay.addLayout(kicker_row)
        self.greeting_label = QLabel("Welcome back.")
        self.greeting_label.setObjectName("HeroHeading")
        self.greeting_label.setWordWrap(True)
        self.hero_sub = QLabel(
            "Your local intelligence core. Nothing leaves this device until "
            "you enable a provider.")
        self.hero_sub.setObjectName("HeroSub")
        self.hero_sub.setWordWrap(True)
        self.core_state_label = QLabel("IDLE — CORE STANDBY")
        self.core_state_label.setObjectName("CoreStateLabel")
        self.core_state_label.setProperty("state", "idle")
        self.core_detail_label = QLabel("Awaiting your next instruction.")
        self.core_detail_label.setObjectName("CardHint")
        self.core_detail_label.setWordWrap(True)
        llay.addWidget(self.greeting_label)
        llay.addWidget(self.hero_sub)
        llay.addSpacing(2)
        llay.addWidget(self.core_state_label)
        llay.addWidget(self.core_detail_label)
        llay.addSpacing(6)
        llay.addWidget(SectionTitle("Quick actions"))
        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        self.open_assistant_button = QPushButton("Open Assistant")
        self.open_assistant_button.setObjectName("PrimaryButton")
        self.open_assistant_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_assistant_button.setToolTip("Focus the chat composer (Ctrl+K)")
        self.open_assistant_button.clicked.connect(self.main_window.focus_assistant)
        self.new_chat_button = QPushButton("New chat")
        self.new_chat_button.setObjectName("GhostButton")
        self.new_chat_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_chat_button.clicked.connect(self.main_window.new_conversation)
        quick_row.addWidget(self.open_assistant_button)
        quick_row.addWidget(self.new_chat_button)
        quick_row.addStretch(1)
        llay.addLayout(quick_row)
        quick_row2 = QHBoxLayout()
        quick_row2.setSpacing(8)
        self.settings_button = QPushButton("Settings")
        self.settings_button.setObjectName("GhostButton")
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.clicked.connect(
            lambda: self.main_window.navigate_to("settings"))
        quick_row2.addWidget(self.settings_button)
        quick_row2.addStretch(1)
        llay.addLayout(quick_row2)
        llay.addSpacing(4)
        clock_row = QHBoxLayout()
        clock_row.setSpacing(10)
        self.time_label = QLabel("--:--:--")
        self.time_label.setObjectName("ClockValue")
        self.date_label = QLabel("—")
        self.date_label.setObjectName("Muted")
        clock_row.addWidget(self.time_label)
        clock_row.addWidget(self.date_label, 0, Qt.AlignmentFlag.AlignBottom)
        clock_row.addStretch(1)
        llay.addLayout(clock_row)
        llay.addStretch(1)

        # holographic core
        core_wrap = QWidget()
        cv = QVBoxLayout(core_wrap)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(4)
        cv.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tokens = self.main_window.palette_tokens
        self.core = AiCore(tokens)
        self.core.setMinimumSize(420, 420)
        self.core.setMaximumSize(900, 900)
        self.core.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        cv.addWidget(self.core, 0, Qt.AlignmentFlag.AlignHCenter)
        core_caption = QLabel("PARTICLE INTELLIGENCE CLOUD // LIVE")
        core_caption.setObjectName("SectionTitle")
        core_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cv.addWidget(core_caption)

        # system vitals
        self.vitals_panel = QFrame()
        self.vitals_panel.setObjectName("SubPanel")
        self.vitals_panel.setMinimumWidth(236)
        self.vitals_panel.setSizePolicy(QSizePolicy.Policy.Expanding,
                                        QSizePolicy.Policy.Maximum)
        vl = QVBoxLayout(self.vitals_panel)
        vl.setContentsMargins(14, 12, 14, 12)
        vl.setSpacing(9)
        vl.addWidget(SectionTitle("System vitals"))
        self.metric_rows: dict[str, _MetricRow] = {}
        for key, label, color, color2 in (
                ("cpu", "CPU LOAD", tokens.accent, tokens.accent_2),
                ("ram", "MEMORY", tokens.accent_2, tokens.accent),
                ("net", "NETWORK", tokens.success, tokens.accent)):
            row = _MetricRow(label, color, color2)
            self.metric_rows[key] = row
            vl.addWidget(row)
        self.metrics_note = QLabel("Live readings from this device.")
        self.metrics_note.setObjectName("Faint")
        self.metrics_note.setWordWrap(True)
        vl.addWidget(self.metrics_note)
        line = QFrame()
        line.setObjectName("HudLine")
        line.setFixedHeight(1)
        vl.addWidget(line)
        vl.addWidget(SectionTitle("Runtime"))
        self.provider_summary = QLabel("Provider · checking")
        self.provider_summary.setObjectName("RowValue")
        self.voice_summary = QLabel("Voice · idle")
        self.voice_summary.setObjectName("RowValue")
        vl.addWidget(self.provider_summary)
        vl.addWidget(self.voice_summary)
        vl.addStretch(1)

        self.hero_columns.addWidget(left, 9)
        self.hero_columns.addWidget(core_wrap, 20, Qt.AlignmentFlag.AlignVCenter)
        self.hero_columns.addWidget(self.vitals_panel, 9)
        self.hero_card.body.addLayout(self.hero_columns)
        lay.addWidget(self.hero_card)

        # ── workspace telemetry tiles ─────────────────────────────────────
        lay.addWidget(SectionTitle("Workspace telemetry // local data"))
        self.grid = ResponsiveGrid(150, 12)
        self.tiles = {}
        for key, label in (
            ("conversations", "Conversations"),
            ("messages", "Messages"),
            ("tasks", "Open tasks"),
            ("notes", "Notes"),
            ("memory", "Memory items"),
            ("vocab", "Vocabulary words"),
            ("events", "Activity events"),
        ):
            tile = StatTile(label, "0")
            self.tiles[key] = tile
            self.grid.add_widget(tile)
        lay.addWidget(self.grid)

        # ── today + recent activity ───────────────────────────────────────
        self.today_columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.today_columns.setSpacing(14)
        self.today_card = Card(
            "Today",
            "Open tasks and active notes from your local database.")
        self.today_rows = QVBoxLayout()
        self.today_rows.setSpacing(7)
        self.today_card.body.addLayout(self.today_rows)
        self.activity_card = Card("Recent activity")
        self.activity_rows = QVBoxLayout()
        self.activity_rows.setSpacing(7)
        self.activity_card.body.addLayout(self.activity_rows)
        self.today_columns.addWidget(self.today_card, 1)
        self.today_columns.addWidget(self.activity_card, 1)
        lay.addLayout(self.today_columns)

        # ── provider + voice + conversations ──────────────────────────────
        self.top_columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.top_columns.setSpacing(14)
        self.provider_card = Card(
            "AI provider",
            "Only a provider you enable in Settings is ever contacted.")
        self.provider_rows = QVBoxLayout()
        self.provider_rows.setSpacing(8)
        self.provider_card.body.addLayout(self.provider_rows)
        self.manage_button = QPushButton("Manage providers")
        self.manage_button.setObjectName("GhostButton")
        self.manage_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.manage_button.clicked.connect(
            lambda: self.main_window.navigate_to("settings"))
        self.provider_card.body.addWidget(self.manage_button, 0,
                                          Qt.AlignmentFlag.AlignLeft)
        self.provider_card.body.addStretch(1)

        self.voice_card = Card(
            "Voice & microphone",
            "Local-first. The microphone is never opened on its own.")
        self.voice_rows: dict[str, QLabel] = {}
        for key, label in (("stt", "Speech recognition"), ("tts", "Speech output"),
                           ("ptt", "Push-to-talk hotkey"), ("mic", "Microphone")):
            row = QHBoxLayout()
            left_label = QLabel(label)
            left_label.setObjectName("RowValue")
            value = QLabel("—")
            value.setObjectName("RowLabel")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setWordWrap(True)
            row.addWidget(left_label, 1)
            row.addWidget(value, 2)
            self.voice_card.body.addLayout(row)
            self.voice_rows[key] = value
        self.voice_card.body.addStretch(1)

        self.conversations_card = Card("Recent conversations")
        self.conversation_rows = QVBoxLayout()
        self.conversation_rows.setSpacing(7)
        self.conversations_card.body.addLayout(self.conversation_rows)
        self.conversations_card.body.addStretch(1)

        self.top_columns.addWidget(self.provider_card, 1)
        self.top_columns.addWidget(self.voice_card, 1)
        self.top_columns.addWidget(self.conversations_card, 1)
        lay.addLayout(self.top_columns)
        lay.addStretch(1)

        scroll.setWidget(body)
        root.addWidget(scroll)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_clock)
        self._metrics_timer = QTimer(self)
        self._metrics_timer.setInterval(2000)
        self._metrics_timer.timeout.connect(self._refresh_metrics)

        self.refresh()

    # ── lifecycle ───────────────────────────────────────────────────────────
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._closing:
            return
        self._update_clock()
        self._refresh_metrics()
        if not self._clock_timer.isActive():
            self._clock_timer.start()
        if not self._metrics_timer.isActive():
            self._metrics_timer.start()
        self.core.set_animations_enabled(self.main_window.animations_enabled())

    def hideEvent(self, event) -> None:  # noqa: N802
        self._clock_timer.stop()
        self._metrics_timer.stop()
        super().hideEvent(event)

    def shutdown(self) -> None:
        self._closing = True
        self._clock_timer.stop()
        self._metrics_timer.stop()
        self.core.shutdown()

    # ── core state / theme / motion ─────────────────────────────────────────
    def set_core_state(self, state: str, detail: str = "") -> None:
        if state not in STATE_LABELS:
            state = "idle"
        tokens = self.main_window.palette_tokens
        self.core.set_tokens(tokens)
        self.core.set_state(state)
        tones = {"idle": tokens.accent, "listening": tokens.success,
                 "processing": tokens.accent, "speaking": tokens.accent,
                 "error": tokens.danger, "offline": tokens.text_faint}
        title, _core_detail = STATE_LABELS[state]
        label = title.upper()
        self.core_state_label.setText(
            f"{label} — {detail}" if detail else f"{label} — CORE {_default_word(state)}")
        self.core_state_label.setProperty("state", state)
        self.core_state_label.setStyleSheet("")
        repolish(self.core_state_label)
        defaults = {
            "idle": "Awaiting your next instruction.",
            "listening": "Listening for your voice.",
            "processing": "Working on your request…",
            "speaking": "Responding.",
            "error": "Something went wrong.",
            "offline": "Configure a provider in Settings to bring the core online.",
        }
        self.core_detail_label.setText(detail or defaults.get(state, ""))
        self._state_tone = tones.get(state, tokens.accent)

    def apply_palette(self, tokens) -> None:
        self.core.set_tokens(tokens)
        self.hero_card.refresh_style()
        for key, color, color2 in (
                ("cpu", tokens.accent, tokens.accent_2),
                ("ram", tokens.accent_2, tokens.accent),
                ("net", tokens.success, tokens.accent)):
            self.metric_rows[key].bar.set_colors(color, color2)

    def set_animations_enabled(self, enabled: bool) -> None:
        self.core.set_animations_enabled(enabled)
        self.hero_card.set_animations_enabled(enabled)

    # ── responsive columns ──────────────────────────────────────────────────
    def _apply_columns(self) -> None:
        width = self.width()
        hero_dir = (QBoxLayout.Direction.LeftToRight if width >= 900
                    else QBoxLayout.Direction.TopToBottom)
        self.hero_columns.setDirection(hero_dir)
        lower_dir = (QBoxLayout.Direction.LeftToRight if width >= 760
                     else QBoxLayout.Direction.TopToBottom)
        self.today_columns.setDirection(lower_dir)
        three_dir = (QBoxLayout.Direction.LeftToRight if width >= 1020
                     else QBoxLayout.Direction.TopToBottom)
        self.top_columns.setDirection(three_dir)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_columns()

    # ── data ────────────────────────────────────────────────────────────────
    def _scalar(self, sql: str) -> int:
        try:
            with self.main_window.store._lock:
                row = self.main_window.store.conn.execute(sql).fetchone()
            return int(row[0] or 0) if row else 0
        except Exception:  # noqa: BLE001
            return 0

    def _rows(self, sql: str, params: tuple = ()):
        try:
            with self.main_window.store._lock:
                return self.main_window.store.conn.execute(sql, params).fetchall()
        except Exception:  # noqa: BLE001
            return []

    def refresh(self) -> None:
        if self._closing:
            return
        self._apply_columns()
        self._update_clock()
        self._refresh_metrics()
        self.tiles["conversations"].set_value(self._scalar("SELECT COUNT(*) FROM conversations"))
        self.tiles["messages"].set_value(self._scalar("SELECT COUNT(*) FROM messages"))
        self.tiles["tasks"].set_value(self._scalar(
            "SELECT COUNT(*) FROM personal_tasks WHERE status='open'"))
        self.tiles["notes"].set_value(self._scalar(
            "SELECT COUNT(*) FROM notes WHERE archived=0"))
        self.tiles["memory"].set_value(self._scalar("SELECT COUNT(*) FROM memory_entities"))
        self.tiles["vocab"].set_value(self._scalar("SELECT COUNT(*) FROM vocab_words"))
        self.tiles["events"].set_value(self._scalar("SELECT COUNT(*) FROM audit_events"))
        self._refresh_providers()
        self._refresh_voice()
        self._refresh_today()
        self._refresh_activity()
        self._refresh_conversations()
        self._refresh_runtime_summary()

    def _update_clock(self) -> None:
        now = _dt.datetime.now()
        hour = now.hour
        if hour < 12:
            greeting = "Good morning."
        elif hour < 18:
            greeting = "Good afternoon."
        else:
            greeting = "Good evening."
        self.greeting_label.setText(greeting)
        self.time_label.setText(now.strftime("%H:%M:%S"))
        self.date_label.setText(now.strftime("%A, %d %B %Y"))

    def _refresh_metrics(self) -> None:
        if self._closing:
            return
        try:
            snap = self._metrics.sample()
        except Exception:  # noqa: BLE001
            snap = None
        cpu = getattr(snap, "cpu_percent", None)
        if cpu is None:
            if not self._cpu_ready:
                self.metric_rows["cpu"].value.setText("Sampling…")
                self.metric_rows["cpu"].bar.set_value(0.0)
        else:
            self._cpu_ready = True
            self.metric_rows["cpu"].value.setText(f"{cpu:.0f}%")
            self.metric_rows["cpu"].bar.set_value(cpu / 100.0)
        ram = getattr(snap, "ram_percent", None)
        if ram is None:
            self.metric_rows["ram"].value.setText("Unavailable")
            self.metric_rows["ram"].bar.set_value(0.0)
        else:
            used = getattr(snap, "ram_used_gb", None)
            total = getattr(snap, "ram_total_gb", None)
            used_text = f"{used:.1f}" if used is not None else "?"
            total_text = f"{total:.1f}" if total is not None else "?"
            self.metric_rows["ram"].value.setText(
                f"{used_text}/{total_text} GB · {ram:.0f}%")
            self.metric_rows["ram"].bar.set_value(ram / 100.0)
        down = getattr(snap, "net_down_bps", None)
        up = getattr(snap, "net_up_bps", None)
        if down is None or up is None:
            if not self._net_ready:
                self.metric_rows["net"].value.setText("Sampling…")
                self.metric_rows["net"].bar.set_value(0.0)
        else:
            self._net_ready = True
            self.metric_rows["net"].value.setText(
                f"↓ {format_rate(down)}  ↑ {format_rate(up)}")
            self.metric_rows["net"].bar.set_value(min(1.0, (down + up) / 1_000_000.0))
        source = getattr(snap, "source", "")
        self.metrics_note.setText(
            "Live local readings · network bar scale 1 MB/s"
            if source else "System metrics unavailable.")

    def _refresh_runtime_summary(self) -> None:
        configured = self.main_window.settings.configured_providers()
        if configured:
            self.provider_summary.setText(f"Provider · {configured[0].id} ({configured[0].model})")
        else:
            self.provider_summary.setText("Provider · none configured")
        assistant = getattr(self.main_window, "assistant_page", None)
        armed = bool(assistant and assistant.is_ptt_armed())
        self.voice_summary.setText(
            "Voice · push-to-talk armed" if armed else "Voice · idle (mic closed)")

    def _refresh_providers(self) -> None:
        clear_layout(self.provider_rows)
        configured = self.main_window.settings.configured_providers()
        if not configured:
            title = QLabel("No provider configured")
            title.setObjectName("RowLabel")
            hint = QLabel("Open Settings to connect a local model (Ollama, "
                          "LM Studio) or an external provider with your own "
                          "API key. Nothing is sent until you do.")
            hint.setObjectName("CardHint")
            hint.setWordWrap(True)
            self.provider_rows.addWidget(title)
            self.provider_rows.addWidget(hint)
            return
        for pr in configured:
            row = QHBoxLayout()
            name = QLabel(pr.id)
            name.setObjectName("RowLabel")
            model = QLabel(pr.model)
            model.setObjectName("RowValue")
            is_local = pr.local or pr.kind == "openai" and _is_loopback(pr.base_url)
            badge = Badge("Local" if is_local else "External",
                          "local" if is_local else "external")
            row.addWidget(name)
            row.addWidget(badge)
            row.addStretch(1)
            row.addWidget(model)
            self.provider_rows.addLayout(row)

    def _refresh_voice(self) -> None:
        assistant = getattr(self.main_window, "assistant_page", None)
        mic_active = bool(assistant and assistant.is_ptt_armed())
        self.voice_rows["stt"].setText(
            "Local Whisper installed" if faster_whisper_available()
            else "Not installed (optional)")
        self.voice_rows["tts"].setText(
            "Windows SAPI ready" if sapi_available() else "Not available")
        self.voice_rows["ptt"].setText(
            "Available (Ctrl+F9)" if ptt_mod.supported() else "Unavailable")
        self.voice_rows["mic"].setText(
            "Armed — hold hotkey" if mic_active else "Idle — never opened automatically")

    def _refresh_today(self) -> None:
        clear_layout(self.today_rows)
        open_tasks = self._rows(
            "SELECT title, priority, due_at FROM personal_tasks"
            " WHERE status='open' ORDER BY (due_at IS NULL), due_at, priority, created_at"
            " LIMIT 4")
        notes = self._rows(
            "SELECT title, body, updated_at FROM notes WHERE archived=0"
            " ORDER BY pinned DESC, updated_at DESC LIMIT 3")
        if not open_tasks and not notes:
            empty = QLabel("No open tasks or notes yet. Capture arrives in Phase 5.")
            empty.setObjectName("CardHint")
            empty.setWordWrap(True)
            self.today_rows.addWidget(empty)
            return
        if open_tasks:
            self.today_rows.addWidget(SectionTitle(f"Open tasks · {len(open_tasks)}"))
            for row in open_tasks:
                line = QHBoxLayout()
                bullet = QLabel("◆")
                bullet.setObjectName("Bullet")
                title = QLabel(str(row["title"])[:52])
                title.setObjectName("RowLabel")
                meta = QLabel(_task_meta(row["priority"], row["due_at"]))
                meta.setObjectName("Faint")
                line.addWidget(bullet)
                line.addWidget(title, 1)
                line.addWidget(meta)
                self.today_rows.addLayout(line)
        if notes:
            self.today_rows.addWidget(SectionTitle(f"Recent notes · {len(notes)}"))
            for row in notes:
                line = QHBoxLayout()
                bullet = QLabel("❖")
                bullet.setObjectName("Bullet")
                label = str(row["title"] or (row["body"] or "")[:40] or "Untitled note")
                title = QLabel(label[:54])
                title.setObjectName("RowLabel")
                meta = QLabel(str(row["updated_at"] or "")[:10])
                meta.setObjectName("Faint")
                line.addWidget(bullet)
                line.addWidget(title, 1)
                line.addWidget(meta)
                self.today_rows.addLayout(line)

    def _refresh_activity(self) -> None:
        clear_layout(self.activity_rows)
        rows = self.main_window.store.audit_recent(8)
        if not rows:
            empty = QLabel("No activity recorded yet.")
            empty.setObjectName("CardHint")
            self.activity_rows.addWidget(empty)
            return
        for r in rows:
            row = QHBoxLayout()
            dot = QLabel("▸")
            dot.setObjectName("Bullet")
            kind = QLabel(str(r["kind"]))
            kind.setObjectName("RowLabel")
            detail = QLabel(str(r["detail"] or "")[:56])
            detail.setObjectName("RowValue")
            ts = QLabel(str(r["ts"])[11:16])
            ts.setObjectName("Faint")
            row.addWidget(dot)
            row.addWidget(kind)
            row.addWidget(detail, 1)
            row.addWidget(ts)
            self.activity_rows.addLayout(row)

    def _refresh_conversations(self) -> None:
        clear_layout(self.conversation_rows)
        rows = self._rows(
            "SELECT c.id, c.title, c.updated_at,"
            " (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) AS n"
            " FROM conversations c ORDER BY c.updated_at DESC LIMIT 5")
        if not rows:
            empty = QLabel("No conversations yet. Start one in Assistant.")
            empty.setObjectName("CardHint")
            empty.setWordWrap(True)
            self.conversation_rows.addWidget(empty)
            return
        for r in rows:
            row = QHBoxLayout()
            title = QLabel(str(r["title"] or "Untitled")[:44])
            title.setObjectName("RowLabel")
            count = QLabel(f"{r['n']} msg")
            count.setObjectName("RowValue")
            row.addWidget(title, 1)
            row.addWidget(count)
            self.conversation_rows.addLayout(row)


def _default_word(state: str) -> str:
    return {"idle": "STANDBY", "listening": "LISTENING", "processing": "THINKING",
            "speaking": "SPEAKING", "error": "FAULT", "offline": "OFFLINE"}.get(
                state, "STANDBY")


def _task_meta(priority, due_at) -> str:
    try:
        p = int(priority or 2)
    except Exception:  # noqa: BLE001
        p = 2
    label = {1: "HIGH", 2: "MED", 3: "LOW"}.get(p, "MED")
    if due_at:
        return f"{label} · {str(due_at)[:10]}"
    return label


def _is_loopback(base_url: str) -> bool:
    from urllib.parse import urlparse
    host = (urlparse(base_url or "").hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")
