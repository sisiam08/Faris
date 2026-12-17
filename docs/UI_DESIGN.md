# FARIS — UI Design (Phase 3.2 Dark-Only Holographic HUD)

*Status: implemented in `faris/ui/` on 2026-12-17. Phase 3.2 makes the deep-navy
HUD permanently dark-only, expands the holographic core, adds a real level-reactive
voice visualizer, and wires actual microphone/TTS levels into both widgets.
The user-supplied comparison image at
`docs/design-reference/faris-dashboard-reference.png` was not present in the
repository, so comparison is against the written art direction only.*

## 1. Direction

FARIS is a **deep-navy sci-fi command center**: glassy translucent panels with
luminous cyan/sky-blue borders, HUD corner brackets, monospaced telemetry
labels, a faint blueprint grid and an abstract **holographic AI core**. The
visual language is drawn entirely in code with `QPainter` and Qt stylesheets —
no bundled images, no stock art.

**No characters anywhere.** There are no human faces, humanoid robots, animal
mascots, avatars, virtual humans or decorative stock imagery in the UI, icons
or brand mark. The brand mark is an original hexagonal emblem and the AI core
is an abstract sphere of light, rings, particles and waveform.

**Dark-only.** There is exactly one palette (`theme.DARK`) and no light theme,
theme toggle, or persisted theme setting. `theme.palette(...)` resolves any
legacy theme name to `DARK`.

## 2. Design tokens (`faris/ui/theme.py`)

A single FARIS-owned `Palette` (`DARK`) feeds one QSS template and is also passed
to custom-painted widgets through `widgets.set_tokens()` / `apply_palette()`.

| Token | Value | Use |
|---|---|---|
| `bg` | `#040913` | Window backdrop behind the HUD canvas |
| `sidebar` | `#060C18` | Navigation rail base |
| `surface` / `surface_alt` / `surface_hover` | `#0A1525` / `#0D1C31` / `#112A46` | Inputs, rows, sub-panels |
| `border` / `border_strong` | `#1B4468` / `#2C6899` | Panel outlines and dividers |
| `text` | `#E7F5FF` | Primary text |
| `text_muted` | `#8FB0CC` | Secondary text and labels |
| `text_faint` | `#5C7C99` | Telemetry captions |
| `accent` | `#38D9FF` | Primary cyan: focus, active nav, core, borders |
| `accent_2` | `#4C9DFF` | Sky-blue gradient partner (brand, vitals bars) |
| `accent_hover` / `accent_pressed` | `#6BE6FF` / `#1FB6E3` | Processing/speaking accents, button press |
| `accent_glow` / `accent_glow_strong` | cyan at 36% / 70% alpha | Bloom and glow rings |
| `on_accent` | `#03131F` | Text/icons on filled accent buttons |
| `success` | `#39F2B4` | Local/ok badges, listening state |
| `warning` | `#FFC857` | "Not implemented yet" badges, no-provider pill |
| `danger` | `#FF6B6B` | Errors, destructive action |
| `panel_glass_1` → `panel_glass_2` | `rgba(17,43,74,.82)` → `rgba(7,18,34,.90)` | Card glass gradient |
| `panel_border` / `panel_border_soft` | cyan at 40% / 22% | Card outlines and dividers |
| `grid_rgba` | cyan at 5.5% | HUD blueprint grid lines |
| `core_hi` / `core_mid` / `core_lo` | `#E6FCFF` / `#38D9FF` / `#0B3A78` | AI Core radial gradient |
| `core_error_hi` / `core_error` | `#FFD2B0` / `#FF6B4A` | Error-state core |
| `core_offline` | `#35536E` | Offline-state core |
| `user_bubble` / `assistant_bubble` | `#0B2A42` / `#08192B` | Chat bubbles |
| `input_bg` | `#071425` | Composer/input background |

### Typography

