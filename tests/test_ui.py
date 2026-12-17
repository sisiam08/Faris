"""Phase 3 UI tests (Qt offscreen, stdlib unittest).

    .venv\\Scripts\\python.exe -m unittest tests.test_ui -v
"""
import asyncio
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from faris.ai.base import ModelReply, ProviderError, StreamEvent  # noqa: E402
from faris.config import ProviderSettings, Settings  # noqa: E402
from faris.ui.app import create_application  # noqa: E402

_APP = None


def app():
    global _APP
    if _APP is None:
        _APP = create_application([])
    return _APP


def wait_until(cond, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app().processEvents()
        if cond():
            return True
        time.sleep(0.01)
    app().processEvents()
    return cond()


def pump(seconds=0.1):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app().processEvents()
        time.sleep(0.01)


class FakeRouter:
    def __init__(self, chunks=("Hello", " from ", "FARIS"), delay=0.0,
                 fail=None, fail_chat=False):
        self.chunks = list(chunks)
        self.delay = delay
        self.fail = fail
        self.fail_chat = fail_chat
        self.calls = []
        self.threads = []
        self.providers = [SimpleNamespace(name="fake", model="fake-1")]

    @property
    def configured(self):
        return True

    async def chat(self, messages, **kw):
        self.calls.append(list(messages))
        self.threads.append(threading.current_thread().name)
        if self.fail:
            raise self.fail
        text = "".join(self.chunks)
        return ModelReply(text=text, provider="fake", model="fake-1")

    async def stream(self, messages, **kw):
        self.calls.append(list(messages))
        self.threads.append(threading.current_thread().name)
        if self.fail:
            raise self.fail
        for ch in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield StreamEvent(type="delta", text=ch)
        text = "".join(self.chunks)
        yield StreamEvent(type="done", text=text,
                          reply=ModelReply(text=text, provider="fake", model="fake-1"))


class UIBase(unittest.TestCase):
    def setUp(self):
        app()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.settings_path = self.dir / "settings.json"
        self.db_path = self.dir / "faris.db"
        self.router = FakeRouter()
        self.router_calls = 0
        self.windows = []
        from faris.ui.window import MainWindow
        self.MainWindow = MainWindow
        self.win = self._make_window()

    def _make_window(self, router=None, configure=True):
        settings = Settings.load(self.settings_path)
        if configure:
            if not settings.providers:
                settings.upsert_provider(ProviderSettings(
                    id="fake", kind="openai", base_url="http://127.0.0.1:11434/v1",
                    model="fake-1", enabled=True, local=True))
        else:
            settings.providers = []
            settings.active_provider = ""
            settings.fallback_order = []
        settings.path = self.settings_path
        settings.save()
        router_holder = router or self.router

        def factory(_settings):
            self.router_calls += 1
            return router_holder
        w = self.MainWindow(settings_path=self.settings_path, db_path=self.db_path,
                            router_factory=factory)
        w.show()
        app().processEvents()
        self.windows.append(w)
        return w

    def tearDown(self):
        from PySide6.QtCore import QCoreApplication, QEvent
        for w in self.windows:
            try:
                w.close()
            except Exception:
                pass
        app().processEvents()
        for w in self.windows:
            try:
                w.deleteLater()
            except Exception:
                pass
        app().sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app().processEvents()
        self.windows.clear()
        self.tmp.cleanup()


class StartupAndNavigationTests(UIBase):
    def test_startup_builds_all_workspaces(self):
        w = self.win
        expected = ["home", "assistant", "agents", "memory", "tasks", "notes",
                    "files", "skills", "activity", "settings"]
        self.assertEqual(list(w.pages.keys()), expected)
        self.assertEqual(list(w.nav_buttons.keys()), expected)
        self.assertEqual(w.stack.count(), 10)
        self.assertEqual(w.current_page_key, "home")
        self.assertEqual(w.page_title.text(), "Home")
        self.assertIn("FARIS", w.windowTitle())
        self.assertEqual(w.provider_pill.text, "Provider: fake")
        self.assertEqual(w.provider_pill.state, "ok")
        self.assertEqual(w.voice_pill.text, "Voice: off")
        self.assertFalse(w.assistant_page.ptt_button.isChecked())

    def test_click_navigation_switches_page(self):
        w = self.win
        seen = []
        w.pageChanged.connect(seen.append)
        for key, btn in w.nav_buttons.items():
            btn.click()
            app().processEvents()
            self.assertEqual(w.current_page_key, key)
            self.assertIs(w.stack.currentWidget(), w.pages[key])
            self.assertTrue(btn.isChecked())
            self.assertEqual(sum(1 for b in w.nav_buttons.values() if b.isChecked()), 1)
        self.assertEqual(seen, list(w.nav_buttons.keys()))

    def test_keyboard_shortcuts_switch_pages(self):
        w = self.win
        by_seq = {}
        for sc in w._shortcuts:
            by_seq[sc.key().toString()] = sc
        self.assertIn("Alt+1", by_seq)
        self.assertIn("Alt+0", by_seq)
        by_seq["Alt+2"].activated.emit()
        app().processEvents()
        self.assertEqual(w.current_page_key, "assistant")
        by_seq["Alt+0"].activated.emit()
        app().processEvents()
        self.assertEqual(w.current_page_key, "settings")
        by_seq["Alt+1"].activated.emit()
        app().processEvents()
        self.assertEqual(w.current_page_key, "home")
        self.assertIn("Ctrl+K", by_seq)
        self.assertIn("Ctrl+N", by_seq)
        self.assertIn("Ctrl+B", by_seq)
        self.assertNotIn("Ctrl+Shift+T", by_seq)

    def test_page_transition_fades_in_and_cleans_up(self):
        w = self.win
        self.assertTrue(w.isVisible())
        w.navigate_to("assistant")
        page = w.pages["assistant"]
        self.assertIsNotNone(page.graphicsEffect())
        self.assertTrue(wait_until(lambda: page.graphicsEffect() is None, 1.0))
        # cosmetic transition must never block or break navigation
        w.navigate_to("home")
        self.assertEqual(w.current_page_key, "home")

    def test_home_shows_real_store_counts(self):
        w = self.win
        with w.store._lock:
            w.store.conn.execute(
                "INSERT INTO conversations(id,title,created_at,updated_at)"
                " VALUES ('c1','T', '2026-01-01','2026-01-01')")
            w.store.conn.execute(
                "INSERT INTO messages(conversation_id,role,content,created_at)"
                " VALUES ('c1','user','hi','2026-01-01')")
            w.store.conn.execute(
                "INSERT INTO notes(id,title,body,created_at,updated_at)"
                " VALUES ('n1','Note','body','2026-01-01','2026-01-01')")
            w.store.conn.commit()
        w.navigate_to("home")
        self.assertEqual(w.home_page.tiles["conversations"].value_label.text(), "1")
        self.assertEqual(w.home_page.tiles["messages"].value_label.text(), "1")
        self.assertEqual(w.home_page.tiles["notes"].value_label.text(), "1")
        self.assertEqual(w.home_page.tiles["tasks"].value_label.text(), "0")


class DarkOnlyThemeTests(UIBase):
    def test_only_dark_palette_exists_and_is_always_applied(self):
        from faris.ui import theme as theme_mod
        self.assertFalse(hasattr(theme_mod, "LIGHT"))
        self.assertEqual(list(theme_mod.PALETTES.keys()), ["dark"])
        self.assertIs(theme_mod.palette("light"), theme_mod.DARK)
        self.assertIs(theme_mod.palette(""), theme_mod.DARK)
        self.assertIs(theme_mod.palette("dark"), theme_mod.DARK)
        w = self.win
        self.assertEqual(app().styleSheet(), theme_mod.build_qss(theme_mod.DARK))
        self.assertFalse(hasattr(w, "toggle_theme"))
        self.assertFalse(hasattr(w, "set_theme"))
        self.assertFalse(hasattr(w, "theme_button"))

    def test_settings_has_no_theme_switch_and_does_not_persist_theme(self):
        w = self.win
        self.assertFalse(hasattr(w.settings_page, "theme_buttons"))
        self.assertFalse(hasattr(w.settings_page, "themeChangeRequested"))
        self.assertTrue(hasattr(w.settings_page, "reduce_motion_check"))
        w.navigate_to("settings")
        pump(0.05)
        saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertNotIn("theme", saved)
        self.assertIn("reduce_motion", saved)

    def test_legacy_light_setting_is_ignored_and_dropped_on_save(self):
        from faris.ui import theme as theme_mod
        raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
        raw["theme"] = "light"
        self.settings_path.write_text(json.dumps(raw), encoding="utf-8")
        settings = Settings.load(self.settings_path)
        self.assertFalse(hasattr(settings, "theme"))
        w2 = self._make_window()
        app().processEvents()
        self.assertEqual(app().styleSheet(), theme_mod.build_qss(theme_mod.DARK))
        w2.settings.save()
        saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
        self.assertNotIn("theme", saved)
        self.assertIn("providers", saved)

    def test_palette_borders_are_luminous(self):
        import re
        from faris.ui import theme as theme_mod
        p = theme_mod.DARK
        for token in (p.panel_border, p.panel_border_soft, p.accent_glow):
            m = re.search(r"rgba\(\s*56,\s*217,\s*255,\s*([0-9.]+)\)", token)
            self.assertIsNotNone(m, token)
            self.assertGreaterEqual(float(m.group(1)), 0.20, token)
        m = re.search(r"rgba\(\s*56,\s*217,\s*255,\s*([0-9.]+)\)", p.panel_border)
        self.assertGreaterEqual(float(m.group(1)), 0.35)


class AssistantTests(UIBase):
    def test_streaming_updates_bubble_and_ui_stays_responsive(self):
        w = self.win
        router = FakeRouter(chunks=("One", " two", " three"), delay=0.05)
        w.router_factory = lambda _s: router
        w.navigate_to("assistant")
        page = w.assistant_page

        ticks = []
        from PySide6.QtCore import QTimer
        timer = QTimer()
        timer.setInterval(10)
        timer.timeout.connect(lambda: ticks.append(1))
        timer.start()

        page.composer.setPlainText("hello there")
        page.send_message()
        self.assertTrue(page._busy)
        self.assertFalse(page.send_button.isEnabled())
        self.assertEqual(len(page._workers), 1)
        self.assertTrue(wait_until(lambda: len(ticks) > 0, 0.5),
                        "event loop should keep processing while streaming")
        self.assertTrue(wait_until(lambda: not page._busy, 4.0))
        timer.stop()

        bubbles = page.transcript_bubbles()
        self.assertEqual([b.role for b in bubbles], ["user", "assistant"])
        self.assertEqual(bubbles[0].text(), "hello there")
        self.assertEqual(bubbles[1].text(), "One two three")
        self.assertEqual(page._workers, [])
        self.assertTrue(page.send_button.isEnabled())
        self.assertEqual(router.threads, ["faris-chat"])
        self.assertIn("Local", page.provider_badge.text())

        with w.store._lock:
            rows = w.store.conn.execute(
                "SELECT role, content FROM messages ORDER BY id").fetchall()
        self.assertEqual([(r["role"], r["content"]) for r in rows],
                         [("user", "hello there"), ("assistant", "One two three")])
        with w.store._lock:
            conv = w.store.conn.execute("SELECT title FROM conversations").fetchone()
        self.assertEqual(conv["title"], "hello there")
        kinds = [r["kind"] for r in w.store.audit_recent(20)]
        self.assertIn("chat.turn", kinds)

    def test_conversation_history_and_reload(self):
        w = self.win
        page = w.assistant_page
        page.composer.setPlainText("first message")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        cid = page.conversation_id
        self.assertIsNotNone(cid)

        page.new_conversation()
        self.assertIsNone(page.conversation_id)
        self.assertEqual(page.transcript_bubbles(), [])
        self.assertEqual(page.chat_list.count(), 1)
        page.composer.setPlainText("second message")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        self.assertEqual(page.chat_list.count(), 2)

        # select the first conversation from the list
        page.chat_list.setCurrentRow(1)
        app().processEvents()
        self.assertEqual(page.conversation_id, cid)
        texts = [b.text() for b in page.transcript_bubbles()]
        self.assertEqual(texts, ["first message", "Hello from FARIS"])

        # a fresh window with the same files restores the history
        w2 = self._make_window(configure=False)
        self.assertEqual(w2.assistant_page.chat_list.count(), 2)
        w2.assistant_page.load_conversation(cid)
        self.assertEqual([b.text() for b in w2.assistant_page.transcript_bubbles()],
                         ["first message", "Hello from FARIS"])

    def test_unconfigured_provider_shows_notice_and_sends_nothing(self):
        w = self._make_window(configure=False)
        page = w.assistant_page
        self.assertFalse(page.notice.isHidden())
        self.assertEqual(page.provider_badge.text(), "No provider")
        self.assertFalse(page.send_button.isEnabled())
        self.assertEqual(w.provider_pill.text, "No provider")
        w.navigate_to("home")
        self.assertEqual(len(w.home_page.provider_rows.itemAt(0).widget().text()), len("No provider configured"))
        page.composer.setPlainText("should not send")
        page.send_message()
        pump(0.1)
        self.assertEqual(self.router_calls, 0)
        self.assertEqual(page._workers, [])
        with w.store._lock:
            n = w.store.conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        self.assertEqual(n, 0)
        self.assertEqual(w.current_page_key, "home")

    def test_active_provider_pill_updates_after_settings_change(self):
        w = self._make_window(configure=False)
        self.assertEqual(w.provider_pill.text, "No provider")
        settings = w.settings
        settings.upsert_provider(ProviderSettings(
            id="local1", kind="openai", base_url="http://127.0.0.1:11434/v1",
            model="m", enabled=True, local=True))
        settings.save()
        w.settings_page.settingsChanged.emit()
        app().processEvents()
        self.assertEqual(w.provider_pill.text, "Provider: local1")
        self.assertEqual(w.provider_pill.state, "ok")


class VoiceTests(UIBase):
    def test_voice_controls_off_by_default_and_toggle(self):
        from faris.voice import ptt as ptt_mod
        w = self.win
        page = w.assistant_page
        self.assertFalse(page.ptt_button.isChecked())
        self.assertFalse(page.is_ptt_armed())
        self.assertIn("STT:", page.voice_status_label.text())
        self.assertIn("TTS:", page.voice_status_label.text())
        self.assertIn("idle", page.mic_label.text().lower())
        if not ptt_mod.supported():
            self.skipTest("push-to-talk hotkey is Windows-only")
        page.ptt_button.click()
        app().processEvents()
        self.assertTrue(page.is_ptt_armed())
        self.assertEqual(w.voice_pill.text, "Voice: PTT armed")
        page.ptt_button.click()
        app().processEvents()
        self.assertFalse(page.is_ptt_armed())
        self.assertEqual(w.voice_pill.text, "Voice: off")

    def test_unsupported_platform_disables_control(self):
        w = self.win
        page = w.assistant_page
        with mock.patch("faris.ui.pages.assistant.ptt_mod.supported", return_value=False):
            page._update_voice_status()
            self.assertFalse(page.ptt_button.isEnabled())
            page.ptt_button.setChecked(True)
            page._toggle_ptt(True)
            self.assertFalse(page.is_ptt_armed())
            self.assertFalse(page.ptt_button.isChecked())


class ResponsiveTests(UIBase):
    def test_narrow_window_collapses_sidebar_and_hides_history(self):
        w = self.win
        w.navigate_to("assistant")
        w.resize(1280, 820)
        w._apply_responsive()
        app().processEvents()
        self.assertFalse(w.sidebar_collapsed)
        self.assertFalse(w.assistant_page.list_panel.isHidden())
        w.resize(880, 700)
        w._apply_responsive()
        app().processEvents()
        self.assertTrue(w.sidebar_collapsed)
        self.assertEqual(w.sidebar.maximumWidth(), 68)
        self.assertTrue(w.assistant_page.list_panel.isHidden())
        w.resize(1280, 820)
        w._apply_responsive()
        app().processEvents()
        self.assertFalse(w.sidebar_collapsed)
        self.assertEqual(w.sidebar.maximumWidth(), 232)
        self.assertFalse(w.assistant_page.list_panel.isHidden())


class WorkerErrorTests(UIBase):
    def test_provider_error_is_shown_without_crash(self):
        w = self.win
        router = FakeRouter(fail=ProviderError("service down", kind="unavailable"))
        w.router_factory = lambda _s: router
        page = w.assistant_page
        page.composer.setPlainText("hello")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        bubbles = page.transcript_bubbles()
        self.assertEqual(len(bubbles), 2)
        self.assertEqual(bubbles[1].role, "error")
        self.assertIn("unavailable", bubbles[1].text())
        self.assertIn("service down", bubbles[1].text())
        self.assertEqual(page._workers, [])

    def test_unexpected_exception_is_contained(self):
        w = self.win
        router = FakeRouter(fail=RuntimeError("kaboom"))
        w.router_factory = lambda _s: router
        page = w.assistant_page
        page.composer.setPlainText("hello")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        bubbles = page.transcript_bubbles()
        self.assertEqual(bubbles[1].role, "error")
        self.assertIn("internal", bubbles[1].text())
        self.assertEqual(page._workers, [])
        # the UI still works afterwards
        page.composer.setPlainText("again")
        w.router_factory = lambda _s: FakeRouter(chunks=("ok",))
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        self.assertEqual(page.transcript_bubbles()[-1].text(), "ok")


class SettingsSecretTests(UIBase):
    def test_key_is_protected_and_never_rendered(self):
        w = self.win
        w.navigate_to("settings")
        page = w.settings_page
        page.add_button.click()
        page.id_input.setText("cloud1")
        page.kind_combo.setCurrentIndex(page.kind_combo.findData("openai"))
        page.base_url_input.setText("https://api.example.com/v1")
        page.model_input.setText("model-x")
        page.key_input.setText("sk-test-SUPERSECRET-123")
        page.local_check.setChecked(False)
        page.enabled_check.setChecked(True)
        self.assertEqual(page.key_input.echoMode().name, "Password")
        page.save_button.click()
        app().processEvents()

        raw = self.settings_path.read_text(encoding="utf-8")
        self.assertNotIn("SUPERSECRET", raw)
        saved = Settings.load(self.settings_path)
        pr = saved.provider("cloud1")
        self.assertIsNotNone(pr)
        self.assertEqual(pr.api_key(), "sk-test-SUPERSECRET-123")
        self.assertEqual(page.key_input.text(), "")  # form cleared after save
        self.assertNotIn("SUPERSECRET", page.form_error.text())

        act = w.activity_page
        act.refresh()
        texts = []
        for r in range(act.table.rowCount()):
            for c in range(act.table.columnCount()):
                item = act.table.item(r, c)
                if item is not None:
                    texts.append(item.text())
        self.assertFalse(any("SUPERSECRET" in t for t in texts))
        audit = " ".join(str(r["detail"]) for r in w.store.audit_recent(50))
        self.assertNotIn("SUPERSECRET", audit)
        self.assertIn("Provider: fake", w.provider_pill.text)  # active provider order unchanged

    def test_external_provider_requires_key(self):
        w = self.win
        page = w.settings_page
        page.add_button.click()
        page.id_input.setText("cloud2")
        page.kind_combo.setCurrentIndex(page.kind_combo.findData("openai"))
        page.base_url_input.setText("https://api.example.com/v1")
        page.model_input.setText("m")
        page.local_check.setChecked(False)
        page.save_button.click()
        app().processEvents()
        self.assertFalse(page.form_error.isHidden())
        self.assertIn("API key is required", page.form_error.text())
        self.assertIsNone(w.settings.provider("cloud2"))

    def test_remove_provider_updates_file_and_status(self):
        w = self.win
        w.settings_page._delete_provider("fake")
        app().processEvents()
        self.assertIsNone(w.settings.provider("fake"))
        self.assertEqual(w.provider_pill.text, "No provider")
        saved = Settings.load(self.settings_path)
        self.assertEqual(saved.providers, [])


class AiCoreAndMetricsTests(UIBase):
    def _frame(self, widget):
        return widget.grab().toImage()

    def test_core_renders_all_states_and_states_differ(self):
        w = self.win
        core = w.home_page.core
        pump(0.08)
        images = {}
        for state in ("idle", "listening", "processing", "speaking", "error", "offline"):
            w.set_ai_state(state)
            pump(0.03)
            self.assertEqual(w.ai_state, state)
            self.assertEqual(core.state, state)
            self.assertEqual(w.home_page.core_state_label.property("state"), state)
            images[state] = self._frame(core)
        self.assertNotEqual(images["idle"], images["error"])
        self.assertNotEqual(images["idle"], images["offline"])
        self.assertNotEqual(images["error"], images["offline"])
        self.assertEqual(w.ai_state_detail, "")

    def test_core_animates_in_every_state_except_reduced_motion(self):
        w = self.win
        core = w.home_page.core
        w.set_ai_state("idle")
        self.assertTrue(core.is_animating())
        pump(0.05)
        first = self._frame(core)
        pump(0.22)
        second = self._frame(core)
        self.assertNotEqual(first, second)

        # offline is dim and slow, but still alive; it must not freeze
        w.set_ai_state("offline")
        self.assertTrue(core.is_animating())
        pump(0.05)
        a = self._frame(core)
        pump(0.32)
        b = self._frame(core)
        self.assertNotEqual(a, b)

        w.set_ai_state("idle")
        self.assertTrue(core.is_animating())
        w.set_reduce_motion(True)
        self.assertFalse(core.is_animating())
        pump(0.05)
        c = self._frame(core)
        pump(0.2)
        d = self._frame(core)
        self.assertEqual(c, d)
        w.set_ai_state("offline")
        self.assertFalse(core.is_animating())
        w.set_ai_state("idle")
        self.assertFalse(core.is_animating())
        w.set_reduce_motion(False)
        self.assertTrue(core.is_animating())

    def test_offline_when_no_provider_configured(self):
        w2 = self._make_window(configure=False)
        self.assertEqual(w2.ai_state, "offline")
        self.assertEqual(w2.home_page.core.state, "offline")
        self.assertTrue(w2.home_page.core.is_animating())
        self.assertIn("OFFLINE", w2.home_page.core_state_label.text())
        self.assertEqual(w2.provider_pill.text, "No provider")

    def test_busy_failure_and_recovery_wire_to_core(self):
        w = self.win
        page = w.assistant_page
        self.router.chunks = ["Slow", " reply"]
        self.router.delay = 0.05
        page.composer.setPlainText("hello")
        page.send_message()
        self.assertEqual(w.ai_state, "processing")
        self.assertEqual(w.home_page.core.state, "processing")
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        self.assertEqual(w.ai_state, "idle")
        bubbles = page.transcript_bubbles()
        self.assertEqual(bubbles[-1].text(), "Slow reply")
        self.assertFalse(bubbles[-1].typing.is_animating())
        self.assertFalse(bubbles[-1].typing.isVisible())
        self.assertEqual(page.voice_wave.state, "idle")

        self.router.fail = ProviderError("service down", kind="unavailable")
        self.router.delay = 0.0
        page.composer.setPlainText("fail please")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        self.assertEqual(w.ai_state, "error")
        self.assertEqual(w.home_page.core.state, "error")
        self.assertEqual(w.home_page.core_state_label.property("state"), "error")
        self.assertIn("failed", w.home_page.core_state_label.text())
        self.assertTrue(page.transcript_bubbles()[-1].role == "error")
        w._ai_error_timer.start(30)
        self.assertTrue(wait_until(lambda: w.ai_state == "idle", 2.0))
        self.assertEqual(w.home_page.core.state, "idle")

    def test_ptt_and_speaking_states(self):
        w = self.win
        page = w.assistant_page
        page.pttState.emit(True)
        self.assertEqual(w.ai_state, "listening")
        self.assertEqual(w.home_page.core.state, "listening")
        page.pttState.emit(False)
        self.assertEqual(w.ai_state, "idle")
        w.set_ai_state("speaking")
        self.assertEqual(w.home_page.core.state, "speaking")
        self.assertIn("SPEAKING", w.home_page.core_state_label.text())
        w.set_ai_state("idle")

    def test_system_metrics_ranges_and_format(self):
        from faris.system_metrics import SystemMetrics, format_rate
        m = SystemMetrics()
        m.sample()
        time.sleep(0.08)
        snap = m.sample()
        self.assertTrue(snap.source)
        if snap.cpu_percent is not None:
            self.assertGreaterEqual(snap.cpu_percent, 0.0)
            self.assertLessEqual(snap.cpu_percent, 100.0)
        if snap.ram_percent is not None:
            self.assertGreaterEqual(snap.ram_percent, 0.0)
            self.assertLessEqual(snap.ram_percent, 100.0)
            self.assertGreater(snap.ram_total_gb, 0)
        if snap.net_down_bps is not None:
            self.assertGreaterEqual(snap.net_down_bps, 0.0)
            self.assertGreaterEqual(snap.net_up_bps, 0.0)
        self.assertEqual(format_rate(0), "0 B/s")
        self.assertEqual(format_rate(1536), "1.5 KB/s")
        self.assertEqual(format_rate(None), "Unavailable")
        w = self.win
        w.home_page._metrics_timer.stop()
        pump(0.1)
        w.home_page._refresh_metrics()
        ram_text = w.home_page.metric_rows["ram"].value.text()
        self.assertTrue("GB" in ram_text or ram_text == "Unavailable")
        self.assertIn(w.home_page.metric_rows["cpu"].value.text(),
                      ("Sampling…",) + tuple(f"{n}%" for n in range(101)))

    def test_home_columns_switch_with_width(self):
        from PySide6.QtWidgets import QBoxLayout
        w = self.win
        w.resize(1320, 860)
        pump(0.15)
        home = w.home_page
        self.assertEqual(home.hero_columns.direction(), QBoxLayout.Direction.LeftToRight)
        self.assertEqual(home.today_columns.direction(), QBoxLayout.Direction.LeftToRight)
        w.resize(880, 700)
        self.assertTrue(wait_until(
            lambda: home.hero_columns.direction() == QBoxLayout.Direction.TopToBottom, 1.5))
        self.assertEqual(home.top_columns.direction(), QBoxLayout.Direction.TopToBottom)
        self.assertEqual(home.today_columns.direction(), QBoxLayout.Direction.LeftToRight)
        w.resize(1320, 860)
        self.assertTrue(wait_until(
            lambda: home.hero_columns.direction() == QBoxLayout.Direction.LeftToRight, 1.5))
        self.assertEqual(home.top_columns.direction(), QBoxLayout.Direction.LeftToRight)

    def test_streaming_typing_indicator_and_reduced_motion(self):
        w = self.win
        page = w.assistant_page
        w.navigate_to("assistant")
        pump(0.08)
        self.router.delay = 0.06
        page.composer.setPlainText("typing test")
        page.send_message()
        bubble = page._streaming_bubble
        self.assertIsNotNone(bubble)
        pump(0.04)
        self.assertTrue(bubble.typing.isVisible())
        self.assertEqual(bubble.typing._mode, "dots")
        self.assertEqual(page.voice_wave.state, "processing")
        self.assertTrue(bubble.typing.is_animating())
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        self.assertEqual(bubble.text(), "Hello from FARIS")
        self.assertFalse(bubble.typing.is_animating())
        self.assertFalse(bubble.typing.isVisible())

        w.set_reduce_motion(True)
        self.assertFalse(page.voice_wave.is_animating())
        page.composer.setPlainText("reduced motion")
        page.send_message()
        bubble2 = page._streaming_bubble
        self.assertIsNotNone(bubble2)
        pump(0.04)
        self.assertTrue(bubble2.typing.isVisible())
        self.assertFalse(bubble2.typing.is_animating())
        self.assertFalse(page.voice_wave.is_animating())
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        self.assertEqual(bubble2.text(), "Hello from FARIS")

    def test_reduce_motion_checkbox_persists_and_disables_fade(self):
        w = self.win
        w.navigate_to("settings")
        check = w.settings_page.reduce_motion_check
        self.assertFalse(check.isChecked())
        check.setChecked(True)
        self.assertTrue(w.reduce_motion)
        self.assertTrue(Settings.load(self.settings_path).reduce_motion)
        w.navigate_to("assistant")
        pump(0.05)
        self.assertIsNone(w.assistant_page.graphicsEffect())
        self.assertFalse(w.assistant_page.voice_wave.is_animating())
        check.setChecked(False)
        self.assertFalse(w.reduce_motion)
        self.assertFalse(Settings.load(self.settings_path).reduce_motion)
        w.navigate_to("home")
        pump(0.1)
        self.assertTrue(w.home_page.core.is_animating())


class ExpandedVisualsTests(UIBase):
    def _frame(self, widget):
        return widget.grab().toImage()

    def test_home_core_is_large_and_animates_offline(self):
        w = self.win
        w.resize(1320, 860)
        pump(0.25)
        core = w.home_page.core
        self.assertGreaterEqual(core.minimumWidth(), 360)
        self.assertGreaterEqual(core.minimumHeight(), 360)
        self.assertGreaterEqual(core.width(), 360)
        self.assertGreaterEqual(core.height(), 360)
        w.set_ai_state("offline")
        self.assertTrue(core.is_animating())
        pump(0.06)
        a = self._frame(core)
        pump(0.34)
        b = self._frame(core)
        self.assertNotEqual(a, b)
        w.set_ai_state("idle")

    def test_core_and_visualizer_level_change_static_frame(self):
        w = self.win
        core = w.home_page.core
        vis = w.assistant_page.visualizer
        w.set_reduce_motion(True)
        w.set_ai_state("listening")
        for widget in (core, vis):
            widget.set_level(0.0)
        pump(0.04)
        a_core, a_vis = self._frame(core), self._frame(vis)
        core.set_level(0.95)
        vis.set_level(0.95)
        pump(0.04)
        self.assertNotEqual(a_core, self._frame(core))
        self.assertNotEqual(a_vis, self._frame(vis))
        core.set_level(5.0)
        self.assertEqual(core.level, 1.0)
        core.set_level(-2.0)
        self.assertEqual(core.level, 0.0)
        w.set_reduce_motion(False)
        w.set_ai_state("idle")

    def test_primary_card_border_sweep_animates_and_respects_reduce_motion(self):
        w = self.win
        card = w.home_page.hero_card
        self.assertTrue(card.is_animating())
        pump(0.05)
        a = self._frame(card)
        pump(0.3)
        b = self._frame(card)
        self.assertNotEqual(a, b)
        w.set_reduce_motion(True)
        self.assertFalse(card.is_animating())
        pump(0.05)
        c = self._frame(card)
        pump(0.25)
        d = self._frame(card)
        self.assertEqual(c, d)
        w.set_reduce_motion(False)
        self.assertTrue(card.is_animating())
        self.assertFalse(w.home_page.provider_card.is_animating())

    def test_assistant_visualizer_all_states_visible_with_transcript(self):
        w = self.win
        page = w.assistant_page
        w.navigate_to("assistant")
        pump(0.1)
        vis = page.visualizer
        self.assertTrue(vis.isVisible())
        w.set_ai_state("offline")
        self.assertTrue(vis.is_animating())
        pump(0.06)
        a = self._frame(vis)
        pump(0.34)
        self.assertNotEqual(a, self._frame(vis))
        images = {}
        for state in ("idle", "listening", "processing", "speaking", "error", "offline"):
            w.set_ai_state(state)
            pump(0.04)
            self.assertEqual(vis.state, state)
            self.assertEqual(page.visualizer_state_label.property("state"), state)
            images[state] = self._frame(vis)
        self.assertNotEqual(images["idle"], images["offline"])
        self.assertNotEqual(images["idle"], images["error"])
        self.assertNotEqual(images["listening"], images["speaking"])
        w.set_ai_state("idle")
        page.composer.setPlainText("hello")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        pump(0.05)
        self.assertTrue(vis.isVisible())
        self.assertTrue(vis.is_animating())

    def test_no_fake_audio_level_without_audio_events(self):
        w = self.win
        page = w.assistant_page
        w.set_ai_state("listening")
        pump(0.3)
        self.assertEqual(w.ai_level, 0.0)
        self.assertEqual(w.home_page.core.level, 0.0)
        self.assertEqual(page.visualizer.level, 0.0)
        page.audioLevel.emit("mic", 0.8)
        app().processEvents()
        self.assertAlmostEqual(w.ai_level, 0.8, places=3)
        self.assertAlmostEqual(w.home_page.core.level, w.ai_level, places=3)
        self.assertAlmostEqual(page.visualizer.level, w.ai_level, places=3)
        page.audioLevel.emit("tts", 0.0)
        app().processEvents()
        self.assertEqual(w.ai_level, 0.0)
        w.set_ai_state("idle")


class _FakeMic:
    instances = []
    fail = False

    def __init__(self, bus=None, **_kwargs):
        self.bus = bus
        self.started = False
        self.stopped = False
        self.last_level = 0.0
        _FakeMic.instances.append(self)

    @staticmethod
    def available():
        return True

    def start(self):
        if _FakeMic.fail:
            return False
        self.started = True
        if self.bus is not None:
            self.bus.set_source_active("mic", True)
        return True

    def stop(self):
        self.stopped = True
        if self.bus is not None:
            self.bus.set_source_active("mic", False)

    def emit_level(self, level):
        self.last_level = level
        if self.bus is not None:
            self.bus.publish_level("mic", level)


class RealVoiceWiringTests(UIBase):
    def setUp(self):
        super().setUp()
        _FakeMic.instances = []
        _FakeMic.fail = False

    def _arm(self, w):
        page = w.assistant_page
        w.navigate_to("assistant")
        page.ptt_button.click()
        app().processEvents()
        self.assertTrue(page.is_ptt_armed())

    def test_arming_alone_does_not_claim_listening(self):
        w = self.win
        page = w.assistant_page
        self._arm(w)
        pump(0.1)
        self.assertNotEqual(w.ai_state, "listening")
        self.assertNotEqual(page.voice_wave.state, "listening")

    def test_real_mic_capture_drives_listening_and_levels(self):
        from faris.voice import ptt as ptt_mod
        if not ptt_mod.supported():
            self.skipTest("push-to-talk hotkey is Windows-only")
        w = self.win
        page = w.assistant_page
        self._arm(w)
        with mock.patch("faris.ui.pages.assistant.MicrophoneSource", _FakeMic):
            page._on_ptt_state(True)
            app().processEvents()
            self.assertEqual(len(_FakeMic.instances), 1)
            mic = _FakeMic.instances[-1]
            self.assertTrue(mic.started)
            self.assertEqual(w.ai_state, "listening")
            self.assertEqual(w.home_page.core.state, "listening")
            self.assertEqual(page.visualizer.state, "listening")
            self.assertEqual(page.voice_wave.state, "listening")
            pump(0.06)
            mic.emit_level(0.85)
            pump(0.06)
            mic.emit_level(0.85)
            app().processEvents()
            self.assertGreater(w.ai_level, 0.25)
            self.assertAlmostEqual(page.visualizer.level, w.ai_level, places=3)
            page._on_ptt_state(False)
            app().processEvents()
            self.assertTrue(mic.stopped)
            self.assertEqual(w.ai_state, "idle")
            self.assertEqual(w.ai_level, 0.0)
            self.assertEqual(page.voice_wave.state, "idle")

    def test_mic_start_failure_is_reported_and_never_listens(self):
        from faris.voice import ptt as ptt_mod
        if not ptt_mod.supported():
            self.skipTest("push-to-talk hotkey is Windows-only")
        w = self.win
        page = w.assistant_page
        self._arm(w)
        _FakeMic.fail = True
        with mock.patch("faris.ui.pages.assistant.MicrophoneSource", _FakeMic):
            page._on_ptt_state(True)
            app().processEvents()
            self.assertNotEqual(w.ai_state, "listening")
            self.assertIn("unavailable", page.mic_label.text().lower())
            self.assertEqual(w.ai_level, 0.0)
            page._on_ptt_state(False)
            app().processEvents()
            self.assertEqual(w.ai_state, "idle")

    def test_disarming_while_capture_active_stops_mic(self):
        from faris.voice import ptt as ptt_mod
        if not ptt_mod.supported():
            self.skipTest("push-to-talk hotkey is Windows-only")
        w = self.win
        page = w.assistant_page
        self._arm(w)
        with mock.patch("faris.ui.pages.assistant.MicrophoneSource", _FakeMic):
            page._on_ptt_state(True)
            app().processEvents()
            mic = _FakeMic.instances[-1]
            self.assertEqual(w.ai_state, "listening")
            page.ptt_button.click()
            app().processEvents()
            self.assertTrue(mic.stopped)
            self.assertFalse(page.is_ptt_armed())
            self.assertEqual(w.ai_state, "idle")

    def test_speak_reply_uses_real_tts_callbacks_for_speaking_state(self):
        w = self.win
        page = w.assistant_page
        w.navigate_to("assistant")
        self.assertFalse(page.speak_button.isEnabled())
        page.composer.setPlainText("hello")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        self.assertTrue(page.speak_button.isEnabled())

        calls = []

        class FakeTTS:
            def __init__(self, *_a, **_kw):
                pass

            def _speak_sync(self, text, on_level=None, on_start=None):
                calls.append(("start", text))
                if on_start:
                    on_start()
                for lv in (0.35, 0.7, 0.9, 0.8, 0.55, 0.3, 0.1, 0.0):
                    time.sleep(0.05)
                    if on_level:
                        on_level(lv)

        with mock.patch("faris.ui.pages.assistant.WindowsSapiTTS", FakeTTS), \
                mock.patch("faris.ui.pages.assistant.sapi_available", return_value=True):
            page._update_voice_status()
            page._update_controls()
            page.speak_last_reply()
            self.assertTrue(wait_until(
                lambda: w.ai_state == "speaking" and w.ai_level > 0.2, 2.0))
            self.assertTrue(page.is_speaking())
            self.assertEqual(page.visualizer.state, "speaking")
            self.assertEqual(page.voice_wave.state, "speaking")
            self.assertGreater(w.home_page.core.level, 0.2)
            self.assertFalse(page.speak_button.isEnabled())
            self.assertTrue(wait_until(lambda: not page.is_speaking(), 3.0))
            app().processEvents()
            self.assertEqual(w.ai_state, "idle")
            self.assertEqual(w.ai_level, 0.0)
            self.assertEqual(calls[0], ("start", "Hello from FARIS"))
            self.assertTrue(page.speak_button.isEnabled())

    def test_tts_failure_does_not_leave_speaking_state_stuck(self):
        from faris.voice.tts import TTSUnavailable
        w = self.win
        page = w.assistant_page
        w.navigate_to("assistant")
        page.composer.setPlainText("hello")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))

        class BoomTTS:
            def __init__(self, *_a, **_kw):
                pass

            def _speak_sync(self, text, on_level=None, on_start=None):
                raise TTSUnavailable("voice broken")

        with mock.patch("faris.ui.pages.assistant.WindowsSapiTTS", BoomTTS), \
                mock.patch("faris.ui.pages.assistant.sapi_available", return_value=True):
            page.speak_last_reply()
            self.assertTrue(wait_until(lambda: not page.is_speaking(), 2.0))
            app().processEvents()
            self.assertNotEqual(w.ai_state, "speaking")
            self.assertEqual(w.ai_level, 0.0)

    def test_speak_button_disabled_when_tts_unavailable(self):
        w = self.win
        page = w.assistant_page
        w.navigate_to("assistant")
        page.composer.setPlainText("hello")
        page.send_message()
        self.assertTrue(wait_until(lambda: not page._busy, 3.0))
        with mock.patch("faris.ui.pages.assistant.sapi_available", return_value=False):
            page._update_voice_status()
            page._update_controls()
            self.assertFalse(page.speak_button.isEnabled())
            page.speak_last_reply()
            app().processEvents()
            self.assertNotEqual(w.ai_state, "speaking")


