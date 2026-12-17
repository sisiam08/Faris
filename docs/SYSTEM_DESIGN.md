# FARIS — System Design (as built through Phase 3.2)

*Status: Phases 1–3, the Phase 3.1 holographic HUD redesign and the Phase 3.2
dark-only/voice-reactive update are implemented. Later phases (agents/jobs,
memory, productivity, automation, skills, packaging) are designed in
`docs/IMPLEMENTATION_ROADMAP.md` and are not yet built. The UI design system
is documented in `docs/UI_DESIGN.md`.*

## 1. Goals and boundaries

- **Local-first Windows desktop assistant**, independently implemented in the
  `faris/` package. No reference-app code, assets, prompts or branding are
  imported or bundled.
- **No telemetry** and no undisclosed network traffic. Providers are contacted
  only when the user has configured and enabled them; outbound hosts are
  checked against an explicit egress policy.
- **User controls the microphone.** No background recording; push-to-talk is
  only armed by an explicit click.
- **UI stays responsive.** All model/network work happens off the Qt thread
  and talks to widgets only through Qt signals.

## 2. Layered architecture

```
┌──────────────────────────────────────────────────────────────┐
│ UI layer — faris/ui (PySide6-Essentials, Qt main thread)     │
│   app.py · window.py (MainWindow) · pages/* · widgets.py     │
│   theme.py · icons.py · ai_core.py · voice_visualizer.py      │
│   system_metrics.py (read-only OS counters for Home vitals)  │
└───────────────▲───────────────────────────┬──────────────────┘
                │ Qt signals (queued)       │ plain Python calls
┌───────────────┴───────────────────────────▼──────────────────┐
│ Runtime layer — faris/runtime, faris/voice                   │
│   ConversationSession · events · voice levels/TTS (SAPI)      │
└───────────────▲───────────────────────────┬──────────────────┘
                │                           │
┌───────────────┴──────────────┐  ┌─────────▼──────────────────┐
│ AI layer — faris/ai          │  │ Security — faris/security  │
│   router · openai_compat ·   │  │  egress allowlist · DPAPI  │
│   gemini · prompts           │  │  secrets · audit · confirm │
└───────────────┬──────────────┘  └─────────┬──────────────────┘
                │ httpx (only when allowed) │
┌───────────────▼───────────────────────────▼──────────────────┐
│ Persistence — faris/store.py (SQLite), faris/config.py       │
│   (JSON settings), faris/paths.py (data dir resolution)      │
└──────────────────────────────────────────────────────────────┘
```

Dependencies point downward: `ui → runtime/ai/voice → security/store/config`.
The UI never contains HTTP code; the AI layer never touches Qt; storage never
performs network I/O.

## 3. Package map