| Role | Stack (`theme.py`) | Typical use |
|---|---|---|
| Body | `Segoe UI Variable Text`, `Segoe UI`, `Inter`, sans-serif | All UI text, 13 px base |
| Display | `Bahnschrift`, `Segoe UI Variable Display`, `Segoe UI` | Page headings, hero greeting (30 px), stat values (27 px), clock (30 px), card titles (16 px) |
| Mono | `Cascadia Mono`, `Consolas`, monospace | HUD captions, badges, telemetry labels, timestamps, footer status, 10–11 px |

HUD captions use letter-spacing and uppercase (e.g. `FARIS // AI COMMAND
CENTER`, `SYSTEM VITALS`, `HOLOGRAPHIC CORE // LIVE`). No fonts are bundled;
Windows system fonts are used.

## 3. Layout

- **Window:** default 1280×820 logical px, minimum 860×600 (actual usable
  size is constrained by the screen). One `QApplication`.
- **Backdrop:** `HudRoot` paints a navy gradient, two soft radial cyan blooms
  (top-left and bottom-right), a faint 52 px blueprint grid and a dark vignette.
  All page content sits on this canvas; scroll areas and page bodies are
  transparent.
- **Sidebar:** 232 px wide, 68 px collapsed, glass gradient with a soft cyan
  right border. Brand block (`FARIS / COMMAND CENTER`) with the original
  hexagon emblem, ten nav buttons with icons, active item filled with
  `accent_soft` + cyan border, version footer `v0.1.0 · local-first`.
  Auto-collapses below 940 px window width; manual toggle `Ctrl+B` is remembered.
- **Top bar:** page title + subtitle on the left; on the right the provider
  pill (cyan dot, `Provider: <id>` or warning `No provider`), voice pill
  (`Voice: off` / `Voice: listening` / `Voice: speaking`), and sidebar button.
  Background is translucent `topbar_bg` with a soft bottom border. There is no
  theme toggle.
- **Page body:** 28 px side margins, 24 px top/bottom, 14–18 px section
  spacing inside a frameless `QScrollArea` (`#PageBody`).
- **Home hero:** three-column `QBoxLayout` — identity/greeting/buttons/clock
  (min 300 px), expanded `AiCore` (380–680 px, min 380 px; stretches 9/20/9),
  vitals panel (glass `#SubPanel`, min 236 px). Below 900 px page width the three
  columns stack. Quick actions are split into two rows (Open Assistant +
  New chat; Settings) so no button is clipped at the left-column minimum.
- **Home lower sections:** stat tiles in a `ResponsiveGrid` (min column
  150 px, 12 px gap); Today + Recent activity (`today_columns`, side by side
  at ≥ 760 px); Providers + Voice + Conversations (`top_columns`, three
  columns at ≥ 1020 px, stacked below).
- **Assistant:** conversation list panel 238 px wide (hidden below 1040 px
  window width via `set_compact`), a persistent primary **voice-stage card**
  ("VOICE LINK // LIVE VISUAL") containing the `VoiceVisualizer` (minimum
  200 px high) and its state label, the transcript scroll area, and the
  composer. User bubbles max 540 / min 240 px, assistant bubbles max 640 /
  min 420 px. Composer is 44 px high; send button 38×38. Footer holds the
  `VoiceWave`, mic state, provider badge, short provider/voice labels, a
  **Speak reply** button, and the PTT toggle.
- **Placeholder workspaces:** banner `Card(primary=True)` with warn badge,
  "Planned in this workspace" card, "Stored locally now" card with real
  SQLite counts (Memory, Tasks, Notes), then a centered `EmptyState` with the
  workspace icon, phase title and an honest "intentionally empty" statement.
  No simulated data or fake charts.

## 4. Component language