class ShutdownTests(unittest.TestCase):
    def test_closing_window_stops_workers_and_ptt(self):
        app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        settings = Settings()
        settings.upsert_provider(ProviderSettings(
            id="fake", kind="openai", base_url="http://127.0.0.1:11434/v1",
            model="fake-1", enabled=True, local=True))
        settings.path = d / "settings.json"
        settings.save()
        router = FakeRouter(chunks=[str(i) for i in range(40)], delay=0.02)
        from faris.ui.window import MainWindow
        w = MainWindow(settings_path=d / "settings.json", db_path=d / "f.db",
                       router_factory=lambda _s: router)
        w.show()
        app().processEvents()
        page = w.assistant_page
        from faris.voice import ptt as ptt_mod
        if ptt_mod.supported():
            page.ptt_button.click()
            app().processEvents()
            self.assertTrue(page.is_ptt_armed())
        page.composer.setPlainText("slow reply please")
        page.send_message()
        self.assertTrue(wait_until(lambda: len(page._workers) == 1, 1.0))
        worker = page._workers[0]
        self.assertTrue(wait_until(lambda: worker.is_running(), 1.0))
        w.close()
        app().processEvents()
        self.assertTrue(w._closed)
        self.assertTrue(page._closing)
        self.assertFalse(page.is_ptt_armed())
        self.assertFalse(worker.is_running())
        with self.assertRaises(Exception):
            w.store.conn.execute("SELECT 1")
        pump(0.2)
        from PySide6.QtCore import QEvent
        w.deleteLater()
        app().sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app().processEvents()


if __name__ == "__main__":
    unittest.main()