| Path | Role |
|---|---|
| `faris/__main__.py` | CLI: `status`, `chat [--provider]`, `gui`, `--version`; Qt imported lazily only for `gui`. |
| `faris/paths.py` | Data directory resolution (`FARIS_DATA_DIR` override, `%LOCALAPPDATA%/FARIS` on Windows), `settings.json`, `faris.db`, `logs/`, `vault.key`. |
| `faris/config.py` | `ProviderSettings` (id, kind, base_url, model, timeout, enabled, local, protected key) and `Settings` (providers, active/fallback order, prompt extra, history limit, `reduce_motion`). Atomic save; no secrets on disk; no theme field (dark-only). |
| `faris/system_metrics.py` | `Snapshot`, `SystemMetrics.sample()` (CPU, memory, network via Win32 / optional psutil fallback, 0.05 s minimum delta guard), `format_rate()`. Returns `None` for unavailable readings. |
| `faris/store.py` | `FarisStore`: thread-safe SQLite wrapper (schema versions, kv, audit_events, personal_tasks, notes, vocab_*, memory_*, conversations, messages). |
| `faris/security/` | `secrets` (DPAPI on Windows, AEAD key file elsewhere), `egress` (`EgressPolicy` host allowlist), `audit`, `confirm`, `undo`. |
| `faris/ai/` | `base.py` (provider protocol, `ModelReply`, `StreamEvent`, `ProviderError`), `openai_compat.py`, `gemini.py`, `router.py` (`Router.from_settings`, fallback ladder), `prompts/`. |
| `faris/voice/` | `stt.py`, `tts.py` (Windows SAPI: synthesize WAV → measured `wav_envelope` → `sounddevice` playback, `on_start`/`on_level` callbacks), `activity.py` (`VoiceActivityBus`, RMS `level_from_rms`, real `MicrophoneSource`), `devices.py`, `pipeline.py`, `ptt.py` (Windows global hotkey listener), `wake.py`. STT/Piper/wake model packages are optional extras. |
| `faris/runtime/` | `session.py` (`ConversationSession`: builds message history, calls router, persists turns, emits deltas), `events.py`. |
| `faris/ui/app.py` | `create_application()` (single QApplication, Fusion, font fallback) and `run()` (lazy-imports window, shows it, runs event loop). |
| `faris/ui/window.py` | `MainWindow` + `HudRoot` painted backdrop: sidebar/topbar/stack, navigation, shortcuts, dark-only theme application, reduce motion, runtime AI/voice state (`set_ai_state`, `aiStateChanged`, `ai_level` forwarding), responsive rules, status refresh, shutdown. |
| `faris/ui/pages/` | `base.py` (`Page` base + layout helpers), `home.py`, `assistant.py`, `activity.py`, `settings.py`, `placeholder.py`. |
| `faris/ui/widgets.py` | Reusable widgets: `NavButton`, `StatusPill`, `Card` (glass custom paint; primary cards sweep a border light over a cached static layer), `Badge`, `SectionTitle`, `IconButton`, `EmptyState`, `StatTile`, `ResponsiveGrid`, `TypingIndicator`, level-reactive `VoiceWave`; token hook `set_tokens()`. |
| `faris/ui/ai_core.py` | Expanded procedural holographic AI Core: `AI_STATES`, `STATE_LABELS`, `_SPEC` motion profiles, 80 ms gated timer, real `level`/`set_level()`, six states (offline animates slowly), reduced-motion static frame. |
| `faris/ui/voice_visualizer.py` | Assistant voice-stage orb/ring visualizer with the same API as `AiCore`; 48-bar voice ring + 21-bar spectrum follow the real level (flat at 0). |
| `faris/ui/theme.py` | Single dark-only `Palette` (`DARK`) including glass/grid/core tokens, font stacks, one QSS template via `string.Template`; `palette()` always returns `DARK`. |
| `faris/ui/icons.py` | Original QPainter-drawn abstract icon set and hexagonal `brand_mark` (DPR-aware); no bundled asset files, no characters. |
| `faris/ui/workers.py` | `ChatTurnWorker`: background thread + asyncio loop, signals for delta/finished/failed/done, cancel/wait. |
| `tests/` | `test_store.py`, `test_security.py`, `test_ai.py`, `test_runtime.py`, `test_ui.py`, `test_voice_activity.py` (89 tests total). |

## 4. Startup and shutdown

**Startup (`python -m faris gui`)**

1. `faris.__main__._cmd_gui()` imports `faris.ui.app.run` lazily; if PySide6
   is missing it prints an install hint and returns 2.
2. `create_application()` creates the single `QApplication` (Fusion style,
   application name "FARIS", preferred font Segoe UI Variable Text).
3. `MainWindow()` resolves settings and database paths, constructs
   `FarisStore`, loads `Settings` (any legacy `theme` key is ignored and
   dropped on next save; the UI is permanently dark) and applies
   `reduce_motion` (default off).
4. Builds sidebar, top bar, pages (Home, Assistant, Activity, Settings and
   six placeholder pages), shortcuts, applies the stylesheet/icon colours,
   navigates to Home and refreshes status pills.
5. `window.show()` then `app.exec()`.

**Shutdown (`closeEvent` → `shutdown()`)**

1. Marks the window closed so queued UI callbacks become no-ops.
2. Disables window shortcuts.
3. Calls `shutdown()` on each page — Assistant cancels/waits for chat workers,
   stops the microphone/TTS, joins the TTS thread, and disarms PTT;
   Settings/Analysis pages release resources.
4. Closes the SQLite store; exceptions are logged, never raised to Qt.

## 5. Threading model

- **Qt main thread:** all widget creation, layout, painting, QSS changes,
  dialogs and model updates. `MainWindow.navigate_to()` and page refreshes
  run here.
- **Chat worker (`ChatTurnWorker`):** one daemon `threading.Thread` named
  `faris-chat` per in-flight turn. It creates a private asyncio event loop,
  runs the router's async streaming call, and emits Qt signals
  (`delta`, `finished`, `failed`, `done`) from the worker thread. Qt queues
  those signals to the main thread because the receiver lives there.
- **Store safety:** the worker uses its own `FarisStore` connection (or
  serialized access) for the turn's read/write work; the UI thread's store
  handles page reads and audit writes. SQLite calls are wrapped in the
  store's lock.
- **PTT listener:** `faris.voice.ptt` polls the Windows hotkey on a background
  thread only while armed; callbacks are marshalled back to the UI via Qt
  signals/timers, never by touching widgets directly.
