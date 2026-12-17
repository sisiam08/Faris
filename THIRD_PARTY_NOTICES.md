# FARIS — Third-Party Notices

*FARIS is independently authored and proprietary (see `faris/LICENSE`). It
uses third-party components under their own licenses. This file records them
and must ship with every FARIS distribution. It is a living document: update
it whenever a dependency is added or upgraded.*

## Reference-tree notice (not part of FARIS)

The development workspace also contains a separate original repository tree
(`main.py`, `ui.py`, `gui/`, `core/`, `actions/`, `providers/`, `memory/`,
`dashboard/`, `plugins/`, `agents/`, `locales/`, `models/`, `config/`,
`readme.md`, `setup.py`, `requirements.txt`, and the root `LICENSE`). It is
**not** authored by FARIS and is **not bundled** with FARIS. It is excluded
from this repository and governed by its own license; it is retained on disk
only as non-distributed reference material.

## Components used by FARIS

| Component | Used for | License | Notes |
|---|---|---|---|
| **PySide6-Essentials** 6.12.1 (Qt 6.12.1: QtCore, QtGui, QtWidgets; QtNetwork/QtSvg reserved) | Desktop UI | LGPL v3 elected (wheel metadata: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only) | Dynamic linking; see `docs/LGPL_COMPLIANCE.md`. Only QtCore/QtGui/QtWidgets imported so far. Do **not** install `PySide6-Addons` unless each module's license is verified — some add-on modules (e.g. QtCharts, QtDataVisualization) are GPL-only/commercial. |
| **Shiboken6** 6.12.1 | Python bindings for Qt | LGPL v3 (same license expression as PySide6) | Ships with PySide6; include its license. |
| httpx 0.29.0 (installed; declared `>=0.27`) | AI provider HTTP client | BSD-3-Clause | Includes transitive deps `anyio`, `certifi`, `h11`, `httpcore`, `idna`, `typing_extensions` (record exact licenses at release inventory). |
| sqlite3 (stdlib) | Local database | Public domain (SQLite) | Bundled with Python. |
| Python 3.13.7 (tested; supported 3.11–3.13) | Runtime | PSF License | Include PSF license in distribution. |
| cryptography | Non-Windows secret vault | Apache-2.0 OR BSD-3-Clause | Windows uses DPAPI; cryptography is imported lazily only on other platforms. |

## Optional voice components (user-installed)

| Component | Used for | License | Notes |
|---|---|---|---|
| sounddevice | Audio device enumeration and playback | MIT | Optional extra; installed by the user. |
| numpy | Audio buffers and level calculation | BSD-3-Clause | Optional extra; installed by the user. |
| faster-whisper (optional, user-installed) | Local STT | MIT | Downloads Whisper models from HuggingFace on explicit user action. |
| piper-tts (optional, user-installed) | Local TTS | MIT | Downloads voices from HuggingFace/rhasspy on explicit user action. |
| openWakeWord (optional, user-installed) | Wake word | Apache-2.0 | Model downloaded on explicit user action. |

## Planned integrations (not currently used or bundled)

| Component | Planned for | License | Notes |
|---|---|---|---|
| Playwright | Browser automation | Apache-2.0 | Browsers installed on explicit user action. |
| pyautogui | Desktop input | BSD-3-Clause | |
| pywinauto | Windows accessibility tree | BSD-3-Clause | Windows only. |
| send2trash | Recoverable deletes | BSD-3-Clause | |
| Pillow | Image handling | MIT-CMU (HPND) | |
| Optional cloud TTS (ElevenLabs) | Cloud voice | Service terms | Disabled unless the user enters their own key. |

## Verification obligations before distribution

1. Run `pip-licenses --from=mixed --format=markdown` on the **actual**
   packaged environment and append the full list here. The table above is the
   intended set, not a substitute for the generated inventory.
2. Include the full license texts for every component in the installer
   (`licenses/` directory): LGPL-3.0, GPL-3.0 (used by LGPL components as the
   tools/relinking license and by Qt's non-LGPL parts), PSF, MIT, BSD,
   Apache-2.0.
3. Include Qt/PySide6/Shiboken copyright notices verbatim.
4. Confirm no `PySide6-Addons` GPL-only module is imported (grep gate in CI).
5. Confirm the reference tree is excluded from the build (no original files
   in the PyInstaller datas/hidden-imports).

See `docs/LGPL_COMPLIANCE.md` for how LGPL obligations are met in the
packaged Windows application.
