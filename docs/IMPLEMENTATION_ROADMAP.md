# FARIS — Implementation Roadmap (Clean-Room)

*FARIS is built as a new package beside the reference app, from requirements,
under the user's own licence. Earlier audit and migration documents are
retained locally and are not part of this repository.*

## Guiding decisions

- **New package `faris/`.** No FARIS feature edits reference-app files.
- **PySide6** UI, **httpx** providers, **SQLite** storage, **faster-whisper /
  Piper** local voice, **Playwright** browser, **pyautogui/pywinauto**
  desktop, **PyInstaller + Inno Setup** packaging.
- **No developer infrastructure, no telemetry, allowlist-only egress.**
- **Destructive steps (removing the reference tree) require explicit user
  approval.** Nothing is committed or pushed.

## Approved decisions (locked)

Recorded from user approval before Phase 1/2 implementation:

1. **Toolkit: PySide6 Community Edition.** Install `PySide6-Essentials` only
   after verifying the exact version's LGPL obligations; no GPL-only add-on
   modules without separate approval; maintain Qt/Shiboken notices; ship
   license texts and `THIRD_PARTY_NOTICES.md`; LGPL compliance plan in
   `docs/LGPL_COMPLIANCE.md`; PySide6 does not make FARIS automatically
   compliant.
2. **FARIS licence: Proprietary.** `faris/LICENSE` covers only independently
   authored FARIS code; third-party licences and attribution stay intact
   (`THIRD_PARTY_NOTICES.md`).
3. **Reference tree: keep on disk until Phase 8.** Build in `faris/`; never
   import original modules at runtime; never bundle original source, assets,
   icons, prompts or branding; isolate from the distributable; verify FARIS
   runs independently before cutover; ask approval before archiving/deleting.
4. **Camera/face features: excluded from v1.** No hidden or background camera
   access.
5. **Independent data flow (mandatory):** no developer endpoints, no
   undisclosed connections, no telemetry/analytics by default, no automatic
   uploads/sync/plugin install, no background screen/mic/camera/file
   collection.
6. **Network security:** explicit outbound connection policy; every
   destination identifiable and documented; separate categories for provider
   APIs, public data sources, model downloads; user authorization required
   for optional cloud/Telegram integrations.
7. **Runtime verification (before Phase 8):** monitor actual outbound
   requests; verify DNS destinations and endpoints; test with network access
   disabled; confirm unconfigured providers cannot transmit; confirm local
   voice and memory work without unexpected external connections; document
   every permitted external connection.

## Phase status

| Phase | Status |
|---|---|
| 0 — Audit (reference app) | ✅ done (audit records retained locally) |
| 0b — Ownership / licence / external audit | ✅ done (`DATA_FLOW_AND_PRIVACY.md`, `LGPL_COMPLIANCE.md`; other audit records retained locally) |
| 0c — Approved decisions + FARIS licence + notices | ✅ done (`faris/LICENSE`, `THIRD_PARTY_NOTICES.md`) |
| 1 — FARIS scaffold + data + security core | ✅ done (`faris/store.py`, `faris/config.py`, `faris/security/`, tests) |
| 2 — AI + voice runtime | ✅ done (`faris/ai/`, `faris/voice/`, `faris/runtime/`, tests) |
| 3 — UI shell + assistant workspace | ✅ done (`faris/ui/`, `tests/test_ui.py`) |
| 3.1 — Premium sci-fi HUD redesign | ✅ done (`docs/UI_DESIGN.md`, `faris/ui/ai_core.py`, `faris/system_metrics.py`) |
| 3.2 — Dark-only HUD + expanded core + real voice animation | ✅ done, awaiting user review (`faris/ui/voice_visualizer.py`, `faris/voice/activity.py`, `faris/voice/tts.py`, 89 tests) |
| 4 — Agents + jobs | next — start only after the user approves the Phase 3.2 UI |
| 5 — Memory + productivity | |
| 6 — Automation + permissions | |
| 7 — Skills + hardening | |
| 8 — Packaging + docs + runtime verification | |

## Phase 1 — FARIS scaffold, data & security core

- Create `faris/` package, `pyproject.toml`, `requirements-faris.txt`.
- Move retained code: `core/store.py` → `faris/store.py`; `tests/test_store.py`
  import update.