- **Mic/TTS levels:** `MicrophoneSource` publishes measured RMS levels from
  its `sounddevice` callback into `VoiceActivityBus`; TTS runs on a daemon
  thread (`WindowsSapiTTS` synthesizes a WAV, measures its envelope, plays
  via `sounddevice`) and reports levels/start only through the bus and its
  own callbacks — the UI thread only receives queued signals.
- **Cancellation:** on cancel/close the worker is signalled to stop the loop,
  the provider stream is closed, and the UI waits briefly for thread exit so
  streams are not left open.

## 6. Conversation turn data flow

```
User presses Enter
  → AssistantPage.send_message()
      validates non-empty input and configured provider
      shows user bubble, adds user message to the visible transcript
      disables send, sets busy
      starts ChatTurnWorker(router, store, history, system_prompt)
  → faris-chat thread
      builds history via Settings.history_limit + system prompt
      Router.stream() → EgressPolicy check → provider (OpenAI-compatible / Gemini)
      emits delta(text) per chunk
      ConversationSession persists user+assistant messages, audit("chat.turn")
      emits done / failed
  → Qt main thread (queued signals)
      delta → append/replace assistant bubble text
      done → enable composer, refresh window status and Home/Activity
      failed → render error bubble with classified kind/message; UI stays usable
```

Provider classification distinguishes auth, quota, unavailable and other
errors; unexpected exceptions become a generic "internal" error bubble while
the worker cleans up. If no provider is configured, no worker is started and
nothing is persisted or sent.

## 7. Navigation, theming and layout

**Navigation.** `NAV_ITEMS` in `window.py` defines key, label, icon and
subtitle for the ten workspaces. All pages are created eagerly and live in a
`QStackedWidget`; `navigate_to(key)` switches the page, syncs nav check
states, updates title/subtitle, calls `page.refresh()` (log-and-continue on
error), plays a 140 ms fade-in (only when visible) and emits
`pageChanged(key)`.

**Shortcuts** (window-scoped, disabled on shutdown):

| Shortcut | Action |
|---|---|
| `Alt+1`…`Alt+9`, `Alt+0` | Open workspace 1–10 (Home … Settings) |
| `Ctrl+K` | Focus Assistant page and composer |
| `Ctrl+N` | New conversation in Assistant |
| `Ctrl+,` | Open Settings |
| `Ctrl+B` | Collapse/expand sidebar |

**Responsive rules.** `resizeEvent` triggers `_apply_responsive()`: below
940 px width the sidebar collapses to 68 px (icon-only); widening restores it
unless the user explicitly collapsed it with Ctrl+B. Below 1040 px the
Assistant conversation-history panel is hidden (`set_compact(True)`).

**Theme system (dark-only).** `theme.Palette` holds every colour token
(deep-navy HUD background, translucent glass surfaces, cyan/sky accents and
glows, grid, core gradient colours, text tiers, semantic
success/warning/danger, chat bubbles, input, scrollbar, overlay). There is
exactly one palette (`DARK`); `theme.palette()` resolves any legacy name to
it, and there is no toggle, shortcut, or persisted setting.
`build_qss(palette)` substitutes the tokens into one QSS template applied at
`QApplication` level. `apply_theme()` propagates tokens to custom-painted
widgets (`widgets.set_tokens`, `HudRoot`, `AiCore`, the voice visualizer,
Home/Assistant/placeholder/activity `apply_palette`) and recolours icons and
the brand mark. There are no per-widget hard-coded colours outside the
palette.

**AI Core, voice visualizer and runtime states.** `HomePage` embeds
`AiCore`; `AssistantPage` embeds `VoiceVisualizer` (same state/level API) in
its voice-stage card. `MainWindow.set_ai_state()` drives both: configured-
provider checks yield `idle` / `offline`, chat busy → `processing`, real mic
capture → `listening`, real TTS playback → `speaking`, a failed turn →
`error` with a single-shot 4500 ms revert to `idle`/`offline`.
`STATE_LABELS` supplies the label/detail shown in the hero and voice stage.
Real levels flow `VoiceActivityBus → AssistantPage.audioLevel →
MainWindow._on_audio_level → ai_level → core/visualizer.set_level()` (and
the footer `VoiceWave`); the level resets to 0 on state change. Timers run
only while visible and motion is enabled; offline still animates slowly.
Arming PTT alone never claims `listening` — only a successful
`MicrophoneSource.start()` does — and `speaking` is entered only from the
TTS `on_start` callback.

**Live vitals.** `HomePage` samples `faris.system_metrics.SystemMetrics`
every 2 s while Home is visible (stopped on hide/close) and shows CPU, RAM
and network values with `MetricBar`s; unavailable readings show
`Sampling…`/`Unavailable` and never simulated data. Clock updates every 1 s.

