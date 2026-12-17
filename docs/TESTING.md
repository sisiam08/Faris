# FARIS — Testing Guide

*Covers Phases 1–3.2. All tests use Python's standard-library `unittest`; no
pytest dependency is required.*

## 1. Environment setup

Phase 3 needs PySide6-Essentials, installed only in the project venv:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-faris.txt
```

Do **not** install the `PySide6` meta-package or `PySide6-Addons` (see
`docs/LGPL_COMPLIANCE.md`). The global interpreter is left untouched; it is
still used for the reference-app baseline tests.

## 2. Test suites

| Suite | Command | Tests | Needs venv? |
|---|---|---|---|
| All FARIS tests (Phases 1–3.2) | `$env:QT_QPA_PLATFORM="offscreen"; .\.venv\Scripts\python.exe -m unittest discover -s tests -v` | 89 | Yes |
| UI only | `$env:QT_QPA_PLATFORM="offscreen"; .\.venv\Scripts\python.exe -m unittest tests.test_ui -v` | 43 | Yes |
| Voice activity | `.\.venv\Scripts\python.exe -m unittest tests.test_voice_activity -v` | 16 | Either (`sounddevice`) |
| Store | `.\.venv\Scripts\python.exe -m unittest tests.test_store -v` | 6 | Either (`httpx`) |
| Security | `.\.venv\Scripts\python.exe -m unittest tests.test_security -v` | 3 | Either |
| AI layer | `.\.venv\Scripts\python.exe -m unittest tests.test_ai -v` | 12 | Either |
| Runtime | `.\.venv\Scripts\python.exe -m unittest tests.test_runtime -v` | 9 | Either |
| Reference baseline (unchanged app) | `python -m providers._tests` | 99 | Global Python |

`tests/test_ui.py` sets `QT_QPA_PLATFORM=offscreen` via
`os.environ.setdefault` before importing PySide6, so the explicit env var is
optional for the suite but recommended when running the whole discovery.

Latest results (2026-12-17, Phase 3.2):

- `tests` discovery: **Ran 89 tests in ~37 s — OK** (6 store, 3 security,
  12 AI, 9 runtime, 43 UI, 16 voice activity).
- `tests.test_ui`: **Ran 43 tests — OK**.
- `tests.test_voice_activity`: **Ran 16 tests — OK** (real RMS conversion of
  PCM samples, bus honesty, fake-stream mic capture, and TTS envelope tests;
  the SAPI synthesis path is additionally verified manually below).
- `python -m providers._tests`: **blocked in this environment** — fails at
  `test_real_caller_shapes` with `ModuleNotFoundError: No module named
  'google'` because the optional `google-genai` package is not installed in
  the global interpreter. The reference app is untouched and this is unrelated
  to FARIS changes; the earlier Phase 3 run reported 99 passed.

Scaling smoke test (real `windows` platform, temp data dir, all ten pages
visited, window opened at reduced logical size because the desktop work area
is smaller than 1280×820 at these factors):

```powershell
$env:QT_QPA_PLATFORM="windows"; $env:QT_SCALE_FACTOR="1.25"; .\.venv\Scripts\python.exe <temp>\faris_scale_smoke.py
$env:QT_QPA_PLATFORM="windows"; $env:QT_SCALE_FACTOR="1.5";  .\.venv\Scripts\python.exe <temp>\faris_scale_smoke.py
```

Results: effective DPR 1.56 and 1.88; every page built and laid out;
responsive columns collapsed correctly; `grab()` returned exactly
logical × DPR pixels (1500×938 and 1800×1125); exit `OK`.

Real-audio checks (this machine, 2026-12-17): `sapi_available()` and
`MicrophoneSource.available()` are both true; `WindowsSapiTTS` synthesized a
200,650-byte WAV whose measured envelope had 114 frames (max 0.862, 66
non-zero frames). Speaker playback was deliberately not exercised; the
speaking-state flip and level publication are covered by `RealVoiceWiringTests`
with fake players. CPU smoke: visible Home/Assistant idle ≈ 0.47–0.56 s CPU
per 2 s wall; hidden/minimized ≈ 0.06 s per 2 s (all animation timers stop).

## 3. What each suite covers

### `tests/test_store.py`
SQLite schema creation, conversations/messages cascade (updated to
`faris.store`), kv storage, audit insertion/retrieval, task/note/memory basics
and thread-safety.

### `tests/test_security.py`
DPAPI/secret protect-reveal round trip, wrong-purpose rejection, audit
append/read, configuration defaults and no-plaintext-key assertions.

### `tests/test_ai.py`
Provider parsing/error mapping, streaming deltas, cancellation, router
fallback ordering with fake providers, no-provider and no-egress behaviour
(loopback/local), secret redaction.

### `tests/test_runtime.py`
`ConversationSession` message history construction, persistence of user and
assistant messages across turns, streaming callback behavior and provider
failure handling.

### `tests/test_ui.py` (43 tests)

| Group | Tests |
|---|---|
| `AiCoreAndMetricsTests` (9) | `AiCore` renders every state and each state produces a distinct image; core animates in every state (incl. offline) except reduced motion; offline state when no provider is configured; busy/failure/recovery wiring incl. 4.5 s error revert; PTT transitions + `speaking` state API; `SystemMetrics` ranges and `format_rate`; home columns switch with width; streaming typing indicator + reduced motion; reduce-motion checkbox persistence and fade suppression. |
| `ExpandedVisualsTests` (5) | Home core is large (≥380 px) and still animates offline; core + visualizer frames change when `set_level` changes with no timer running, and do not change otherwise; primary-card border sweep animates and respects reduced motion; assistant visualizer visible in every state with the transcript still present; **no fake audio level**: without audio events the widgets stay at level 0. |
| `RealVoiceWiringTests` (7) | Arming PTT alone never claims `listening`; a (faked) real mic capture drives `listening` + published levels and stops on disarm; mic start failure is reported honestly ("unavailable") and never listens; Speak reply drives `speaking` only via the real TTS `on_start` callback and publishes envelope levels; TTS failure leaves no stuck speaking state; speak button disabled when SAPI is unavailable. |
| `StartupAndNavigationTests` (5) | All ten workspaces build with nav buttons and stack pages; click navigation switches page and check state; keyboard shortcuts (`Alt+1..9`, `Alt+0`, `Ctrl+K/N/,/B`); page fade transition created and cleaned up; Home counts match real SQLite rows. |
| `DarkOnlyThemeTests` (4) | Only `DARK` exists and is always applied; Settings has no theme switch and saving never persists a `theme` field; a legacy `"theme": "light"` file is ignored and dropped on save; palette borders are luminous. |
| `AssistantTests` (4) | Streaming reply updates assistant bubble while the Qt event loop keeps ticking (QTimer counter), runs on thread `faris-chat`, persists user/assistant messages and conversation title, writes `chat.turn` audit, shows Local badge; new conversation + history selection + restore in a fresh window; unconfigured provider shows notice, disables send, starts no router call, writes no conversation; provider pill updates after settings change. |
| `VoiceTests` (2) | PTT off by default, voice status text present, mic idle; clicking PTT arms/disarms on Windows and updates header pill; unsupported platform disables the control and refuses to arm. |
| `ResponsiveTests` (1) | Width 1280 → sidebar wide and history visible; 880 → sidebar collapsed to 68 px and history hidden; back to 1280 → restored. |
| `WorkerErrorTests` (2) | Provider error becomes an error bubble (`unavailable` + message) without crash; unexpected exception is contained as `internal` and the next turn still works. |
| `SettingsSecretTests` (3) | Key field uses password echo; key is not in `settings.json`; reveal works via `ProviderSettings.api_key()`; key never appears in UI labels, audit details or error text; external provider without key is rejected; provider removal updates file and status pill. |
| `ShutdownTests` (1) | Closing window while streaming and PTT armed cancels and joins the worker, disarms PTT, marks closed, closes the store connection, and surviving workers exit within the timeout. |

### `tests/test_voice_activity.py` (16 tests)

| Group | Tests |
|---|---|
| `LevelConversionTests` (3) | RMS of real PCM samples; level clamping/silence handling; empty input is zero. |
| `ActivityBusTests` (3) | Levels flow only from the explicitly active source; the bus has no background timer (no fake motion); a broken subscriber does not break publishing. |
| `MicrophoneSourceTests` (3) | Capture callback publishes real block levels into the bus; a failed device open reports failure and never claims listening; start-while-active is idempotent and `available()` is honest. |
| `TtsEnvelopeTests` (7) | WAV envelope follows the real samples (stereo + missing file handled); `play_levels` is clock-paced and ends at zero; SAPI speaks from a synthesized WAV and reports real levels (mocked synth/playback); no-callback direct path; async speak forwards callbacks; script failure is reported. |

### Test design notes

- **One QApplication per process:** `app()` creates it lazily in `setUp`
  before any widget, matching the real app's single-QApplication rule.
- **Leak-free teardown:** `tearDown` closes windows, calls `deleteLater()`
  and flushes `QEvent.Type.DeferredDelete` posted events; without this the
  suite slows sharply as stale windows accumulate.
- **Waiting:** `wait_until(cond, timeout)` pumps `processEvents()` with 10 ms
  sleeps so signals from worker threads are delivered while waiting.
- **FakeRouter:** implements async `chat`/`stream` with configurable chunks,
  delay, and failures; records call history and `threading.current_thread().name`.
  Tests inject it via `MainWindow(router_factory=...)`; no network is used.
- **Temp dirs:** every test uses `tempfile.TemporaryDirectory()` for
  `settings.json` and `faris.db`, never the user's real data directory.

## 4. Manual GUI checks

Launch the real window (outside the offscreen test mode):

```powershell
.\.venv\Scripts\python.exe -m faris gui
```

Or use a throwaway data directory to avoid touching real settings:

```powershell
$env:FARIS_DATA_DIR = "$env:TEMP\faris-manual"
.\.venv\Scripts\python.exe -m faris gui
```

Startup check performed on 2026-12-17: launched `main(["gui"])` with a
`QTimer` probe — 1 visible top-level window on `platformName() == "windows"`,
clean exit code 0. A separate `python -m faris gui` subprocess stayed alive
without errors and was stopped by the harness.

Manual checklist:

1. Window opens on Home with provider pill ("No provider" on a fresh data
   dir) and Voice: off.
2. Click through all ten workspaces; placeholder pages show "NOT IMPLEMENTED
   YET" badges and planned lists; Home/Activity show real data.
3. Confirm the UI is dark-only: no theme button in the header or Settings,
   and the Appearance card shows the fixed-dark note plus Reduce motion.
   Restart and confirm no theme is reintroduced.
4. Settings → add a local loopback provider (`local=True`); return to
   Assistant, send a message to a local OpenAI-compatible server; watch
   streaming; select the conversation from history; create a new chat.
5. Arm/disarm PTT; confirm the mic label and header pill update. Holding
   PTT with a working microphone shows `LISTENING` with live levels in the
   voice visualizer/waveform; with none configured it shows "unavailable" and
   stays idle — never a fake listening state.
6. Resize below ~940 px and ~1040 px; confirm sidebar collapses and history
   hides; restore. On Home, verify the hero and lower sections reflow when the
   page width crosses 900 / 760 / 1020 px.
7. Watch the Home AI Core and vitals: with a provider configured the core
   animates and the state label reads `IDLE`; with no provider it is
   `OFFLINE` but still slowly animating (dim, speed 0.35); CPU/RAM/network
   values update every 2 s (or show `Sampling…` / `Unavailable` when a reading
   is not available).
8. Send a chat message to the loopback provider: the core switches to
   `PROCESSING`, the assistant bubble shows the typing indicator then a
   cursor while tokens stream, then returns to `IDLE`. Force a provider error
   and confirm the core shows `ATTENTION` (error colours) then reverts after
   about 4.5 s.
9. Arm PTT and hold `Ctrl+F9` speaking into the mic: both the Home core and
   the Assistant voice visualizer become `LISTENING` and follow your voice
   level in real time (flat when silent). After a reply arrives, press
   **Speak reply**: the visualizer/core become `SPEAKING` while SAPI plays,
   follow the synthesized envelope, and return to `IDLE` when playback ends.
10. Settings → Appearance → enable **Reduce motion**: page fades stop, the
    core and voice visualizer become static frames captioned
    `REDUCED MOTION`, the waveform and card sweeps stop, and the setting
    survives a restart. Disable it and confirm motion resumes (levels still
    repaint immediately while audio plays).
11. Confirm primary-card borders sweep on Home/Assistant; minimize the window
    and confirm all animation timers stop (CPU drops to the event-loop
    baseline), then restore.
12. Close the window while a reply is streaming (or while speaking); app
    exits cleanly.

## 5. Local verification screenshots

These captures are for manual verification and are intentionally not part of
the published repository. When generated locally they are written to
`docs/screenshots/` (ignored by Git): `home-dark.png`, `home-dark-final.png`,
`assistant-dark.png`, `assistant-chat-dark.png`, `settings-dark.png`,
`activity-dark.png`, `agents-dark.png`, `memory-dark.png`, `tasks-dark.png`,
`notes-dark.png`, `files-dark.png`, `skills-dark.png`.

Captured with the real `windows` platform plugin in a temporary
`FARIS_DATA_DIR` (seeded demo SQLite rows and two local providers; no network
or real key). There are no light-theme captures: the light theme was removed
in Phase 3.2.

Do not capture screenshots with `QT_QPA_PLATFORM=offscreen`: that plugin
exposes no system font families here, so all text renders as boxes. Use
`QT_QPA_PLATFORM=windows`. See `docs/UI_DESIGN.md` §9–10 for the generator
notes and animation/reduced-motion behaviour.

## 6. Not covered yet / deferred

- Live provider calls with real API keys (manual only; keys are never put in
  tests).
- Live STT (faster-whisper), Piper TTS and wake-word models (optional
  packages not installed, so those pipelines are untestable here). Real
  microphone RMS levels and Windows SAPI TTS envelopes are tested.
- Automated Windows plugin UI tests (tests run offscreen; real-platform
  startup is verified manually and via the auto-close probe).
- Automated visual regression (screenshots are reviewed manually) and
  multi-monitor setups; high-DPI is covered only by the scaling smoke test
  above (1.25× and 1.5×). Screen-reader/accessibility audit and long-running
  soak tests are still pending.
- Speaker playback and real-device microphone capture are verified by
  mocked-callback tests plus the manual real-audio checks above; an automated
  end-to-end "speak into the mic, hear the reply" run is not part of the suite.
- Installer/packaged-app tests (Phase 8).
- Reference-app tests beyond `providers._tests` baseline.