- `faris/config.py`: typed settings model, JSON/kv backend, no secrets.
- `faris/security/secrets.py`: DPAPI (ctypes) protect/reveal, app-id bound,
  legacy-id support, never-raise fallback that is **surfaced to the user**.
- `faris/security/confirm.py`, `undo.py`, `audit.py` (SQLite-backed).
- Tests: store (retained), secrets round-trip + wrong-app-id rejection,
  audit append, config defaults.
- Exit: `python -m unittest discover` green; zero network on import.

## Phase 2 — AI + voice runtime

- `faris/ai/`: `base.py` (Provider protocol), `openai_compat.py`,
  `gemini.py`, `router.py` (user-configured fallback only), `prompts/`.
- Streaming + cancellation + error classification (auth/quota/unavailable).
- `faris/voice/`: `pipeline.py` (STT→LLM→TTS), `stt.py` (faster-whisper
  local, optional cloud), `tts.py` (Piper/OS, optional ElevenLabs),
  `wake.py` (openWakeWord opt-in), `ptt.py` (global hotkey), `devices.py`.
- Tests: mock provider streaming/cancel; router fallback with fake providers;
  no-egress test with local provider; secret redaction in logs.
- Exit: headless conversation turn works with a local mock provider; no
  outbound connection when using a local model.

## Phase 3 — UI shell + Assistant workspace

- `faris/ui/`: `bridge.py` (Qt signals), `window.py`, `theme.py`
  (dark/light), `workspaces/` rail + stacked pages, `widgets/`.
- Assistant page: chat transcript, input, voice state, provider indicator,
  confirmation banner, content/quiz panels.
- Tests: offscreen Qt load; bridge signal delivery; theme switch.
- Exit: app launches, chat round-trips with the Phase 2 runtime, every
  workspace opens a real (even if empty) page.
- **As built (2026-12-17):** `faris/ui/{app,window,theme,icons,widgets,workers}.py`
  and `faris/ui/pages/{base,placeholder,home,assistant,activity,settings}.py`;
  worker/signal boundary lives in `workers.py` (no separate `bridge.py`).
  10 workspaces (Home, Assistant, Activity, Settings real; Agents, Memory,
  Tasks, Notes, Files, Skills honest placeholders with real SQLite counts
  where tables exist). Verified with offscreen UI tests, real Windows
  platform startup, loopback streaming chat, and screenshots. (Voice capture
  was wired in Phase 3.2; the Phase 3 build had PTT listener + status only.)

## Phase 3.1 — Premium sci-fi HUD redesign (done, pending review)

- Direction: deep-navy command center with cyan/sky-blue luminous borders,
  glass panels, HUD bracket corners, blueprint grid backdrop and an abstract
  procedural **AI Core** (no characters, faces, humanoid robots, mascots or
  stock art).
- `faris/ui/theme.py` rewritten palettes + QSS; `faris/ui/ai_core.py` (six
  runtime states); `faris/ui/widgets.py` glass `Card`, `TypingIndicator`,
  `VoiceWave`, restyled controls; `faris/ui/pages/home.py` rewritten hero,
  live vitals from new `faris/system_metrics.py`, responsive sections;
  `faris/ui/pages/assistant.py` streaming typing/cursor, waveform, focus
  glow, compact footer; `faris/ui/pages/settings.py` reduce-motion setting
  and glass provider cards; placeholders/activity refreshed.
- Runtime states wired: unconfigured → `offline`, chat busy → `processing`,
  PTT → `listening`, failed turn → `error` (auto-reverts after 4.5 s);
  `speaking` exists in the API with no TTS trigger yet.
- `Settings.reduce_motion` persisted in `settings.json`, audited, applied
  live: stops core/typing/waveform timers and page/sidebar animations;
  static frames remain.
- Verified: 59 tests OK; scaling smoke at 1.25×/1.5×; 14 screenshots reviewed.
  Design reference image was absent from the repo, so comparison was against
  the written brief only.
- **Gate:** Phase 4 does not start until the user reviews and approves this
  UI.

## Phase 3.2 — Dark-only HUD, expanded core & real voice-reactive animation (done, pending review)

- Dark-only: removed the light palette, header/Settings theme controls,
  `Ctrl+Shift+T`, and the persisted `theme` setting; strengthened dark
  borders/glows. Legacy `theme` values in `settings.json` are ignored and
  dropped on save.