| Component (`faris/ui/widgets.py`) | Description |
|---|---|
| `HudRoot` (`window.py`) | Painted window backdrop described above; reacts to the dark tokens. |
| `Card(title, hint, primary=)` | Custom `paintEvent`: rounded glass gradient, outer cyan bloom, luminous border, subtle top light edge and four HUD corner brackets. `primary=True` additionally animates a light travelling around the border (90 ms timer) and caches its static layer in a `QPixmap` keyed by size/tokens, repainting only the four 6 px border strips while sweeping — this keeps the sweep from repainting card contents. Contents live in `card.body` (QVBoxLayout). |
| `NavButton` | Icon + label, active state via `set_active(active, accent, idle)`; collapsed to icon-only via `set_collapsed`. |
| `StatusPill` | Rounded translucent pill with state dot (`ok` cyan, `warn` amber, `muted` faint) and mono text. |
| `Badge` | Small uppercase pill with kind (`local`, `external`, `enabled`, `disabled`, `warn`, …). |
| `SectionTitle` | Uppercase mono HUD caption. |
| `IconButton` | 34×34 flat button with a custom-painted recolourable icon; used for refresh, sidebar, edit, delete. |
| `EmptyState` | 68 px circular glyph (`#EmptyGlyph`), display title, muted wrapped text; icon colour is refreshable via `set_icon_color`. |
| `StatTile` | `Card` variant with 27 px display value, label and optional hint. |
| `ResponsiveGrid` | Reflows children into as many columns as fit on resize. |
| `TypingIndicator` | Three dots / cursor used inside a streaming assistant bubble (see §6). |
| `VoiceWave` | 11-bar waveform in the Assistant footer reflecting idle/listening/processing/speaking/error/offline, with energy scaled by the real audio level when reactive (`set_level(float)`; see §6). |
| `MetricBar` (`pages/home.py`) | Thin 6 px rounded bar filled by CPU/RAM/network percentage with a status colour (`ok` cyan, `warn` amber, `danger` red). |
| `AiCore` (`faris/ui/ai_core.py`) | Expanded procedural holographic core (see §5). |
| `VoiceVisualizer` (`faris/ui/voice_visualizer.py`) | Assistant voice-stage orb/ring visualizer driven by real audio levels (see §5.1). |

## 5. AI Core (`faris/ui/ai_core.py`)

An abstract energy core painted entirely with `QPainter`, in layers: drifting
depth motes; a soft ambient radial halo; a 36-tick HUD ring and guide circle;
corner arc brackets; rotating scan sweeps (long engine arcs); **five** tilted
orbital rings with orbiting satellites (dash and dot styles on two rings);
an 8-node geometric constellation network with links; 8 circuit-like spokes
with travelling energy pulses; expanding energy rings; a multi-stop radial
gradient holographic sphere with rim highlight/halo, clipped scan line,
latitude lines and rotating hexagon/triangle/arc geometry; a small two-disc
bright centre; a circular waveform ring whose amplitude follows the real
audio level in listening/speaking; floating particles with cheap layered glow
dots; a processing sweep ray; and error/offline cross markers. Gradients are
kept few (one large halo + sphere) and glow dots are layered translucent
ellipses, which keeps the paint cost bounded.

`AI_STATES = ("idle", "listening", "processing", "speaking", "error",
"offline")`. `STATE_LABELS` maps each state to `(title, detail)` shown in the
hero under the greeting (`#CoreStateLabel` + `CoreStateDetail`):

| State | Label | Default detail | Core colours / behaviour |
|---|---|---|---|
| `idle` | `IDLE` | "Core stable — standing by" | Cyan; gentle orbit, slow pulses, 26 particles |
| `listening` | `LISTENING` | "Microphone capture active" | Green-cyan; waveform follows the real mic level |
| `processing` | `PROCESSING` | "Reasoning and streaming a reply" | Cyan/sky; fastest orbit and scan, two sweeps, sweep ray, 40 particles |
| `speaking` | `SPEAKING` | "Speaking the reply aloud" | Bright cyan; waveform follows the real TTS envelope |
| `error` | `ATTENTION` | "Last request failed — check provider settings" | Orange/red; slowed, cross marker, 16 particles |
| `offline` | `OFFLINE` | "No AI provider configured — nothing is sent" | Dim slate-blue; cross marker, slow dim animation |

