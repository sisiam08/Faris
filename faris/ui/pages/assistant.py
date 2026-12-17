"""Assistant workspace: conversation list, streaming transcript, composer,
provider status and push-to-talk controls. All slow work runs in
ChatTurnWorker threads; this widget only renders state."""
from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from faris.store import new_id, now_iso
from faris.ui import icons
from faris.ui.ai_core import AI_STATES, STATE_LABELS
from faris.ui.pages.base import Page, clear_layout
from faris.ui.voice_visualizer import VoiceVisualizer
from faris.ui.widgets import (Badge, Card, EmptyState, IconButton, StatusPill,
                              TypingIndicator, VoiceWave, repolish)
from faris.ui.workers import ChatTurnWorker
from faris.voice import ptt as ptt_mod
from faris.voice.activity import TTS, MicrophoneSource, VoiceActivityBus
from faris.voice.stt import faster_whisper_available
from faris.voice.tts import WindowsSapiTTS, sapi_available

log = logging.getLogger("faris.ui.assistant")


class MessageBubble(QFrame):
    def __init__(self, role: str, text: str = "", *, error: bool = False,
                 color: str | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.role = "error" if error else role
        self.setObjectName({"user": "UserBubble", "assistant": "AssistantBubble",
                            "error": "ErrorBubble"}.get(self.role, "AssistantBubble"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(4)
        role_row = QHBoxLayout()
        role_row.setContentsMargins(0, 0, 0, 0)
        role_row.setSpacing(6)
        self.role_label = QLabel({"user": "YOU", "assistant": "FARIS",
                                  "error": "ERROR"}.get(self.role, self.role.upper()))
        self.role_label.setObjectName("BubbleRole")
        self.typing = TypingIndicator(color)
        role_row.addWidget(self.role_label)
        role_row.addWidget(self.typing)
        role_row.addStretch(1)
        self.text_label = QLabel(text)
        self.text_label.setObjectName("BubbleText")
        self.text_label.setWordWrap(True)
        self.text_label.setTextFormat(Qt.TextFormat.PlainText)
        self.text_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.text_label.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Minimum)
        lay.addLayout(role_row)
        lay.addWidget(self.text_label)

    def set_text(self, text: str) -> None:
        self.text_label.setText(text)

    def append_text(self, chunk: str) -> None:
        self.text_label.setText(self.text_label.text() + chunk)

    def text(self) -> str:
        return self.text_label.text()

    def start_streaming(self) -> None:
        self.typing.start("dots")

    def finish_streaming(self) -> None:
        self.typing.stop()

    def set_streaming_text(self, text: str) -> None:
        self.text_label.setText(text)
        if self.typing.isVisible() and self.typing._mode != "cursor":
            self.typing.set_mode("cursor")

    def set_animations_enabled(self, enabled: bool) -> None:
        self.typing.set_animations_enabled(enabled)

    def set_typing_color(self, color: str) -> None:
        self.typing.set_color(color)

    def set_error(self, message: str) -> None:
        self.role = "error"
        self.setObjectName("ErrorBubble")
        self.role_label.setText("ERROR")
        self.typing.stop()
        self.set_text(message)
        repolish(self)


class AssistantPage(Page):
    pttState = Signal(bool)
    busyChanged = Signal(bool)
    historyChanged = Signal()
    turnFailed = Signal()
    audioLevel = Signal(str, float)
    speakingChanged = Signal(bool)
    ttsFinished = Signal(bool)

    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(window, parent)
        self.conversation_id: str | None = None
        self._workers: list[ChatTurnWorker] = []
        self._busy = False
        self._closing = False
        self._streaming_bubble: MessageBubble | None = None
        self._streaming_text = ""
        self._bubbles: list[tuple[QWidget, MessageBubble]] = []
        self._ptt: ptt_mod.PushToTalk | None = None
        self._ptt_held = False
        self._mic = None
        self._last_reply = ""
        self._speaking = False
        self._tts_thread: threading.Thread | None = None
        self._visual_state = "idle"
        self._animations_enabled = bool(self.main_window.animations_enabled())
        self._tokens = self.main_window.palette_tokens
        self._bus = VoiceActivityBus()
        self._unsubscribe_bus = self._bus.subscribe(self._on_bus_event)
        self._build()
        self.ttsFinished.connect(self._on_tts_finished)
        self.refresh()

    # ── construction ────────────────────────────────────────────────────────
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(16)

        # conversation list
        self.list_panel = QFrame()
        self.list_panel.setObjectName("ChatListPanel")
        self.list_panel.setFixedWidth(238)
        lplay = QVBoxLayout(self.list_panel)
        lplay.setContentsMargins(10, 12, 10, 10)
        lplay.setSpacing(8)
        head = QHBoxLayout()
        head.setContentsMargins(4, 0, 0, 0)
        title = QLabel("CONVERSATIONS")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.new_button = IconButton(
            "plus", "New conversation (Ctrl+N)", self._tokens.text_muted)
        self.new_button.clicked.connect(self.new_conversation)
        head.addWidget(self.new_button)
        lplay.addLayout(head)
        self.chat_list = QListWidget()
        self.chat_list.setObjectName("ChatList")
        self.chat_list.setAccessibleName("Conversation history")
        self.chat_list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.chat_list.currentItemChanged.connect(self._on_conversation_selected)
        lplay.addWidget(self.chat_list, 1)
        root.addWidget(self.list_panel)

        # main column
        main = QVBoxLayout()
        main.setSpacing(10)
        header = QHBoxLayout()
        self.conv_title = QLabel("New conversation")
        self.conv_title.setObjectName("CardTitle")
        header.addWidget(self.conv_title, 1)
        self.provider_badge = Badge("No provider", "warn")
        header.addWidget(self.provider_badge)
        main.addLayout(header)

        self.notice = QFrame()
        self.notice.setObjectName("NoticeCard")
        nlay = QHBoxLayout(self.notice)
        nlay.setContentsMargins(14, 10, 14, 10)
        nlay.setSpacing(10)
        self.notice_label = QLabel(
            "No AI provider is configured. Open Settings to add a local model "
            "or your own API key — nothing is sent until you do.")
        self.notice_label.setObjectName("NoticeText")
        self.notice_label.setWordWrap(True)
        nlay.addWidget(self.notice_label, 1)
        self.open_settings_button = QPushButton("Open Settings")
        self.open_settings_button.setObjectName("LinkButton")
        self.open_settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_settings_button.clicked.connect(
            lambda: self.main_window.navigate_to("settings"))
        nlay.addWidget(self.open_settings_button)
        main.addWidget(self.notice)

        # persistent holographic voice stage (stays visible with transcripts)
        self.voice_stage_card = Card(primary=True)
        self.voice_stage_card.body.setContentsMargins(16, 12, 16, 12)
        self.voice_stage_card.body.setSpacing(6)
        stage_head = QHBoxLayout()
        stage_head.setSpacing(8)
        stage_head.addWidget(QLabel("VOICE LINK // LIVE VISUAL"))
        stage_head.itemAt(0).widget().setObjectName("SectionTitle")
        stage_head.addStretch(1)
        self.visualizer_state_label = QLabel("IDLE")
        self.visualizer_state_label.setObjectName("CoreStateLabel")
        self.visualizer_state_label.setProperty("state", "idle")
        stage_head.addWidget(self.visualizer_state_label)
        self.voice_stage_card.body.addLayout(stage_head)
        self.visualizer = VoiceVisualizer(self._tokens)
        self.visualizer.setMinimumHeight(300)
        self.visualizer.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Expanding)
        self.voice_stage_card.body.addWidget(self.visualizer, 1)
        main.addWidget(self.voice_stage_card, 0)

        self.transcript_scroll = QScrollArea()
        self.transcript_scroll.setObjectName("Transcript")
        self.transcript_scroll.setWidgetResizable(True)
        self.transcript_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.transcript_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("TranscriptBody")
        self.transcript_layout = QVBoxLayout(body)
        self.transcript_layout.setContentsMargins(2, 4, 8, 8)
        self.transcript_layout.setSpacing(10)
        self.empty_state = EmptyState(
            "assistant", "Ask FARIS anything",
            "Replies stream from the provider you configured. Conversations "
            "stay in your local SQLite database.", color=self._tokens.accent)
        self.empty_state.setSizePolicy(QSizePolicy.Policy.Expanding,
                                       QSizePolicy.Policy.Expanding)
        self.empty_state.text_label.setMinimumHeight(48)
        self.transcript_layout.addWidget(self.empty_state, 1)
        self.messages_layout = QVBoxLayout()
        self.messages_layout.setSpacing(10)
        self.transcript_layout.addLayout(self.messages_layout)
        self.transcript_layout.addStretch(1)
        self.transcript_scroll.setWidget(body)
        main.addWidget(self.transcript_scroll, 1)

        # composer
        self.composer_wrap = QFrame()
        self.composer_wrap.setObjectName("ComposerWrap")
        self.composer_wrap.setProperty("active", "false")
        composer_wrap = self.composer_wrap
        clay = QHBoxLayout(composer_wrap)
        clay.setContentsMargins(12, 8, 10, 8)
        clay.setSpacing(8)
        self.composer = QPlainTextEdit()
        self.composer.setObjectName("Composer")
        self.composer.setPlaceholderText(
            "Message FARIS…  Enter to send · Shift+Enter for a new line")
        self.composer.setAccessibleName("Message FARIS")
        self.composer.setFixedHeight(44)
        self.composer_wrap.setSizePolicy(QSizePolicy.Policy.Expanding,
                                         QSizePolicy.Policy.Fixed)
        self.composer.installEventFilter(self)
        clay.addWidget(self.composer, 1)
        self.send_button = QPushButton()
        self.send_button.setObjectName("PrimaryButton")
        self.send_button.setFixedSize(38, 38)
        self.send_button.setIcon(icons.icon("arrow-up", self._tokens.on_accent, 18))
        self.send_button.setIconSize(QSize(18, 18))
        self.send_button.setToolTip("Send (Enter)")
        self.send_button.setAccessibleName("Send message")
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.clicked.connect(self.send_message)
        clay.addWidget(self.send_button, 0, Qt.AlignmentFlag.AlignBottom)
        main.addWidget(composer_wrap)

        # footer: provider + voice
        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.voice_wave = VoiceWave(self._tokens.accent)
        footer.addWidget(self.voice_wave)
        self.provider_status_label = QLabel("")
        self.provider_status_label.setObjectName("Muted")
        footer.addWidget(self.provider_status_label)
        self.voice_status_label = QLabel("")
        self.voice_status_label.setObjectName("Muted")
        footer.addWidget(self.voice_status_label)
        footer.addStretch(1)
        self.mic_label = QLabel("Mic: idle")
        self.mic_label.setObjectName("Faint")
        footer.addWidget(self.mic_label)
        self.speak_button = QPushButton("Speak reply")
        self.speak_button.setObjectName("GhostButton")
        self.speak_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speak_button.setToolTip(
            "Speak the last assistant reply aloud through the Windows voice "
            "with a real audio-level animation.")
        self.speak_button.clicked.connect(self.speak_last_reply)
        footer.addWidget(self.speak_button)
        self.ptt_button = QPushButton("Push-to-talk: off")
        self.ptt_button.setObjectName("GhostButton")
        self.ptt_button.setCheckable(True)
        self.ptt_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ptt_button.setIcon(icons.icon("mic", self._tokens.text_muted, 16))
        self.ptt_button.setToolTip(
            "Arm the global push-to-talk hotkey (Ctrl+F9). The microphone is "
            "only used while you hold it, and only when you turn this on.")
        self.ptt_button.toggled.connect(self._toggle_ptt)
        footer.addWidget(self.ptt_button)
        main.addLayout(footer)
        root.addLayout(main, 1)

    # ── keyboard ────────────────────────────────────────────────────────────
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.composer:
            if event.type() == QEvent.Type.KeyPress:
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                        event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                    self.send_message()
                    return True
            elif event.type() == QEvent.Type.FocusIn:
                self._set_composer_active(True)
            elif event.type() == QEvent.Type.FocusOut:
                self._set_composer_active(False)
        return super().eventFilter(obj, event)

    def _set_composer_active(self, active: bool) -> None:
        self.composer_wrap.setProperty("active", "true" if active else "false")
        repolish(self.composer_wrap)

    # ── theme / motion ──────────────────────────────────────────────────────
    def apply_palette(self, tokens) -> None:
        self._tokens = tokens
        self.new_button.set_icon_color(tokens.text_muted)
        self.voice_wave.set_color(tokens.accent)
        self.send_button.setIcon(icons.icon("arrow-up", tokens.on_accent, 18))
        ptt_color = tokens.accent if self.is_ptt_armed() else tokens.text_muted
        self.ptt_button.setIcon(icons.icon("mic", ptt_color, 16))
        self.visualizer.set_tokens(tokens)
        self.voice_stage_card.refresh_style()
        for _wrapper, bubble in self._bubbles:
            bubble.set_typing_color(tokens.accent)
        self.empty_state.set_icon_color(tokens.accent)

    def set_animations_enabled(self, enabled: bool) -> None:
        self._animations_enabled = bool(enabled)
        self.voice_wave.set_animations_enabled(enabled)
        self.visualizer.set_animations_enabled(enabled)
        self.voice_stage_card.set_animations_enabled(enabled)
        for _wrapper, bubble in self._bubbles:
            bubble.set_animations_enabled(enabled)

    def _update_wave(self) -> None:
        wit = getattr(self.main_window, "ai_state", "idle")
        if self._closing:
            state = "idle"
        elif self._busy:
            state = "processing"
        elif self._speaking:
            state = "speaking"
        elif self._mic is not None or self._ptt_held:
            state = "listening"
        elif wit in ("error", "offline"):
            state = wit
        else:
            state = "idle"
        self.voice_wave.set_state(state)

    # ── visual state / levels ───────────────────────────────────────────────
    def set_visual_state(self, state: str) -> None:
        if state not in AI_STATES:
            state = "idle"
        self._visual_state = state
        self.visualizer.set_state(state)
        title, _detail = STATE_LABELS[state]
        self.visualizer_state_label.setText(title)
        self.visualizer_state_label.setProperty("state", state)
        self.visualizer_state_label.setStyleSheet("")
        repolish(self.visualizer_state_label)
        self._update_wave()

    def visualizer_state(self) -> str:
        return self._visual_state

    def set_audio_level(self, level: float) -> None:
        try:
            level = max(0.0, min(1.0, float(level)))
        except Exception:  # noqa: BLE001
            level = 0.0
        self.visualizer.set_level(level)
        self.voice_wave.set_level(level)

    def _on_bus_event(self, source: str, level: float) -> None:
        if self._closing:
            return
        try:
            self.audioLevel.emit(str(source), float(level))
        except RuntimeError:
            pass

    def focus_composer(self) -> None:
        self.composer.setFocus()

    # ── responsive ──────────────────────────────────────────────────────────
    def set_compact(self, compact: bool) -> None:
        self.list_panel.setVisible(not compact)

    # ── provider / voice status ─────────────────────────────────────────────
    def _provider_info(self):
        return self.main_window.settings.configured_providers()

    def _update_provider_state(self) -> None:
        configured = self._provider_info()
        if not configured:
            self.notice.setVisible(True)
            self.provider_badge.setText("No provider")
            self.provider_badge.set_kind("warn")
            self.provider_status_label.setText("No provider configured")
            self.provider_status_label.setToolTip("")
            return
        self.notice.setVisible(False)
        pr = configured[0]
        is_local = pr.local or _is_loopback(pr.base_url)
        scope = "Local" if is_local else "External"
        self.provider_badge.setText(f"{scope} · {pr.id}")
        self.provider_badge.set_kind("local" if is_local else "external")
        mode = ("local — nothing leaves this device"
                if is_local else "external — requests go to " + (pr.base_url or "your provider"))
        self.provider_status_label.setText(
            f"{pr.id} · {pr.model} · {'local' if is_local else 'external'}")
        self.provider_status_label.setToolTip(
            f"{pr.id} · {pr.model} · {mode}"
            + (f" · fallback: {', '.join(p.id for p in configured[1:])}" if len(configured) > 1 else ""))

    def _update_voice_status(self) -> None:
        stt_ready = faster_whisper_available()
        tts_ready = sapi_available()
        self.voice_status_label.setText(
            f"STT: {'Whisper' if stt_ready else 'off'} · TTS: {'SAPI' if tts_ready else 'off'}")
        self.voice_status_label.setToolTip(
            "Local Whisper installed" if stt_ready else
            "Local Whisper is not installed (optional)")
        self.ptt_button.setEnabled(ptt_mod.supported())
        if not ptt_mod.supported():
            self.ptt_button.setToolTip("Global hotkey is only available on Windows")
        self._update_controls()

    def _update_controls(self) -> None:
        configured = bool(self._provider_info())
        self.send_button.setEnabled(configured and not self._busy)
        self.send_button.setIcon(icons.icon(
            "arrow-up", self.main_window.palette_tokens.on_accent, 18))
        can_speak = (bool(self._last_reply) and sapi_available()
                     and not self._speaking and not self._busy and not self._closing)
        self.speak_button.setEnabled(can_speak)
        self._update_wave()

    # ── refresh / history ───────────────────────────────────────────────────
    def refresh(self) -> None:
        self._update_provider_state()
        self._update_voice_status()
        self._update_controls()
        self._load_conversations()
        self.empty_state.setVisible(not self._bubbles)
        self.set_visual_state(getattr(self.main_window, "ai_state", "idle"))
        self._update_wave()

    def _load_conversations(self) -> None:
        store = self.main_window.store
        try:
            with store._lock:
                rows = store.conn.execute(
                    "SELECT id, title FROM conversations ORDER BY updated_at DESC"
                ).fetchall()
        except Exception:  # noqa: BLE001
            rows = []
        self.chat_list.blockSignals(True)
        self.chat_list.clear()
        for r in rows:
            title = (r["title"] or "Untitled conversation").replace("\n", " ")
            item = QListWidgetItem(title[:34] + ("…" if len(title) > 34 else ""))
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            item.setToolTip(title)
            self.chat_list.addItem(item)
            if r["id"] == self.conversation_id:
                self.chat_list.setCurrentItem(item)
        self.chat_list.blockSignals(False)

    def _on_conversation_selected(self, current, previous) -> None:
        if current is None or self._busy:
            if previous is not None and self._busy:
                self.chat_list.blockSignals(True)
                self.chat_list.setCurrentItem(previous)
                self.chat_list.blockSignals(False)
            return
        cid = current.data(Qt.ItemDataRole.UserRole)
        if cid != self.conversation_id:
            self.load_conversation(cid)

    def load_conversation(self, conversation_id: str) -> None:
        if self._busy:
            return
        store = self.main_window.store
        try:
            with store._lock:
                conv = store.conn.execute(
                    "SELECT id, title FROM conversations WHERE id=?",
                    (conversation_id,)).fetchone()
                rows = store.conn.execute(
                    "SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id",
                    (conversation_id,)).fetchall()
        except Exception:  # noqa: BLE001
            conv, rows = None, []
        if conv is None:
            return
        self.conversation_id = conversation_id
        self.conv_title.setText(conv["title"] or "Untitled conversation")
        self._clear_transcript()
        for r in rows:
            if r["role"] in ("user", "assistant"):
                self._add_bubble(r["role"], r["content"] or "")
                if r["role"] == "assistant" and (r["content"] or "").strip():
                    self._last_reply = r["content"] or ""
        self._update_controls()
        self.chat_list.blockSignals(True)
        for i in range(self.chat_list.count()):
            it = self.chat_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == conversation_id:
                self.chat_list.setCurrentItem(it)
                break
        self.chat_list.blockSignals(False)
        QTimer.singleShot(0, self._scroll_to_bottom)

    def new_conversation(self) -> None:
        if self._busy:
            return
        self.conversation_id = None
        self.conv_title.setText("New conversation")
        self._clear_transcript()
        self._update_controls()
        self.chat_list.blockSignals(True)
        self.chat_list.clearSelection()
        self.chat_list.setCurrentItem(None)
        self.chat_list.blockSignals(False)
        self.focus_composer()

    def _ensure_conversation(self, text: str) -> str:
        if self.conversation_id:
            return self.conversation_id
        cid = new_id("c")
        title = " ".join(text.split())[:48] or "New conversation"
        now = now_iso()
        store = self.main_window.store
        with store._lock:
            store.conn.execute(
                "INSERT INTO conversations(id, title, created_at, updated_at) VALUES (?,?,?,?)",
                (cid, title, now, now))
            store.conn.commit()
        self.conversation_id = cid
        self.conv_title.setText(title)
        self._load_conversations()
        return cid

    # ── transcript ──────────────────────────────────────────────────────────
    def _clear_transcript(self) -> None:
        for wrapper, _bubble in self._bubbles:
            wrapper.setParent(None)
            wrapper.deleteLater()
        self._bubbles.clear()
        self._streaming_bubble = None
        self._streaming_text = ""
        self._last_reply = ""
        self.empty_state.setVisible(True)

    def _add_bubble(self, role: str, text: str, *,
                    streaming: bool = False) -> MessageBubble:
        self.empty_state.setVisible(False)
        wrapper = QWidget()
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        bubble = MessageBubble(role, text, color=self._tokens.accent)
        bubble.set_animations_enabled(self._animations_enabled)
        if streaming:
            bubble.start_streaming()
        if role == "user":
            bubble.setMaximumWidth(540)
            bubble.setMinimumWidth(240)
            row.addStretch(1)
            row.addWidget(bubble)
        else:
            bubble.setMaximumWidth(640)
            bubble.setMinimumWidth(420)
            row.addWidget(bubble, 1)
        self.messages_layout.addWidget(wrapper)
        self._bubbles.append((wrapper, bubble))
        self._scroll_to_bottom()
        QTimer.singleShot(0, self._scroll_to_bottom)
        return bubble

    def _scroll_to_bottom(self) -> None:
        if self._closing:
            return
        sb = self.transcript_scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def transcript_bubbles(self) -> list[MessageBubble]:
        return [b for _w, b in self._bubbles]

    # ── sending / streaming ─────────────────────────────────────────────────
    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._update_controls()
        self.chat_list.setEnabled(not busy)
        self.new_button.setEnabled(not busy)
        self.busyChanged.emit(busy)

    def send_message(self) -> None:
        text = self.composer.toPlainText().strip()
        if not text or self._busy or self._closing:
            return
        if not self._provider_info():
            self._update_provider_state()
            return
        router = self.main_window.build_router()
        if router is None or not getattr(router, "configured", True):
            self._update_provider_state()
            return
        cid = self._ensure_conversation(text)
        self.composer.clear()
        self._add_bubble("user", text)
        self._streaming_text = ""
        self._streaming_bubble = self._add_bubble("assistant", "", streaming=True)
        self._set_busy(True)
        worker = ChatTurnWorker(
            router, str(self.main_window.store.path), cid, text,
            system_prompt=self.main_window.system_prompt(),
            history_limit=self.main_window.settings.history_limit)
        worker.delta.connect(self._on_delta)
        worker.finished.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.done.connect(self._on_done)
        self._workers.append(worker)
        worker.start()

    @Slot(str)
    def _on_delta(self, chunk: str) -> None:
        if self._closing:
            return
        self._streaming_text += chunk
        if self._streaming_bubble is not None:
            self._streaming_bubble.set_streaming_text(self._streaming_text)
            self._scroll_to_bottom()

    @Slot(str, str)
    def _on_finished(self, reply: str, provider: str) -> None:
        if self._closing:
            return
        final_text = reply or self._streaming_text
        if self._streaming_bubble is not None:
            self._streaming_bubble.set_text(final_text)
            self._streaming_bubble.finish_streaming()
            self._scroll_to_bottom()
        if final_text and final_text.strip():
            self._last_reply = final_text
            self._update_controls()

    @Slot(str, str)
    def _on_failed(self, kind: str, message: str) -> None:
        if self._closing:
            return
        if self._streaming_bubble is not None:
            self._streaming_bubble.set_error(
                f"This turn could not be completed ({kind}). {message}")
        else:
            self._add_bubble("error", f"This turn could not be completed ({kind}). {message}")
        self.turnFailed.emit()

    @Slot()
    def _on_done(self) -> None:
        worker = self.sender()
        if isinstance(worker, ChatTurnWorker) and worker in self._workers:
            self._workers.remove(worker)
        if self._streaming_bubble is not None:
            self._streaming_bubble.finish_streaming()
        self._streaming_bubble = None
        self._streaming_text = ""
        if self._closing:
            return
        self._set_busy(False)
        self._load_conversations()
        self.main_window.refresh_status()
        self.historyChanged.emit()

    # ── push-to-talk ────────────────────────────────────────────────────────
    def is_ptt_armed(self) -> bool:
        return self._ptt is not None

    def _on_hotkey(self, pressed: bool) -> None:
        self._on_ptt_state(pressed)

    def _toggle_ptt(self, checked: bool) -> None:
        if self._closing:
            return
        if checked:
            if not ptt_mod.supported():
                self.ptt_button.blockSignals(True)
                self.ptt_button.setChecked(False)
                self.ptt_button.blockSignals(False)
                return
            ptt = ptt_mod.PushToTalk(
                on_press=lambda: self._on_hotkey(True),
                on_release=lambda: self._on_hotkey(False))
            if not ptt.start():
                self.ptt_button.blockSignals(True)
                self.ptt_button.setChecked(False)
                self.ptt_button.blockSignals(False)
                return
            self._ptt = ptt
            self._ptt_held = False
            self.ptt_button.setText("Push-to-talk: on")
            self.mic_label.setText("Mic: armed (hold Ctrl+F9)")
            self.ptt_button.setIcon(icons.icon("mic", self._tokens.accent, 16))
        else:
            was_active = self._mic is not None or self._ptt_held
            if self._ptt is not None:
                try:
                    self._ptt.stop()
                except Exception:  # noqa: BLE001
                    pass
                self._ptt = None
            self._stop_mic()
            self._ptt_held = False
            self.ptt_button.setText("Push-to-talk: off")
            self.mic_label.setText("Mic: idle")
            self.ptt_button.setIcon(icons.icon("mic", self._tokens.text_muted, 16))
            self._update_voice_status()
            if was_active:
                self.pttState.emit(False)
        self._update_wave()
        self.main_window.refresh_status()

    def _stop_mic(self) -> None:
        mic, self._mic = self._mic, None
        if mic is not None:
            try:
                mic.stop()
            except Exception:  # noqa: BLE001
                log.exception("microphone stop failed")

    @Slot(bool)
    def _on_ptt_state(self, pressed: bool) -> None:
        if self._closing or self._ptt is None:
            return
        if pressed:
            if self._mic is not None:
                return
            try:
                mic = MicrophoneSource(bus=self._bus)
                started = bool(mic.start())
            except Exception:  # noqa: BLE001
                log.exception("could not start microphone capture")
                mic, started = None, False
            if not started:
                self._mic = None
                self._ptt_held = False
                self.mic_label.setText("Mic: unavailable — check the input device")
                self._update_wave()
                return
            self._mic = mic
            self._ptt_held = True
            self.mic_label.setText("Mic: recording (release to stop)")
            self._update_wave()
            self.pttState.emit(True)
        else:
            was_active = self._mic is not None or self._ptt_held
            self._stop_mic()
            self._ptt_held = False
            if self._ptt is not None:
                self.mic_label.setText("Mic: armed (hold Ctrl+F9)")
            else:
                self.mic_label.setText("Mic: idle")
            self._update_wave()
            if was_active:
                self.pttState.emit(False)

    # ── text-to-speech with real level feedback ─────────────────────────────
    def is_speaking(self) -> bool:
        return bool(self._speaking)

    def speak_last_reply(self) -> None:
        if (self._closing or self._busy or self._speaking
                or not self._last_reply or not sapi_available()):
            self._update_controls()
            return
        text = self._last_reply
        self._speaking = True
        self._bus.set_source_active(TTS, True)
        self._update_controls()
        try:
            worker = threading.Thread(
                target=self._speak_worker, args=(text,), daemon=True,
                name="faris-tts")
            self._tts_thread = worker
            worker.start()
        except Exception:  # noqa: BLE001
            log.exception("could not start speech worker")
            self._finish_speaking(False)

    def _speak_worker(self, text: str) -> None:
        started = False
        try:
            tts = WindowsSapiTTS()

            def on_start() -> None:
                nonlocal started
                started = True
                try:
                    self.speakingChanged.emit(True)
                except RuntimeError:
                    pass

            def on_level(level: float) -> None:
                try:
                    self._bus.publish_level(TTS, float(level))
                except Exception:  # noqa: BLE001
                    log.debug("could not publish TTS level", exc_info=True)

            tts._speak_sync(text, on_level=on_level, on_start=on_start)
        except Exception:  # noqa: BLE001
            log.warning("speech playback failed", exc_info=True)
        finally:
            try:
                self._bus.set_source_active(TTS, False)
            except Exception:  # noqa: BLE001
                pass
            try:
                self.ttsFinished.emit(started)
            except RuntimeError:
                pass

    @Slot(bool)
    def _on_tts_finished(self, started: bool) -> None:
        if self._closing:
            self._speaking = False
            return
        self._finish_speaking(bool(started))

    def _finish_speaking(self, started: bool) -> None:
        self._speaking = False
        self._tts_thread = None
        try:
            self._bus.set_source_active(TTS, False)
        except Exception:  # noqa: BLE001
            pass
        if started:
            try:
                self.speakingChanged.emit(False)
            except RuntimeError:
                pass
        self._update_controls()

    # ── shutdown ────────────────────────────────────────────────────────────
    def shutdown(self) -> None:
        self._closing = True
        self.voice_wave.set_animations_enabled(False)
        self.visualizer.set_animations_enabled(False)
        self.visualizer.shutdown()
        self.voice_stage_card.set_animations_enabled(False)
        for _wrapper, bubble in self._bubbles:
            bubble.finish_streaming()
        try:
            self._unsubscribe_bus()
        except Exception:  # noqa: BLE001
            pass
        self._stop_mic()
        self._ptt_held = False
        self._speaking = False
        try:
            self._bus.set_source_active(TTS, False)
        except Exception:  # noqa: BLE001
            pass
        tts_thread = self._tts_thread
        if tts_thread is not None and tts_thread.is_alive():
            tts_thread.join(timeout=1.5)
        self._tts_thread = None
        if self._ptt is not None:
            try:
                self._ptt.stop()
            except Exception:  # noqa: BLE001
                pass
            self._ptt = None
        workers = list(self._workers)
        for w in workers:
            w.cancel()
        deadline = time.monotonic() + 2.5
        for w in workers:
            w.wait(max(0.0, deadline - time.monotonic()))
        self._workers.clear()


def _is_loopback(base_url: str) -> bool:
    from urllib.parse import urlparse
    host = (urlparse(base_url or "").hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")