**Animations and reduced motion.** Sidebar collapse animates `maximumWidth`
over 150 ms (OutCubic); page changes fade the incoming page from 0 to 1 over
140 ms (OutCubic) with a temporary `QGraphicsOpacityEffect`; the AI Core and
voice visualizer repaint on an 80 ms timer (level/state changes repaint
immediately); primary cards sweep a border light on a 90 ms timer repainting
only the border strips over a cached static layer; `TypingIndicator` runs a
60 ms timer while streaming; `VoiceWave` runs a 50 ms timer while active. All
are skipped when hidden or closing, and failures are swallowed because they
are cosmetic. `settings.reduce_motion = True` (Settings → Appearance,
toggled live via `MainWindow.set_reduce_motion()`, emitted as
`reduceMotionChanged`, audited as `settings.reduce_motion`) stops the
core/visualizer/typing/waveform/sweep timers, skips fades and the sidebar
animation, and shows static frames instead (both visuals paint their state
with a `REDUCED MOTION` caption). Clock, vitals and the error-revert timer
keep running because they update data/state, not motion. Full behaviour
table: `docs/UI_DESIGN.md` §6.

## 8. Persistence

- **Data directory:** `FARIS_DATA_DIR` if set; otherwise OS app-data.
  Created on demand by `faris.paths.data_dir()`.
- **`settings.json`:** `version: 1`, `providers` (each with
  `api_key_protected`, never plaintext), `active_provider`,
  `fallback_order`, `system_prompt_extra`, `history_limit`,
  `reduce_motion`, `telemetry_bytes: 0` (no theme field; a legacy one is
  dropped on save). Written atomically via temp file + `os.replace`.
- **`faris.db` (SQLite):** `schema_version`, `kv`, `audit_events` (indexed by
  ts/kind), `personal_tasks`, `notes`, `vocab_words`, `vocab_reviews`,
  `memory_entities` (+ relations), `conversations`, `messages`. Phase 3 uses
  `conversations`, `messages`, `audit_events` and reads counts from all tables
  for Home/placeholders.
- **Secrets:** `ProviderSettings.set_api_key()` stores only a protected blob
  (`faris.security.secrets.protect`, purpose-bound by provider id). On
  Windows this is DPAPI (CurrentUser); elsewhere an AEAD key file. If
  protection is unavailable the Settings UI refuses to save a key and says
  why.

## 9. Security and privacy in the UI

- Provider keys use password echo mode, are cleared after save, are never
  loaded back into a field, and are excluded from error text, audit details
  and logs.
- External providers (`local=False`, non-loopback) require a key before they
  can be configured; local providers may use keyless loopback endpoints.
- Egress policy is enforced in the AI layer for every call, independent of
  the UI; tests ensure an unconfigured provider sends nothing.
- Activity page shows the real local audit log; no analytics or remote
  logging is present.
- PTT is opt-in per click, not persisted as "always on"; window close disarms
  it. No microphone recording or wake word is active in Phase 3.
- No file-system browsing, browser automation or desktop control exists yet.

## 10. Extension points for later phases

| Phase | Where it plugs in |
|---|---|
| 4 Agents + jobs | New `faris/agents/` and `faris/jobs/` modules behind the same Router; `agents` page replaces its `PlaceholderPage` with a real workspace; jobs emit progress to the UI via `QObject` signals on worker threads. `set_ai_state()` can carry job progress to the AI Core. |
| 5 Memory + productivity | `faris/memory/` retrieval feeding `ConversationSession` system prompt; real Memory/Tasks/Notes/Vocabulary pages using existing SQLite tables; reminders via the Phase 4 scheduler. |
| 6 Automation + files | `faris/automation/` + `faris/tools/` with capability declarations enforced by `faris/security` confirmation/audit; `files` page becomes an allowlisted file browser. |
| 7 Skills | `faris/skills/` manifest validation/loader, explicit first-activation consent; `skills` page lists installed skills and declarations. |
| 8 Packaging | PyInstaller one-directory build, bundled Qt DLLs, Inno Setup installer, licence texts, About dialog with Qt version, runtime egress verification. |

UI extension rule: widgets only ever change in slots on the Qt main thread;
background work always communicates through Qt signals.

## 11. Testing seams

- `MainWindow(settings_path=..., db_path=..., router_factory=...)` injects
  temporary settings/database paths and a fake router, so UI tests never hit
  the network or the user's real data.
- `QT_QPA_PLATFORM=offscreen` runs the full UI suite headless.
- `FakeRouter` records messages and thread names, supports delayed streaming
  and injected provider/unexpected exceptions.
- Tests assert the worker thread name (`faris-chat`), persistence across
  fresh windows, secret exclusion from disk/UI/audit, responsive breakpoints
  and shutdown behaviour (workers stopped, PTT disarmed, store closed).