Motion is driven by a **single 80 ms `QTimer`** (12.5 fps ambient motion;
level/state changes repaint immediately). It runs only while the core is
visible and animations are enabled; it stops on `hideEvent`,
`set_animations_enabled(False)`, and `shutdown()`. Offline still animates
(slow, dim — speed factor 0.35), so it never looks frozen. Frame delta is
clamped to 0.1 s. There is no OpenGL, no image assets and no extra threads.
`set_level(float)` (0.0–1.0, clamped) drives the waveform and glow; the
`level` property exposes the current value.

### 5.1 Voice visualizer (`faris/ui/voice_visualizer.py`)

The Assistant voice-stage widget mirrors the core's language: ambient halo,
edge tick ring and brackets, a rotating scan arc, three orbital rings with
satellites, a radial 48-bar voice ring and a 21-bar mirrored horizontal
spectrum (both shaped by the real level, flat at level 0), a central orb
(radius 0.50·R) whose pulse/glow follow the level, inner clipped polygons,
and drifting particles. It exposes the same API as `AiCore` (`state`,
`level`, `set_state`, `set_level`, `set_animations_enabled`, `is_animating`,
`shutdown`), an 80 ms timer gated the same way, and a
`REDUCED MOTION` caption. It never generates levels itself: with no audio it
is a calm flat visual.

### 5.2 Real level wiring (`window.py`, `pages/assistant.py`, `faris/voice/`)

Levels are real measured RMS values, never synthesized:

- `faris/voice/activity.py`: `level_from_rms` (calibrated RMS→0–1 mapping),
  `MicrophoneSource` (`sounddevice` input stream; `available()` reports a
  real input device), `VoiceActivityBus` (explicit `MIC`/`TTS` source
  activation, honest defaults: level 0 when no source is active).
- `faris/voice/tts.py`: `WindowsSapiTTS` synthesizes a WAV (PowerShell/SAPI,
  subprocess output always logged, never `DEVNULL`), measures a
  `wav_envelope` of per-frame levels from the actual WAV samples, and plays
  them through `sounddevice`; `on_start`/`on_level` callbacks report real
  playback progress.

The Assistant page owns the bus. Arming PTT creates a `MicrophoneSource`
lazily; `listening` is shown **only after capture actually starts**
(`mic.start()` returns true) — a failed start shows "Mic: unavailable" and
stays idle. Microphone RMS values are published as `MIC` levels; TTS
envelope values as `TTS` levels and the TTS `on_start` callback flips
`speaking`. The page re-emits `audioLevel(source, level)` and
`speakingChanged(bool)`; `MainWindow` clamps/forwards levels to
`home.core.set_level(...)` and `assistant.set_audio_level(...)`, zeroes the
level on state change, and drives the header voice pill
(`Voice: speaking` while TTS plays). `Speak reply` is enabled only when a
last reply exists, SAPI is available, and nothing is speaking/busy.

### 5.3 Runtime wiring (`window.py`)

| Trigger | Resulting state |
|---|---|
| No enabled/configured provider (`refresh_status`) | `offline` (unless currently in `error`) |
| Provider configured while offline | `idle` |
| Assistant chat turn busy (`_on_busy_changed(True)`) | `processing` ("Generating a response…") |
| Chat turn finishes (`busy=False` while processing) | `idle` |
| Real mic capture started (PTT held) | `listening` ("Microphone capture active while push-to-talk is held.") |
| Real mic capture stops | `idle` |
| `audioLevel("mic", v)` while listening | level forwarded (resets on state change) |
| TTS playback started (`speakingChanged(True)`) | `speaking` ("Speaking the reply aloud.") |
| TTS playback finished | `idle` |
| Chat turn failed (`turnFailed`) | `error` ("The provider request failed. Details are shown in the chat."); single-shot timer reverts to `idle`/`offline` after 4500 ms |
| Settings change / history change | `refresh_status()` re-evaluates offline/idle and updates the runtime summary |

The state is stored on `MainWindow.ai_state` / `ai_state_detail`, mirrored in
the hero (`home.set_core_state`) and in the Assistant (`set_visual_state`),
and emitted via `aiStateChanged(state)`.

## 6. Animation behaviour vs static effects

