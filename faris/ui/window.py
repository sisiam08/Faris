"""FARIS main window: sidebar navigation, top bar with live status, stacked
workspace pages, shortcuts, the permanent dark HUD and worker shutdown."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, Qt,
                            QTimer, Signal)
from PySide6.QtGui import (QColor, QKeySequence, QLinearGradient, QPainter,
                           QPen, QRadialGradient, QShortcut)
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QMainWindow, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from faris import __version__, paths
from faris.ai.prompts import build_system_prompt
from faris.config import Settings
from faris.store import FarisStore
from faris.ui import icons, theme as theme_mod, widgets as widgets_mod
from faris.ui.ai_core import AI_STATES
from faris.ui.pages.activity import ActivityPage
from faris.ui.pages.assistant import AssistantPage
from faris.ui.pages.home import HomePage
from faris.ui.pages.placeholder import PlaceholderPage
from faris.ui.pages.settings import SettingsPage
from faris.ui.widgets import IconButton, NavButton, StatusPill

log = logging.getLogger("faris.ui")

NAV_ITEMS: list[tuple[str, str, str, str]] = [
    ("home", "Home", "home", "Overview of your local FARIS workspace"),
    ("assistant", "Assistant", "assistant", "Chat with your configured AI provider"),
    ("agents", "Agents", "agents", "Multi-step agents and background jobs · planned for Phase 4"),
    ("memory", "Memory", "memory", "Personal knowledge graph · planned for Phase 5"),
    ("tasks", "Tasks", "tasks", "Personal to-dos, priorities and reminders · planned for Phase 5"),
    ("notes", "Notes", "notes", "Notes, tags and search · planned for Phase 5"),
    ("files", "Files", "files", "Allowlisted file tools · planned for Phase 6"),
    ("skills", "Skills", "skills", "Local skill packages · planned for Phase 7"),
    ("activity", "Activity", "activity", "Local audit trail of everything FARIS recorded"),
    ("settings", "Settings", "settings", "Providers, appearance and privacy"),
]

SIDEBAR_WIDE = 232
SIDEBAR_NARROW = 68

_ERROR_REVERT_MS = 4500


class HudRoot(QWidget):
    """Painted backdrop: deep navy gradient, cyan light blooms, faint grid."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._tokens = theme_mod.DARK

    def set_tokens(self, tokens) -> None:
        self._tokens = tokens
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        t = self._tokens
        rect = self.rect()
        if rect.width() <= 0 or rect.height() <= 0:
            p.end()
            return
        grad = QLinearGradient(0, 0, rect.width(), rect.height())
        grad.setColorAt(0.0, QColor(t.bg))
        grad.setColorAt(1.0, QColor(t.sidebar))
        p.fillRect(rect, grad)
        for fx, fy, color_hex, alpha, radius_frac in (
            (0.78, 0.02, t.accent, 38, 0.55),
            (0.04, 0.92, t.accent_2, 26, 0.50),
        ):
            c0 = QColor(color_hex)
            c0.setAlpha(alpha)
            c1 = QColor(color_hex)
            c1.setAlpha(0)
            span = max(rect.width(), rect.height()) * radius_frac
            rg = QRadialGradient(
                QPointF(rect.width() * fx, rect.height() * fy), span)
            rg.setColorAt(0.0, c0)
            rg.setColorAt(1.0, c1)
            p.fillRect(rect, rg)
        grid = QColor(t.accent)
        grid.setAlpha(16 if QColor(t.bg).lightness() < 128 else 12)
        pen = QPen(grid)
        pen.setWidthF(1.0)
        p.setPen(pen)
        step = 52
        x = 0
        while x <= rect.width():
            p.drawLine(x, 0, x, rect.height())
            x += step
        y = 0
        while y <= rect.height():
            p.drawLine(0, y, rect.width(), y)
            y += step
        if QColor(t.bg).lightness() < 128:
            dark = QColor("#000000")
            dark.setAlpha(70)
            clear = QColor("#000000")
            clear.setAlpha(0)
            rg = QRadialGradient(
                QPointF(rect.width() * 0.5, rect.height() * 0.45),
                max(rect.width(), rect.height()) * 0.75)
            rg.setColorAt(0.0, clear)
            rg.setColorAt(1.0, dark)
            p.fillRect(rect, rg)
        p.end()


