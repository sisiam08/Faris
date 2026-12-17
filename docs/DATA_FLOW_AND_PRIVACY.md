# FARIS — Data Flow & Privacy

*What data FARIS handles, where it is stored, what leaves the machine, and the
controls the user has. This document is the privacy contract for FARIS; the
app must be verifiable against it.*

## 1. Principles

1. **Local-first.** Everything is stored on the user's machine unless a
   feature the user invoked needs a remote service.
2. **Explicit egress.** No personal data leaves the machine without a
   configured provider or a user-initiated request.
3. **No developer infrastructure.** There is no server of ours to send
   anything to.
4. **Visible capture.** Microphone/screen/camera state is always shown; no
   hidden recording.
5. **User owns the data.** Export and delete are treated as first-class
   requirements for the features that store user data.

## 2. Data classes

| Class | Examples | Sensitivity |
|---|---|---|
| Audio (live) | Microphone stream | High — personal |
| Transcripts | Recognised speech, chat messages | High |
| Screen content | Captured frames / OCR text | High |
| Clipboard | Copied text | High |
| Files | Documents the user asks FARIS to read | High |
| Memory | Facts, preferences, projects, people | High |
| Personal productivity | Tasks, notes, vocabulary progress | Medium |
| Settings | Preferences, provider config | Low–medium |
| Secrets | API keys, bot tokens | Critical |
| Audit log | Actions taken, confirmations | Medium |
| Diagnostics | Local crash/error logs | Low (must exclude secrets) |

## 3. Storage map (FARIS)

| Data | Where | Protection |
|---|---|---|
| Settings | `settings.json` in the FARIS data directory | Plaintext (non-secret only) |
| Secrets (API keys, tokens) | OS-protected blob (DPAPI on Windows) stored in `settings.json` | DPAPI user scope; app-id bound; never plaintext on disk |
| Chat/transcripts | `faris.db` conversations/messages | Local file; optional at-rest encryption later |
| Memory entities/relations | `faris.db` | Local |
| Tasks/notes/vocabulary | `faris.db` | Local |
| Jobs/checkpoints | `faris.db` | Local |
| Audit events | `faris.db` `audit_events` | Append-only |
| Logs | `logs/faris.log` (rotating) | No secrets; redaction test enforced |
| Backups | User-chosen folder, `*.db` copies | User controls location |

`faris.db` is the default data home for conversations and structured records;
non-secret configuration lives in `settings.json` beside it. Nothing is synced
anywhere.

## 4. Egress flow (per feature)

```
Microphone ──► STT ──┬─ local (faster-whisper) ──► stays on machine
                     └─ cloud provider ─────────► provider (user key)
Text/context ─────────► LLM provider ────────────► provider (user key)
Web search/fetch ─────► search engine / site ────► query/URL only
Weather ──────────────► Open-Meteo / Nominatim ──► place name only
TTS ──────────────────┬─ local (Piper/system) ───► stays on machine
                      └─ cloud (ElevenLabs) ─────► text to speak
```

Every arrow above is either local or a service the user configured/invoked.
There is no arrow to the project's authors.

## 5. Consent & visibility requirements

- **Provider banner:** the UI always shows which provider is answering
  (local vs cloud) and whether audio/text is being sent.
- **First-use disclosure:** first time a cloud provider is used, state what is
  sent and to where; require an explicit continue.
- **Microphone:** push-to-talk default; continuous listening only if the user
  enables wake word; a persistent indicator whenever the mic is open.
- **Screen/clipboard:** only read on an explicit user action; never polled.
- **Files:** only paths the user names or that are under allowlisted roots.
- **Downloads/uploads:** show source/destination and size before starting.

## 6. Data controls the user must have

- **View** all stored data (memory explorer, chat history, audit log).
- **Edit/delete** any memory entity, note, task, conversation.
- **Export** everything to a portable archive (JSON + attachments).
- **Delete all** with confirmation (and a backup prompt).
- **Clear secrets** and rotate keys from Settings.
- **Disable** any network feature; the app must remain usable offline with a
  local model (if configured) or degraded gracefully.

## 7. Retention

- Conversations: kept until the user deletes them; a retention setting
  (e.g. "delete chats older than N days") is optional.
- Audit log: kept; user can clear.
- Logs: rotated, capped, deletable.
- Jobs: finished jobs pruned by count/age; user-configurable.

## 8. Threat notes

- DPAPI protects secrets from file theft, **not** from malware running as the
  same user — FARIS must not overclaim.
- Local SQLite is not encrypted by default; document this. Optional SQLCipher
  or field encryption is a future item, not v1.
- A configured cloud provider sees whatever the user sends it; that is the
  user's choice and is disclosed.
- Backups contain personal data; the backup UI must say so.

## 9. Verification tests (privacy regressions)

- [ ] Startup and idle produce **zero** network connections.
- [ ] With a local model configured, a full chat turn makes no outbound
      connection.
- [ ] No secret value appears in any log line (grep test on a scripted
      session).
- [ ] Deleting a conversation/memory removes it from the DB (row count).
- [ ] Export → re-import round-trip preserves data without secrets.
- [ ] Mic indicator is on whenever the stream is open (UI test).