"Animated" means a running timer or Qt animation changes pixels over time.
Everything else is a static paint or a state change triggered by data.

| Effect | Where | Timing | Runs only when | Reduced motion (`reduce_motion=True`) |
|---|---|---|---|---|
| AI Core / voice visualizer motion | `AiCore`, `VoiceVisualizer` | 80 ms repaint timer | Widget visible and motion enabled | Timer stopped; widget paints one static frame of the current state with a small `REDUCED MOTION` caption |
| Primary card border sweep | `Card(primary=True)` | 90 ms timer, border strips only | Card visible and motion enabled | Timer stopped; sweep drawn at rest alpha |
| Page fade-in | `MainWindow._fade_in` | 140 ms OutCubic opacity | Navigation when window visible and not closing | Fade skipped; page appears immediately |
| Sidebar collapse/expand | `MainWindow._apply_sidebar` | 150 ms OutCubic `maximumWidth` | Sidebar toggled or auto-collapsed | Width changes immediately |
| Streaming typing dots / cursor | `TypingIndicator` inside assistant bubble | 60 ms timer | An assistant bubble is actively streaming and visible | Static dots/cursor frame; timer stopped |
| Footer voice waveform | `VoiceWave` | 50 ms timer | Waveform visible and state reactive (motion enabled) | Static bars for the current state; timer stopped |
| Error auto-revert | `MainWindow._ai_error_timer` | 4500 ms single shot | After a failed turn | Still runs — it is a state reset, not animation |
| Home clock | `HomePage` | 1000 ms `QTimer` | Home page visible | Still runs — updates text only |
| System vitals sample | `HomePage` | 2000 ms `QTimer` | Home page visible | Still runs — updates text/bars only |

Static effects that remain with reduced motion: glass cards, corner brackets,
blooms, blueprint grid, metrics bars as static values, colour-coded state
labels, badges, the AI Core/visualizer current-state frame, and the
`VoiceWave` static bars.

`Settings → Appearance → "Reduce motion"` toggles this. It is persisted in
`settings.json` as `reduce_motion` (default `false`), audited as
`settings.reduce_motion` (`on` / `off`), and applied live through
`MainWindow.set_reduce_motion()` which emits `reduceMotionChanged(bool)`.
When re-enabled, the core, visualizer, waveform and sweep timers restart on
the next tick/show. CPU smoke (2026-12-17, `windows` platform): with timers
stopped the window idles at ~0.05 s CPU per 2 s; navigating away or minimizing
stops every animation timer, returning to the same baseline.

## 7. Live system vitals (`faris/system_metrics.py`, `pages/home.py`)

The hero vitals panel shows real readings, never simulated data:

- **CPU load %** — `GetSystemTimes` deltas (fallback psutil if available).
- **Memory used / total GB · %** — `GlobalMemoryStatusEx`.
- **Network ↓/↑ B/s** — legacy `GetIfTable` byte counters (fallback psutil),
  with a bar scaled to 1 MB/s.
- `format_rate()` renders B/s, KB/s or MB/s.

`SystemMetrics.sample()` returns a `Snapshot` dataclass. If a reading cannot
be taken (missing API, first call after import, or sampling faster than
0.05 s since the last sample), the field is `None` and the UI shows
`Sampling…` / `Unavailable` rather than inventing a number. The home page
caches the last good CPU/network values so a transient `None` does not
overwrite a shown reading. The vitals timer stops when Home is hidden or the
window closes.

## 8. Settings additions

- Appearance card: a fixed-dark note ("FARIS uses a permanent dark HUD") and
  the `Reduce motion — disable page fades, holographic core and waveform
  animation` checkbox. There are no theme buttons.
- AI providers: provider rows and the add/edit form use `Card` glass panels;
  edit/delete `IconButton`s use token colours. No secret or key is ever shown
  again after saving.
- Privacy & network card unchanged in meaning: local-first, no telemetry,
  allowlist egress, mic off by default, keys never in logs/transcripts/audit.

## 9. Local verification screenshots

