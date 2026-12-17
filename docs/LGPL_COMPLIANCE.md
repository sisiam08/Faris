# FARIS — LGPL Compliance Plan (PySide6 / Qt)

*Decision: FARIS uses **PySide6 Community Edition** (LGPL v3). PySide6 makes
the application easier to license, but it does **not** make FARIS
automatically compliant. This document records the obligations and how the
packaged Windows application will meet them.*

## 1. What is used

**Verified for the Phase 3 installation (2026-12-17, project venv `.venv/`,
Python 3.13.7):**

- **PySide6-Essentials 6.12.1** (Qt 6.12.1): only `PySide6.QtCore`,
  `PySide6.QtGui`, `PySide6.QtWidgets` are imported today (QtNetwork, QtSvg
  may be used later if reviewed).
- **shiboken6 6.12.1** (bindings).
- Wheel license metadata (both packages):
  `License-Expression: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`.
  FARIS elects **LGPL v3**.
- **No PySide6-Addons** is installed or imported (grep over `faris/`
  confirms only the three modules above; no QtCharts, QtDataVisualization,
  QtWebEngine, QtMultimedia imports).
- Version pinned in `requirements-faris.txt` and `pyproject.toml`
  (`PySide6-Essentials==6.12.1`).

**Note on license texts in the installed wheels:** the 6.12.1
`PySide6_Essentials` and `shiboken6` dist-info directories each ship
`licenses/LicenseRef-Qt-Commercial.txt` plus SBOM files, but not the full
LGPL-3.0 / GPL-3.0 text files. The Phase 8 packaging step must add the
complete LGPL-3.0 and GPL-3.0 texts (from the pinned Qt/PySide6 source
release) to the installer's `licenses/` directory; this is a release blocker
until done.

## 2. LGPL v3 obligations and how FARIS meets them

| Obligation | How FARIS complies |
|---|---|
| **Dynamic linking** (LGPL §4) | PySide6/Qt are used as shared libraries (`.dll` / `.pyd`). The packaged app is a **one-directory** build where Qt DLLs are separate files, not statically linked into the executable. |
| **User can replace the library** (relink / swap) | Qt DLLs are shipped as standalone files in `<install>/Qt/` (or beside the exe). The user may replace them with their own compatible builds. No technical measure blocks replacing the Qt libraries. |
| **Give effective access to the LGPL source** | We distribute unmodified upstream PySide6/Qt wheels. Source is available from the Qt Company / PySide6 project at the exact pinned version; the installer ships a `licenses/QT_SOURCE_OFFER.txt` with the exact version and URLs, and the license texts. (If FARIS ever modifies Qt itself — it does not — the modified source would be provided.) |
| **Notices / license texts** | Installer ships `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt`, Qt/PySide6/Shiboken copyright notices, and this notice summary; `THIRD_PARTY_NOTICES.md` is included in the install and in the repo. |
| **No additional restrictions** | FARIS's proprietary license (`faris/LICENSE`) applies only to FARIS code and explicitly does not restrict rights granted by third-party licenses. |
| **No anti-reverse-engineering terms blocking relinking** | FARIS's license contains no term prohibiting replacement of the LGPL libraries. |
| **Attribution of changes** | FARIS does not modify Qt/PySide6. If a patch is ever applied, it will be published and documented. |

## 3. Packaging recipe (Phase 8)

1. Build with PyInstaller **onedir** (not onefile): `--collect-all PySide6`
   is avoided where possible; only the Qt plugins needed are included via
   `--collect-submodules`/`--add-data` for `platforms/`, `imageformats/`,
   `styles/`.
2. Verify in the built folder: `PySide6*.dll`, `Qt6*.dll`, `shiboken6*.dll`
   are separate files and can be replaced by the user.
3. Do **not** apply `--onefile`; it extracts DLLs to a temp dir, making
   replacement/relinking impractical and weakening LGPL compliance.
4. Add `licenses/` (all texts) and `THIRD_PARTY_NOTICES.md` to the installer.
5. Inno Setup: install per-user, no admin, uninstaller included.
6. Include the Qt version string in the About dialog and `THIRD_PARTY_NOTICES`.

## 4. CI / review gates

- [x] `faris/` imports only `PySide6.QtCore`, `QtGui`, `QtWidgets` (verified
      2026-12-17; later `QtNetwork`, `QtSvg`, `QtMultimedia` only after
      review).
- [x] `requirements-faris.txt` pins `PySide6-Essentials` (not `PySide6` meta
      package, which pulls Addons). `pyproject.toml` matches.
- [ ] `THIRD_PARTY_NOTICES.md` regenerated with `pip-licenses` at release
      (pinned versions recorded for Phase 3; full generated inventory and
      bundled LGPL/GPL texts pending Phase 8).
- [ ] Built installer checked for: no reference-tree files, present
      `licenses/` dir, separate Qt DLLs, working replacement test (swap a
      harmless Qt DLL copy and confirm the app still starts).

## 5. What this document does not claim

It is not legal advice. Before commercial release, the packaged artifact and
generated license inventory should be reviewed by someone qualified in
open-source licensing for the target jurisdictions.
