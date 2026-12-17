"""Settings workspace: appearance, provider configuration (keys stored only
through faris.security.secrets, never shown again), and privacy status."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout,
                               QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from faris import paths
from faris.config import PROVIDER_KINDS, ProviderSettings
from faris.security import secrets as secret_store
from faris.ui.pages.base import Page, clear_layout
from faris.ui.widgets import Badge, Card, EmptyState, IconButton


def _is_loopback(url: str) -> bool:
    from urllib.parse import urlparse
    host = (urlparse(url or "").hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")


class SettingsPage(Page):
    settingsChanged = Signal()

    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(window, parent)
        self._editing_id: str | None = None
        self._syncing_motion = False
        self._build()
        self.refresh()

    # ── construction ────────────────────────────────────────────────────────
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(16)

        # appearance
        appear = Card("Appearance", "FARIS uses one permanent deep-navy HUD theme "
                                    "with luminous cyan borders and glass panels.")
        theme_note = QLabel(
            "Theme: FARIS Dark (fixed). The palette never switches; every colour "
            "comes from the single FARIS design token set.")
        theme_note.setObjectName("CardHint")
        theme_note.setWordWrap(True)
        appear.body.addWidget(theme_note)
        self.reduce_motion_check = QCheckBox(
            "Reduce motion — disable page fades, holographic core and waveform animation")
        self.reduce_motion_check.setAccessibleName("Reduce motion")
        self.reduce_motion_check.setToolTip(
            "Keeps every screen readable and updates states instantly with no "
            "continuous animation. The core still shows its current state as a "
            "static image.")
        self.reduce_motion_check.toggled.connect(self._on_reduce_motion_toggled)
        appear.body.addWidget(self.reduce_motion_check)
        lay.addWidget(appear)

        # providers
        prov = Card("AI providers",
                    "No provider is enabled by default and nothing is contacted "
                    "until you enable one. Keys are stored with OS protection "
                    "(DPAPI on Windows) and are never shown again.")
        self.providers_box = QVBoxLayout()
        self.providers_box.setSpacing(10)
        prov.body.addLayout(self.providers_box)

        self.add_button = QPushButton("Add provider")
        self.add_button.setObjectName("PrimaryButton")
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(self._start_add)
        prov.body.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)

        self.form = Card()
        form_lay = self.form.body
        form_lay.setContentsMargins(16, 14, 16, 14)
        form_lay.setSpacing(10)
        self.form_title = QLabel("Add provider")
        self.form_title.setObjectName("CardTitle")
        form_lay.addWidget(self.form_title)
        fl = QFormLayout()
        fl.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        fl.setHorizontalSpacing(12)
        fl.setVerticalSpacing(9)
        self.id_input = QLineEdit()
        self.id_input.setPlaceholderText("e.g. ollama, openai, gemini")
        self.id_input.setAccessibleName("Provider id")
        self.kind_combo = QComboBox()
        self.kind_combo.addItem("OpenAI-compatible", "openai")
        self.kind_combo.addItem("Gemini", "gemini")
        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        self.base_url_input = QLineEdit()
        self.base_url_input.setPlaceholderText("http://127.0.0.1:11434/v1")
        self.model_input = QLineEdit()
        self.model_input.setPlaceholderText("e.g. llama3.1, gpt-4o-mini, gemini-2.5-flash")
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("API key — stored with OS protection")
        self.key_input.setAccessibleName("API key")
        self.local_check = QCheckBox(
            "Local endpoint (127.0.0.1) — no key needed, nothing leaves this machine")
        self.enabled_check = QCheckBox("Enabled")
        self.enabled_check.setChecked(True)
        fl.addRow("Id", self.id_input)
        fl.addRow("Type", self.kind_combo)
        fl.addRow("Base URL", self.base_url_input)
        fl.addRow("Model", self.model_input)
        fl.addRow("API key", self.key_input)
        fl.addRow("", self.local_check)
        fl.addRow("", self.enabled_check)
        form_lay.addLayout(fl)
        self.form_error = Badge("", "danger")
        self.form_error.setVisible(False)
        self.form_error.setWordWrap(True)
        form_lay.addWidget(self.form_error)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("GhostButton")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self._cancel_form)
        self.save_button = QPushButton("Save provider")
        self.save_button.setObjectName("PrimaryButton")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.clicked.connect(self._save_form)
        btns.addWidget(self.cancel_button)
        btns.addWidget(self.save_button)
        form_lay.addLayout(btns)
        self.form.setVisible(False)
        prov.body.addWidget(self.form)
        lay.addWidget(prov)

        # privacy & network
        privacy = Card("Privacy & network")
        self.protection_label = QLabel("")
        self.protection_label.setObjectName("RowLabel")
        self.protection_label.setWordWrap(True)
        privacy.body.addWidget(self.protection_label)
        for text in (
            "Telemetry: none. FARIS has no analytics and sends 0 bytes in the background.",
            "Outbound policy: only providers you enable can be contacted; the "
            "destination allowlist is enforced in code (faris.security.egress).",
            "Microphone: never opened automatically — push-to-talk only, and "
            "only when you turn it on. No camera or face features exist.",
            "API keys never appear in logs, transcripts or the activity trail.",
        ):
            lbl = QLabel("•  " + text)
            lbl.setObjectName("CardHint")
            lbl.setWordWrap(True)
            privacy.body.addWidget(lbl)
        data_row = QHBoxLayout()
        dlab = QLabel("Data directory")
        dlab.setObjectName("RowValue")
        self.data_dir_label = QLabel(str(paths.data_dir()))
        self.data_dir_label.setObjectName("Mono")
        self.data_dir_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        data_row.addWidget(dlab)
        data_row.addStretch(1)
        data_row.addWidget(self.data_dir_label)
        privacy.body.addLayout(data_row)
        lay.addWidget(privacy)
        lay.addStretch(1)

        scroll.setWidget(body)
        root.addWidget(scroll)

    # ── motion setting ──────────────────────────────────────────────────────
    def _on_reduce_motion_toggled(self, checked: bool) -> None:
        if self._syncing_motion:
            return
        self.main_window.set_reduce_motion(checked)

    def sync_reduce_motion(self, enabled: bool) -> None:
        self._syncing_motion = True
        try:
            if self.reduce_motion_check.isChecked() != bool(enabled):
                self.reduce_motion_check.setChecked(bool(enabled))
        finally:
            self._syncing_motion = False

    # ── form behavior ───────────────────────────────────────────────────────
    def _kind_changed(self, _index: int) -> None:
        kind = self.kind_combo.currentData()
        is_openai = kind == "openai"
        self.base_url_input.setEnabled(is_openai)
        self.local_check.setEnabled(is_openai)
        self.base_url_input.setPlaceholderText(
            "http://127.0.0.1:11434/v1" if is_openai else "Google Gemini (fixed endpoint)")
        if not is_openai:
            self.base_url_input.clear()
            self.local_check.setChecked(False)

    def _show_form(self, editing: ProviderSettings | None) -> None:
        self._editing_id = editing.id if editing is not None else None
        self.form_error.setVisible(False)
        self.key_input.clear()
        if editing is None:
            self.form_title.setText("Add provider")
            self.id_input.setReadOnly(False)
            self.id_input.clear()
            self.kind_combo.setCurrentIndex(0)
            self.base_url_input.setText("http://127.0.0.1:11434/v1")
            self.model_input.clear()
            self.key_input.setPlaceholderText("API key — stored with OS protection")
            self.local_check.setChecked(True)
            self.enabled_check.setChecked(True)
        else:
            self.form_title.setText(f"Edit provider · {editing.id}")
            self.id_input.setReadOnly(True)
            self.id_input.setText(editing.id)
            idx = self.kind_combo.findData(editing.kind)
            self.kind_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.base_url_input.setText(editing.base_url)
            self.model_input.setText(editing.model)
            self.key_input.setPlaceholderText(
                "Leave blank to keep the stored key" if editing.api_key_protected
                else "API key — stored with OS protection")
            self.local_check.setChecked(editing.local)
            self.enabled_check.setChecked(editing.enabled)
        self._kind_changed(self.kind_combo.currentIndex())
        self.form.setVisible(True)
        (self.model_input if editing else self.id_input).setFocus()

    def _start_add(self) -> None:
        self._show_form(None)

    def _start_edit(self, provider_id: str) -> None:
        pr = self.main_window.settings.provider(provider_id)
        if pr is not None:
            self._show_form(pr)

    def _cancel_form(self) -> None:
        self.form.setVisible(False)
        self._editing_id = None
        self.key_input.clear()
        self.form_error.setVisible(False)

    def _form_error(self, message: str) -> None:
        self.form_error.setText(message)
        self.form_error.setVisible(True)

    def _save_form(self) -> None:
        settings = self.main_window.settings
        pid = self.id_input.text().strip()
        kind = self.kind_combo.currentData() or "openai"
        base_url = self.base_url_input.text().strip()
        model = self.model_input.text().strip()
        key = self.key_input.text().strip()
        enabled = self.enabled_check.isChecked()
        local = self.local_check.isChecked() or _is_loopback(base_url)

        if not pid:
            return self._form_error("Provider id is required.")
        if " " in pid:
            return self._form_error("Provider id cannot contain spaces.")
        if kind not in PROVIDER_KINDS:
            return self._form_error("Unknown provider type.")
        if not model:
            return self._form_error("Model is required.")
        if kind == "openai" and not base_url:
            return self._form_error("Base URL is required for an OpenAI-compatible provider.")
        if kind == "openai" and not base_url.startswith(("http://", "https://")):
            return self._form_error("Base URL must start with http:// or https://.")
        if kind == "gemini":
            local = False

        existing = settings.provider(pid)
        editing_existing = existing is not None and self._editing_id == pid
        if self._editing_id and not editing_existing:
            return self._form_error("Cannot change the id of a provider being edited.")
        if existing is not None and not editing_existing:
            return self._form_error(f"A provider named '{pid}' already exists.")

        has_stored = bool(existing and existing.api_key_protected and existing.api_key())
        needs_key = (kind == "gemini") or (kind == "openai" and not local)
        if needs_key and not key and not has_stored:
            return self._form_error(
                "An API key is required for an external provider." if not local else
                "An API key is required for Gemini.")
        if key and not secret_store.available():
            return self._form_error(
                "OS secret protection is unavailable on this system, so the key "
                "was not saved.")

        if existing is None:
            pr = ProviderSettings(id=pid)
        else:
            pr = existing
        pr.kind = kind
        pr.base_url = base_url if kind == "openai" else ""
        pr.model = model
        pr.enabled = enabled
        pr.local = local
        if key:
            pr.set_api_key(key)
        settings.upsert_provider(pr)
        settings.save()
        self._cancel_form()

        scope = "local" if pr.local else "external"
        self.main_window.store.audit(
            "settings.provider_saved",
            f"{pr.id} ({pr.kind}, {scope}, {'enabled' if pr.enabled else 'disabled'})")
        self.settingsChanged.emit()
        self.refresh()

    def _delete_provider(self, provider_id: str) -> None:
        settings = self.main_window.settings
        settings.providers = [p for p in settings.providers if p.id != provider_id]
        if settings.active_provider == provider_id:
            settings.active_provider = ""
        settings.fallback_order = [x for x in settings.fallback_order if x != provider_id]
        settings.save()
        self.main_window.store.audit("settings.provider_removed", provider_id)
        if self._editing_id == provider_id:
            self._cancel_form()
        self.settingsChanged.emit()
        self.refresh()

    # ── provider rows ───────────────────────────────────────────────────────
    def _key_status(self, pr: ProviderSettings) -> tuple[str, str]:
        if not pr.api_key_protected:
            return ("Local — no key needed" if pr.local else "No API key", "muted")
        if not pr.api_key():
            return ("Stored key cannot be opened on this machine", "warn")
        if secret_store.is_protected(pr.api_key_protected):
            return ("Key stored securely (OS-protected)", "ok")
        return ("Key stored without OS protection — re-enter to protect", "warn")

    def _rebuild_providers(self) -> None:
        clear_layout(self.providers_box)
        settings = self.main_window.settings
        if not settings.providers:
            empty = QLabel("No providers configured. FARIS has no AI backend "
                           "until you add one.")
            empty.setObjectName("CardHint")
            empty.setWordWrap(True)
            self.providers_box.addWidget(empty)
            return
        tokens = self.main_window.palette_tokens
        for pr in settings.providers:
            frame = Card()
            frame.body.setContentsMargins(14, 12, 12, 12)
            frame.body.setSpacing(0)
            lay = QHBoxLayout()
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(10)
            frame.body.addLayout(lay)
            info = QVBoxLayout()
            info.setSpacing(5)
            line1 = QHBoxLayout()
            line1.setSpacing(8)
            name = QLabel(pr.id)
            name.setObjectName("RowLabel")
            line1.addWidget(name)
            is_local = pr.local or _is_loopback(pr.base_url)
            line1.addWidget(Badge("Local" if is_local else "External",
                                  "local" if is_local else "external"))
            line1.addWidget(Badge(pr.kind, ""))
            line1.addWidget(Badge("Enabled" if pr.enabled else "Disabled",
                                  "local" if pr.enabled else "muted"))
            line1.addStretch(1)
            info.addLayout(line1)
            detail = QLabel(pr.model + (f"  ·  {pr.base_url}" if pr.base_url else ""))
            detail.setObjectName("RowValue")
            detail.setWordWrap(True)
            info.addWidget(detail)
            key_text, key_kind = self._key_status(pr)
            key_row = QHBoxLayout()
            key_row.setSpacing(6)
            key_lbl = QLabel(key_text)
            key_lbl.setObjectName("Faint")
            key_row.addWidget(key_lbl)
            key_row.addStretch(1)
            info.addLayout(key_row)
            lay.addLayout(info, 1)
            edit_btn = IconButton("edit", f"Edit {pr.id}", tokens.text_muted)
            edit_btn.clicked.connect(lambda _c=False, pid=pr.id: self._start_edit(pid))
            delete_btn = IconButton("trash", f"Remove {pr.id}", tokens.danger)
            delete_btn.clicked.connect(lambda _c=False, pid=pr.id: self._delete_provider(pid))
            lay.addWidget(edit_btn)
            lay.addWidget(delete_btn)
            self.providers_box.addWidget(frame)

    # ── refresh ─────────────────────────────────────────────────────────────
    def refresh(self) -> None:
        self._rebuild_providers()
        self.sync_reduce_motion(bool(self.main_window.reduce_motion))
        if secret_store.available():
            self.protection_label.setText(
                "Secret storage: OS-protected secret storage is available on this "
                "computer (DPAPI current-user scope on Windows).")
        else:
            self.protection_label.setText(
                "Secret storage: OS protection is unavailable — API keys cannot "
                "be saved on this system.")
        self.data_dir_label.setText(str(paths.data_dir()))