- `faris/ui/ai_core.py` expanded (depth motes, 36-tick ring, 5 orbital rings,
  8-node constellation, circuit spokes, expanding pulses, gradient sphere,
  level-reactive waveform, particles) with a real clamped `level` API;
  offline animates slowly instead of freezing. New
  `faris/ui/voice_visualizer.py` for the Assistant voice stage (48-bar voice
  ring + 21-bar spectrum + orb, flat at level 0).
- Real levels only, never generated: `faris/voice/activity.py`
  (`VoiceActivityBus`, RMS `level_from_rms`, real `MicrophoneSource`) and
  `faris/voice/tts.py` (SAPI WAV synthesis → measured `wav_envelope` →
  playback, `on_start`/`on_level`). `listening` only after capture starts;
  `speaking` only from the TTS start callback; failures report honestly and
  never stick. `Card(primary=True)` border sweep with a cached static layer
  and strip-only repaints (profile-driven CPU fix).
- Verified: 89 tests OK (43 UI + 16 voice activity); real SAPI WAV/envelope
  check (114 frames, max 0.862) and mic/SAPI availability on this machine;
  scaling smoke at 1.25×/1.5×; CPU smoke (hidden/minimized idles at baseline);
  12 dark screenshots. Live STT/Piper/wake packages are not installed, so
  those paths remain untestable here.
- **Gate:** Phase 4 does not start until the user reviews and approves this
  UI.

## Phase 4 — Agents + jobs

- `faris/agents/`: `registry.py`, `planner.py`, `executor.py`, `policy.py`,
  `verifier.py`, `profiles/*.md` (FARIS-authored).
- `faris/jobs/`: SQLite queue, checkpoints, budgets, cancel/steer/resume,
  scheduler/routines.
- Tests: agent lifecycle with stubbed model; policy refusal of unapproved
  tools; job resume after simulated crash; cancellation.
- Exit: a multi-step job completes, persists, and resumes after restart.

## Phase 5 — Memory + personal productivity

- `faris/memory/`: entities/relations, retrieval, prompt-core budget,
  optional one-way import from a reference JSON (user choice).
- `faris/productivity/`: tasks (priority/due/recurrence/categories/views),
  notes (search/tags/pin/archive/summarise), vocabulary (EN→Bangla, 5/day,
  SM-2 reviews, quiz, stats), reminders via the scheduler.
- Tests: persistence across restart; reminder fires with injected clock;
  vocabulary scheduling; memory retrieval.
- Exit: Tasks/Notes/Memory workspaces functional on real data.

## Phase 6 — Automation + permissions

- `faris/automation/`: `browser.py` (Playwright), `desktop.py` (pyautogui),
  `windows.py` (pywinauto), `files.py` (allowlisted roots, trash, preview),
  `screen.py` (on-request capture only).
- `faris/tools/`: the concrete tool set (weather, search, video, code,
  messaging, reminders), each declaring capabilities.
- Policy enforcement + confirmation tokens + audit for every tool.
- Tests: destructive actions require token; disallowed path denied;
  browser task on a local fixture page.
- Exit: browser + desktop + file tools work behind policy; audit populated.

## Phase 7 — Skills + security hardening

- `faris/skills/`: manifest schema (`capabilities`, `network`, `packages`),
  loader, trust labels, first-activation confirmation, enable/disable.
- Security pass: egress inventory, `shell=True` audit, log redaction test,
  backup/restore, data export/delete.
- Exit: security checklist green; no secrets in logs; no unapproved egress.

## Phase 8 — Packaging + documentation

- PyInstaller/Nuitka build; Inno Setup installer; FARIS icon; first-run
  wizard; run-at-login option; uninstaller.
- Docs: `SYSTEM_DESIGN.md`, `TESTING.md`, `INSTALLATION.md`,
  `API_AND_TOOLS.md`, `THIRD_PARTY_NOTICES.md`.
- Exit: installer built **and installed** on this machine; app launches from
  install; measured startup + idle memory recorded.

## Reference-tree cutover (after Phase 8, user approval)

1. Move reference app to `reference/mark-lviii/` (excluded from build).
2. Update `README.md`/`LICENSE`/packaging for FARIS.
3. With approval, delete `reference/`.

## Test gates (every phase)

- `python -m unittest discover -s tests` green.
- Offscreen Qt smoke test where UI is touched.
- No-egress + no-secrets-in-logs tests stay green.
- No reference-app file modified.