These captures are kept on disk for manual verification and are intentionally
excluded from the published repository; regenerate them locally when needed.

Captured on the real `windows` platform plugin at 1320×860 logical
(1650×1075 physical at DPR 1.25) against a temporary data directory seeded
with demo SQLite rows and two local providers (`ollama`, `studio`); no network
or real key is used. The generator script lives outside the repo
(`faris_shots.py` in the temporary working folder); the window is shown
before resizing, otherwise the platform clamps it to 1024×656.

| File | Shows |
|---|---|
| `home-dark.png` / `home-dark-final.png` | Home, dark HUD, live metrics, expanded AI core, all sections |
| `assistant-dark.png` | Assistant voice stage + empty state |
| `assistant-chat-dark.png` | Assistant transcript, streaming bubbles, footer wave |
| `settings-dark.png` | Settings appearance (fixed-dark note), providers, privacy |
| `activity-dark.png` | Audit trail table |
| `agents-dark.png` | Phase 4 placeholder |
| `memory-dark.png` | Phase 5 placeholder + real memory counts |
| `tasks-dark.png` | Phase 5 placeholder + real task counts |
| `notes-dark.png` | Phase 5 placeholder + real note counts |
| `files-dark.png` | Phase 6 placeholder |
| `skills-dark.png` | Phase 7 placeholder |

There are no light-theme screenshots: the light theme was removed in Phase 3.2.

Note: the offscreen Qt platform used by the test suite has no system fonts
(`QFontDatabase.families()` is empty), so it renders text as placeholder
boxes; screenshots must be captured with `QT_QPA_PLATFORM=windows`.

## 10. Verification and scaling

- `tests/test_ui.py` (43 tests) covers core/visualizer state rendering and
  distinct frames, level-driven static frames, animation only while visible
  and enabled, offline still animating, primary-card sweep, real mic/TTS
  wiring with mocked audio sources, busy/failure/recovery wiring incl. the
  4.5 s revert, provider/network/metrics, responsive home columns, streaming
  typing indicator + reduced motion, and reduce-motion persistence.
- `tests/test_voice_activity.py` (16 tests) covers RMS mapping, bus
  activation honesty, mic start/stop with a fake stream, and TTS envelope
  generation from a real synthesized WAV.
- Full suite: **89 tests OK** (see `TESTING.md`).
- Real-audio checks on this machine (2026-12-17): `sapi_available()` and
  `MicrophoneSource.available()` both true; SAPI synthesized a 200,650-byte
  WAV whose measured envelope had 114 frames, max level 0.862, 66 non-zero
  frames. Speaker playback itself was not exercised (it would make noise);
  level publication and the speaking state flip are covered by tests with a
  fake player.
- Scaling smoke test (real `windows` plugin subprocess, temp data dir):
  `QT_SCALE_FACTOR=1.25` → effective DPR 1.56; `QT_SCALE_FACTOR=1.5` →
  effective DPR 1.88. In both runs all ten pages built and laid out, the
  home page collapsed to single-column layout at the narrower logical width,
  the sidebar auto-collapsed, and `grab()` pixel size equalled logical size ×
  DPR (1500×938 and 1800×1125). No crashes or layout assertions failed.
- CPU smoke (`windows` platform): Home/Assistant idle ≈ 0.47–0.56 s CPU per
  2 s wall on one core while their 80 ms timers run; hidden/minimized pages
  stop all animation timers and idle at ≈ 0.06 s per 2 s (the Qt event-loop
  baseline with reduced motion even lower).

## 11. Known gaps / deliberate limits

- The reference comparison image was unavailable; visual comparison was
  against the written brief only.
- Live STT (faster-whisper), Piper TTS and wake-word models are optional
  packages that are not installed, so those pipelines could not be exercised;
  microphone levels (real `sounddevice` capture) and Windows SAPI TTS are the
  verified real-audio paths.
- No screen-reader audit has been run; accessible names/tooltips/focus
  styling exist on interactive controls, and the core/visualizer expose
  accessible name/description.
- High-DPI verified only via the smoke test above, not through automated
  visual regression.