class MainWindow(QMainWindow):
    pageChanged = Signal(str)
    aiStateChanged = Signal(str)
    reduceMotionChanged = Signal(bool)

    def __init__(self, *, settings_path=None, db_path=None, router_factory=None,
                 store: FarisStore | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("FARIS — Personal AI Command Center")
        self.resize(1280, 820)
        self.setMinimumSize(860, 600)

        self.settings_path = Path(settings_path) if settings_path else paths.settings_file()
        self.settings = Settings.load(self.settings_path)
        self.settings.path = self.settings_path
        self.store = store if store is not None else FarisStore(
            Path(db_path) if db_path else paths.db_path())
        self.router_factory = router_factory
        self.palette_tokens = theme_mod.DARK

        self._closed = False
        self.sidebar_collapsed = False
        self._sidebar_user_collapsed = False
        self._sidebar_anim: QPropertyAnimation | None = None
        self._page_anim: QPropertyAnimation | None = None
        self._shortcuts: list[QShortcut] = []
        self.pages: dict[str, object] = {}
        self.nav_buttons: dict[str, NavButton] = {}
        self.current_page_key = ""
        self.reduce_motion = bool(self.settings.reduce_motion)
        self.ai_state = "idle"
        self.ai_state_detail = ""
        self.ai_level = 0.0
        self._ai_error_timer = QTimer(self)
        self._ai_error_timer.setSingleShot(True)
        self._ai_error_timer.setInterval(_ERROR_REVERT_MS)
        self._ai_error_timer.timeout.connect(self._clear_ai_error)

        self._build()
        self._setup_shortcuts()
        self.apply_theme()
        self.set_reduce_motion(self.reduce_motion, persist=False)
        self.navigate_to("home")
        self.refresh_status()

    # ── construction ────────────────────────────────────────────────────────
    def _build(self) -> None:
        root = HudRoot()
        root.setObjectName("Root")
        self._root = root
        self.setCentralWidget(root)
        rlay = QHBoxLayout(root)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(0)

        # sidebar
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setMinimumWidth(SIDEBAR_NARROW)
        self.sidebar.setMaximumWidth(SIDEBAR_WIDE)
        slay = QVBoxLayout(self.sidebar)
        slay.setContentsMargins(14, 18, 14, 14)
        slay.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        self.brand_icon = QLabel()
        self.brand_icon.setFixedSize(34, 34)
        brand.addWidget(self.brand_icon)
        self.brand_text_wrap = QWidget()
        btl = QVBoxLayout(self.brand_text_wrap)
        btl.setContentsMargins(0, 0, 0, 0)
        btl.setSpacing(0)
        self.brand_title = QLabel("FARIS")
        self.brand_title.setObjectName("BrandTitle")
        self.brand_caption = QLabel("COMMAND CENTER")
        self.brand_caption.setObjectName("BrandCaption")
        btl.addWidget(self.brand_title)
        btl.addWidget(self.brand_caption)
        brand.addWidget(self.brand_text_wrap, 1)
        slay.addLayout(brand)
        slay.addSpacing(18)

        for key, label, icon_name, _subtitle in NAV_ITEMS:
            btn = NavButton(key, label, icon_name, color=self.palette_tokens.text_muted)
            btn.clicked.connect(lambda _c=False, k=key: self.navigate_to(k))
            self.nav_buttons[key] = btn
            slay.addWidget(btn)
        slay.addStretch(1)
        self.sidebar_footer = QLabel(f"v{__version__} · local-first")
        self.sidebar_footer.setObjectName("SidebarFooter")
        slay.addWidget(self.sidebar_footer)
        rlay.addWidget(self.sidebar)

        # right column
        right = QWidget()
        rcol = QVBoxLayout(right)
        rcol.setContentsMargins(0, 0, 0, 0)
        rcol.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("TopBar")
        tlay = QHBoxLayout(topbar)
        tlay.setContentsMargins(24, 12, 20, 12)
        tlay.setSpacing(8)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.page_title = QLabel("Home")
        self.page_title.setObjectName("PageTitle")
        self.page_subtitle = QLabel("")
        self.page_subtitle.setObjectName("PageSubtitle")
        titles.addWidget(self.page_title)
        titles.addWidget(self.page_subtitle)
        tlay.addLayout(titles)
        tlay.addStretch(1)
        self.provider_pill = StatusPill("No provider", "warn")
        self.voice_pill = StatusPill("Voice: off", "muted")
        tlay.addWidget(self.provider_pill)
        tlay.addWidget(self.voice_pill)
        c = self.palette_tokens.text_muted
        self.sidebar_button = IconButton("sidebar", "Collapse sidebar (Ctrl+B)", c)
        self.sidebar_button.clicked.connect(self.toggle_sidebar)
        tlay.addWidget(self.sidebar_button)
        rcol.addWidget(topbar)

        self.stack = QStackedWidget()
        rcol.addWidget(self.stack, 1)
        rlay.addWidget(right, 1)

        # pages
        self.home_page = HomePage(self)
        self.assistant_page = AssistantPage(self)
        self.assistant_page.historyChanged.connect(self._on_history_changed)
        self.assistant_page.busyChanged.connect(self._on_busy_changed)
        self.assistant_page.pttState.connect(self._on_ptt_runtime)
        self.assistant_page.turnFailed.connect(self._on_turn_failed)
        self.assistant_page.audioLevel.connect(self._on_audio_level)
        self.assistant_page.speakingChanged.connect(self._on_speaking_changed)
        self.activity_page = ActivityPage(self)
        self.settings_page = SettingsPage(self)
        self.settings_page.settingsChanged.connect(self._on_settings_changed)

        pages: dict[str, object] = {
            "home": self.home_page,
            "assistant": self.assistant_page,
            "activity": self.activity_page,
            "settings": self.settings_page,
            "agents": PlaceholderPage(
                self, key="agents", icon_name="agents", phase="Phase 4",
                summary="Agents are not implemented in this phase. The chat "
                        "runtime and provider router are working; the planner, "
                        "executor and background job queue are built next.",
                planned=["Multi-step task plans with explicit approval gates",
                         "Background jobs with pause, resume and cancel",
                         "Routine schedules stored in SQLite",
                         "Per-job audit trail and budgets"],
                stats=[]),
            "memory": PlaceholderPage(
                self, key="memory", icon_name="memory", phase="Phase 5",
                summary="Memory management is not implemented in this phase. The "
                        "SQLite tables exist; capture, retrieval and editing arrive in Phase 5.",
                planned=["Remember facts and relationships you confirm",
                         "Search and review what FARIS knows",
                         "Delete or export any memory item",
                         "Optional one-way import from a user-chosen file"],
                stats=[("Memory entities", "SELECT COUNT(*) FROM memory_entities"),
                       ("Relationships", "SELECT COUNT(*) FROM memory_relationships")]),
            "tasks": PlaceholderPage(
                self, key="tasks", icon_name="tasks", phase="Phase 5",
                summary="The task workspace is not implemented in this phase. The "
                        "table exists and is ready for Phase 5.",
                planned=["Add to-dos with priority, category and due dates",
                         "Recurring tasks and reminders",
                         "Views for today, upcoming and completed",
                         "Voice or chat capture with confirmation"],
                stats=[("Open tasks", "SELECT COUNT(*) FROM personal_tasks WHERE status='open'"),
                       ("Completed tasks", "SELECT COUNT(*) FROM personal_tasks WHERE status='completed'")]),
            "notes": PlaceholderPage(
                self, key="notes", icon_name="notes", phase="Phase 5",
                summary="The notes workspace is not implemented in this phase. "
                        "The table exists and is ready for Phase 5.",
                planned=["Create, edit and search notes",
                         "Tags, pinning and archive",
                         "Summarise a note with your configured provider"],
                stats=[("Active notes", "SELECT COUNT(*) FROM notes WHERE archived=0"),
                       ("Archived notes", "SELECT COUNT(*) FROM notes WHERE archived=1")]),
            "files": PlaceholderPage(
                self, key="files", icon_name="files", phase="Phase 6",
                summary="File tools are not implemented in this phase. No file "
                        "access happens in the background.",
                planned=["Allowlisted folders the user picks explicitly",
                         "Preview and search before any change",
                         "Destructive actions require confirmation and can be undone"],
                stats=[]),
            "skills": PlaceholderPage(
                self, key="skills", icon_name="skills", phase="Phase 7",
                summary="Skills are not implemented in this phase. Nothing is "
                        "installed automatically.",
                planned=["Local skill packages with a capability manifest",
                         "Clear network and package declarations before activation",
                         "Enable, disable and remove from one place"],
                stats=[]),
        }
        for key, _label, _icon, _sub in NAV_ITEMS:
            page = pages[key]
            self.pages[key] = page
            self.stack.addWidget(page)

    def _setup_shortcuts(self) -> None:
        def add(seq: str, slot) -> None:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(slot)
            self._shortcuts.append(sc)

        for i, (key, *_rest) in enumerate(NAV_ITEMS[:9]):
            add(f"Alt+{i + 1}", lambda k=key: self.navigate_to(k))
        add("Alt+0", lambda: self.navigate_to(NAV_ITEMS[9][0]))
        add("Ctrl+K", self.focus_assistant)
        add("Ctrl+N", self.new_conversation)
        add("Ctrl+,", lambda: self.navigate_to("settings"))
        add("Ctrl+B", self.toggle_sidebar)

    # ── navigation ──────────────────────────────────────────────────────────
    def navigate_to(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        changed = key != self.current_page_key
        self.current_page_key = key
        self.stack.setCurrentWidget(page)
        p = self.palette_tokens
        for k, btn in self.nav_buttons.items():
            active = k == key
            btn.setChecked(active)
            btn.set_active(active, p.accent, p.text_muted)
        meta = next((m for m in NAV_ITEMS if m[0] == key), None)
        if meta:
            self.page_title.setText(meta[1])
            self.page_subtitle.setText(meta[3])
        try:
            page.refresh()
        except Exception:  # noqa: BLE001
            log.exception("page refresh failed: %s", key)
        if changed:
            self._fade_in(page)
        self.pageChanged.emit(key)

    def animations_enabled(self) -> bool:
        return not bool(getattr(self, "reduce_motion", False))

    def set_reduce_motion(self, enabled: bool, persist: bool = True) -> None:
        enabled = bool(enabled)
        self.reduce_motion = enabled
        self.settings.reduce_motion = enabled
        if persist and not self._closed:
            try:
                self.settings.save()
            except Exception:  # noqa: BLE001
                log.exception("could not persist motion setting")
            try:
                self.store.audit("settings.reduce_motion", "on" if enabled else "off")
            except Exception:  # noqa: BLE001
                pass
        allow = not enabled
        for key in ("home", "assistant"):
            page = self.pages.get(key)
            if page is not None and hasattr(page, "set_animations_enabled"):
                try:
                    page.set_animations_enabled(allow)
                except Exception:  # noqa: BLE001
                    log.exception("could not apply motion setting to %s", key)
        settings_page = self.pages.get("settings")
        if settings_page is not None:
            try:
                settings_page.sync_reduce_motion(enabled)
            except Exception:  # noqa: BLE001
                pass
        if not allow:
            if self._page_anim is not None:
                try:
                    self._page_anim.stop()
                except Exception:  # noqa: BLE001
                    pass
            for page in self.pages.values():
                try:
                    if page.graphicsEffect() is not None and isinstance(
                            page.graphicsEffect(), QGraphicsOpacityEffect):
                        page.setGraphicsEffect(None)
                except Exception:  # noqa: BLE001
                    pass
        self.reduceMotionChanged.emit(enabled)

    def _fade_in(self, page) -> None:
        if not self.isVisible() or self._closed or not self.animations_enabled():
            return
        try:
            effect = QGraphicsOpacityEffect(page)
            effect.setOpacity(0.0)
            page.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", self)
            anim.setDuration(140)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

            def cleanup(p=page, e=effect):
                try:
                    if p.graphicsEffect() is e:
                        p.setGraphicsEffect(None)
                except RuntimeError:
                    pass
            anim.finished.connect(cleanup)
            anim.start()
            self._page_anim = anim
        except Exception:  # noqa: BLE001 - animation is cosmetic
            pass

    def focus_assistant(self) -> None:
        self.navigate_to("assistant")
        self.assistant_page.focus_composer()

    def new_conversation(self) -> None:
        self.navigate_to("assistant")
        self.assistant_page.new_conversation()

    # ── sidebar & responsive ────────────────────────────────────────────────
    def set_sidebar_collapsed(self, collapsed: bool, animate: bool = True) -> None:
        target = SIDEBAR_NARROW if collapsed else SIDEBAR_WIDE
        self.sidebar_collapsed = collapsed
        for btn in self.nav_buttons.values():
            btn.set_collapsed(collapsed)
        self.brand_text_wrap.setVisible(not collapsed)
        self.sidebar_footer.setVisible(not collapsed)
        if self._sidebar_anim is not None:
            self._sidebar_anim.stop()
            self._sidebar_anim = None
        if animate and self.isVisible() and self.animations_enabled() and not self._closed:
            anim = QPropertyAnimation(self.sidebar, b"maximumWidth", self)
            anim.setDuration(150)
            anim.setStartValue(self.sidebar.maximumWidth())
            anim.setEndValue(target)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
            self._sidebar_anim = anim
        else:
            self.sidebar.setMaximumWidth(target)

    def toggle_sidebar(self) -> None:
        collapsed = not getattr(self, "sidebar_collapsed", False)
        self._sidebar_user_collapsed = collapsed
        self.set_sidebar_collapsed(collapsed, animate=True)

    def _apply_responsive(self) -> None:
        width = self.width()
        if width < 940 and not getattr(self, "sidebar_collapsed", False):
            self.set_sidebar_collapsed(True, animate=False)
        elif width >= 940 and not self._sidebar_user_collapsed and getattr(
                self, "sidebar_collapsed", False):
            self.set_sidebar_collapsed(False, animate=False)
        self.assistant_page.set_compact(width < 1040)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_responsive()

    # ── permanent dark HUD palette ──────────────────────────────────────────
    def apply_theme(self) -> None:
        p = theme_mod.DARK
        self.palette_tokens = p
        widgets_mod.set_tokens(p)
        self._root.set_tokens(p)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme_mod.build_qss(p))
        self._refresh_theme_assets()
        for key, page in self.pages.items():
            if page is not None and hasattr(page, "apply_palette"):
                try:
                    page.apply_palette(p)
                except Exception:  # noqa: BLE001
                    log.exception("could not apply palette to %s", key)

    def _refresh_theme_assets(self) -> None:
        p = self.palette_tokens
        self.brand_icon.setPixmap(icons.brand_mark(34, p.accent, p.accent_2))
        for k, btn in self.nav_buttons.items():
            active = k == self.current_page_key
            btn.set_active(active, p.accent, p.text_muted)
        self.sidebar_button.set_icon_color(p.text_muted)
        assistant = self.pages.get("assistant")
        if assistant is not None:
            assistant._update_controls()

    # ── runtime hooks ───────────────────────────────────────────────────────
    def build_router(self):
        if self.router_factory is not None:
            return self.router_factory(self.settings)
        from faris.ai.router import Router
        from faris.security.egress import EgressPolicy
        return Router.from_settings(self.settings, policy=EgressPolicy())

    def system_prompt(self) -> str:
        return build_system_prompt(self.settings.system_prompt_extra)

    def set_ai_state(self, state: str, detail: str = "") -> None:
        if state not in AI_STATES:
            state = "idle"
        changed = state != self.ai_state
        self.ai_state = state
        self.ai_state_detail = detail
        home = self.pages.get("home")
        if home is not None:
            try:
                home.set_core_state(state, detail)
            except Exception:  # noqa: BLE001
                log.exception("could not update AI core state")
        assistant = self.pages.get("assistant")
        if assistant is not None:
            try:
                assistant.set_visual_state(state)
            except Exception:  # noqa: BLE001
                log.exception("could not update assistant visual state")
        if changed or state not in ("listening", "speaking"):
            self._set_ai_level(0.0)
        self.aiStateChanged.emit(state)

    def _set_ai_level(self, level: float) -> None:
        try:
            level = max(0.0, min(1.0, float(level)))
        except Exception:  # noqa: BLE001
            level = 0.0
        self.ai_level = level
        home = self.pages.get("home")
        if home is not None and hasattr(home, "core"):
            try:
                home.core.set_level(level)
            except Exception:  # noqa: BLE001
                log.exception("could not update core level")
        assistant = self.pages.get("assistant")
        if assistant is not None:
            try:
                assistant.set_audio_level(level)
            except Exception:  # noqa: BLE001
                log.exception("could not update assistant level")

    def _on_audio_level(self, source: str, level: float) -> None:
        if self._closed:
            return
        self._set_ai_level(level)

    def _on_speaking_changed(self, speaking: bool) -> None:
        if self._closed:
            return
        if speaking:
            self._ai_error_timer.stop()
            self.set_ai_state("speaking", "Speaking the reply aloud.")
            self.voice_pill.set_state("Voice: speaking", "ok")
        else:
            if self.ai_state == "speaking":
                self.set_ai_state("idle")
            self.refresh_status()

    def refresh_status(self) -> None:
        if self._closed:
            return
        configured = self.settings.configured_providers()
        if configured:
            self.provider_pill.set_state(f"Provider: {configured[0].id}", "ok")
        else:
            self.provider_pill.set_state("No provider", "warn")
        if self.ai_state == "speaking":
            self.voice_pill.set_state("Voice: speaking", "ok")
        elif self.assistant_page.is_ptt_armed():
            self.voice_pill.set_state("Voice: PTT armed", "ok")
        else:
            self.voice_pill.set_state("Voice: off", "muted")
        if not configured:
            if self.ai_state != "error":
                self.set_ai_state(
                    "offline",
                    "No AI provider is configured. Add one in Settings to bring the core online.")
        elif self.ai_state == "offline":
            self.set_ai_state("idle")
        home = self.pages.get("home")
        if home is not None:
            try:
                home._refresh_runtime_summary()
            except Exception:  # noqa: BLE001
                pass

    def _on_settings_changed(self) -> None:
        if self._closed:
            return
        self.refresh_status()
        for key in ("home", "assistant", "activity"):
            try:
                self.pages[key].refresh()
            except Exception:  # noqa: BLE001
                log.exception("refresh failed after settings change: %s", key)

    def _on_history_changed(self) -> None:
        if self._closed:
            return
        self.refresh_status()
        for key in ("home", "activity"):
            try:
                self.pages[key].refresh()
            except Exception:  # noqa: BLE001
                log.exception("refresh failed after chat turn: %s", key)

    def _on_busy_changed(self, busy: bool) -> None:
        if self._closed:
            return
        self.page_subtitle.setText(
            "Generating a reply…" if busy else
            next((m[3] for m in NAV_ITEMS if m[0] == self.current_page_key), ""))
        if busy:
            self._ai_error_timer.stop()
            self.set_ai_state("processing", "Generating a response…")
        elif self.ai_state == "processing":
            self.set_ai_state("idle")

    def _on_ptt_runtime(self, pressed: bool) -> None:
        if self._closed:
            return
        if pressed:
            self._ai_error_timer.stop()
            self.set_ai_state(
                "listening",
                "Microphone capture active while push-to-talk is held.")
        elif self.ai_state == "listening":
            self.set_ai_state("idle")

    def _on_turn_failed(self) -> None:
        if self._closed:
            return
        self._ai_error_timer.stop()
        self.set_ai_state(
            "error", "The provider request failed. Details are shown in the chat.")
        self._ai_error_timer.start()

    def _clear_ai_error(self) -> None:
        if self._closed or self.ai_state != "error":
            return
        if not self.settings.configured_providers():
            self.set_ai_state(
                "offline",
                "No AI provider is configured. Add one in Settings to bring the core online.")
        else:
            self.set_ai_state("idle")

    # ── shutdown ────────────────────────────────────────────────────────────
    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._ai_error_timer.stop()
        except Exception:  # noqa: BLE001
            pass
        if self._sidebar_anim is not None:
            try:
                self._sidebar_anim.stop()
            except Exception:  # noqa: BLE001
                pass
        if self._page_anim is not None:
            try:
                self._page_anim.stop()
            except Exception:  # noqa: BLE001
                pass
        for sc in self._shortcuts:
            try:
                sc.setEnabled(False)
            except Exception:  # noqa: BLE001
                pass
        for page in self.pages.values():
            try:
                page.shutdown()
            except Exception:  # noqa: BLE001
                log.exception("page shutdown failed")
        try:
            self.store.close()
        except Exception:  # noqa: BLE001
            pass

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown()
        super().closeEvent(event)
