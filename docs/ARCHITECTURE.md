# ULTRON 2.0 — Architecture

Phase 0 proposal. Last updated 2026-10-23. Nothing in this document is implemented yet;
it is the design the implementation phases will follow once approved.

## 1. Goals that shape the design

- **One process, clean lifecycle.** Every subsystem (UI server, microphone, scheduler,
  camera, LLM client) is a service with `start()` and `stop()` so the assistant can start,
  run, stop and restart without leaking the mic, camera or background threads. The
  previous iteration leaked all three.
- **Deterministic first, LLM second.** Ordinary desktop commands ("open chrome", "volume
  up", "remind me at 7:30 am") are routed by phrase tables and never touch an LLM.
  Free-form questions go to the LLM. The LLM can *propose* tool calls, never execute code.
- **Tools are the only way to act.** Every side effect goes through a registered tool with a
  typed argument model, a permission level, a timeout, and an audit entry.
- **UI is a view.** The control panel renders state it is given and sends user events back.
  It holds no business logic.
- **Local by default.** STT, TTS fallback, LLM (Ollama) and storage all work without
  internet. Cloud providers are optional upgrades behind the same interfaces.

## 2. Package layout

```
Ultron 2.0/
├─ ultron/                      Python package (src layout kept flat for a desktop app)
│  ├─ __main__.py               `python -m ultron` → app.main()
│  ├─ app.py                    Supervisor: builds services, starts/stops them in order
│  ├─ config.py                 Pydantic settings: config.toml + .env + CLI overrides
│  ├─ logging_setup.py          Structured logging (console + rotating file), secret redaction
│  ├─ errors.py                 UltronError hierarchy (ConfigError, ToolError, ProviderError…)
│  ├─ events.py                 In-process event bus (typed dataclass events, asyncio.Queue)
│  ├─ core/
│  │  ├─ assistant.py           Turn loop: transcript → router → tool/LLM → reply → TTS
│  │  ├─ startup.py             Online probe, greeting, boot diagnostics
│  │  └─ state.py               AssistantState (idle/listening/thinking/speaking/error)
│  ├─ voice/
│  │  ├─ audio_io.py            Device listing, mic capture (sounddevice), VAD, playback
│  │  ├─ stt.py                 STT interface + FasterWhisperSTT (+ optional cloud STT)
│  │  ├─ tts.py                 TTS interface + EdgeTTS, PiperTTS, SapiTTS
│  │  └─ wake.py                Wake-word interface + OpenWakeWord (Phase 7)
│  ├─ router/
│  │  ├─ intents.py             Intent dataclasses / enums
│  │  ├─ phrases.py             English + Hinglish phrase tables, longest-match first
│  │  ├─ router.py              text → Intent | None (deterministic)
│  │  └─ workflows.py           Multi-step flows (Phase 7)
│  ├─ tools/
│  │  ├─ base.py                Tool base class: name, ArgsModel (pydantic), permission, timeout
│  │  ├─ registry.py            Registration, lookup, JSON-schema export for the LLM, plugin discovery
│  │  ├─ apps.py                open_application (allowlist), close_window
│  │  ├─ web.py                 open_website, search_web, play_media
│  │  ├─ browser.py             browser_navigate, browser_extract, tab control (Playwright)
│  │  ├─ media.py               media_control (play/pause/seek/volume via window-focused keys)
│  │  ├─ system.py              system_status, set_volume, set_brightness, battery
│  │  ├─ notes.py               create_note, list_notes, create_reminder, create_task
│  │  └─ documents.py           search_documents (Phase 6)
│  ├─ llm/
│  │  ├─ base.py                LLMProvider interface: chat(), stream(), tool_call()
│  │  ├─ ollama_provider.py     Local inference
│  │  ├─ cloud_provider.py      Optional OpenAI-compatible provider
│  │  └─ orchestrator.py        Prompt assembly, tool-call validation, retries, timeouts
│  ├─ memory/
│  │  ├─ db.py                  SQLite connection, migrations
│  │  ├─ models.py              Row dataclasses
│  │  ├─ repositories.py        preferences, conversations, notes, tasks, reminders, audit
│  │  └─ scheduler.py           Reminder/alarm service (single thread, start/stop)
│  ├─ rag/                      Phase 6: extract, chunk, embed, retrieve, cite
│  ├─ vision/                   Phase 7: camera service (explicit on/off), VLM query
│  ├─ integrations/
│  │  ├─ notify.py              winotify toasts
│  │  ├─ windows.py             Window enumeration/focus helpers (ctypes), used by media/apps
│  │  └─ network.py             Online probe
│  └─ ui/
│     ├─ server.py              Eel bootstrap, exposes Python functions, pushes state events
│     └─ web/                   index.html, styles.css, app.js, orb.js (Three.js), assets/
├─ tests/                       pytest; unit tests per package, no real mic/camera/keys
├─ docs/                        This folder
├─ config.example.toml          Default settings (checked in)
├─ .env.example                 Placeholders only
├─ pyproject.toml               Project metadata, dependencies, tool config (ruff, pytest)
├─ README.md
└─ .gitignore
```

Data lives outside the repo tree by default (`%LOCALAPPDATA%\Ultron_2.0\`): `ultron.db`,
`logs/`, `models/`, `documents index/`. Paths are configurable.

## 3. Runtime components and responsibilities

| Component | Thread / loop | Owns | Talks to |
|---|---|---|---|
| `app.Supervisor` | main thread | Service list, ordered start/stop, signal handling, Stop button | everything |
| `ui.server` (Eel) | Eel's own thread + Chromium app window | WebSocket to the page | event bus (subscribe state), assistant (user events) |
| `voice.audio_io.Microphone` | PortAudio callback thread | `sounddevice.InputStream`, `Segmenter` (energy gate, noise calibration), half-duplex mute while speaking | emits `MicLevel`, `AudioSegment`, `ListeningChanged` |
| `voice.stt.Transcriber` | `transcriber` thread (GPU/CPU bound) | `FasterWhisperSTT` (model load, Silero VAD, no-speech filtering) | consumes `AudioSegment`, emits `Transcript` then `TextInput(source="voice")` |
| `core.assistant.Assistant` | `assistant` thread | the turn state machine, `Speaker` handle | consumes `TextInput`/`SpeakRequest`/`ListeningChanged`, emits `Reply`, `StateChanged`; later: router, orchestrator, tools |
| `voice.tts.Speaker` | runs on the caller's (assistant) thread; blocking `speak()` | provider chain (Edge → SAPI), `AudioPlayer` (miniaudio decode, sounddevice playback, cancel flag) | emits `SpeechLevel` (for the orb) |
| `memory.scheduler` | one thread, wakes on `Event.wait(timeout)` | due reminders/alarms | notify, tts |
| `vision.CameraService` | thread, only while enabled | `cv2.VideoCapture` | emits frames to the VLM tool on request |
| `tools.registry` | — | tool instances | audit repository |

### Threading rules
- Blocking work (Whisper, TTS synthesis, Playwright, DB) never runs on the Eel thread or
  inside the audio callback.
- Communication is through `events.EventBus` (typed events on `queue.Queue`/`asyncio.Queue`),
  never through files. `input.txt` is gone.
- Every service exposes `stop(timeout)` and the supervisor stops them in reverse start order.
  A `stop()` that does not finish in time is logged as a leak, not ignored.

## 4. Command flow

```
mic ──► VAD segment ──► STT ──► Transcript(text, lang, confidence)
                                      │
                                      ▼
                       ┌─── router.route(text) ───┐
                       │                          │
                 Intent found                 no intent
                       │                          │
                       ▼                          ▼
          registry.get(intent.tool)      llm.orchestrator.ask(text, history)
                       │                          │
          args = ArgsModel(**slots)      may return ToolCall(name, args_json)
                       │                          │
                       └────────► permission check ◄────────┘
                                      │
                      allowlisted / needs_confirmation / denied
                                      │
                      ┌───────────────┼────────────────┐
                      ▼               ▼                ▼
                 run tool      UI confirm dialog     reply "I can't do that"
                 (timeout)      → run or cancel
                      │
                      ▼
                audit row + Reply(text, status) ──► TTS ──► orb swell
```

Key points:
- `route()` is pure and unit-testable: `"10 second aage badhao"` must map to
  `media_control(seek=+10)` and `"aage badhao"` to `media_control(seek=+5)`; the phrase
  table is sorted longest-first so this cannot regress.
- Tool arguments are validated by pydantic **before** anything runs, whether they came from
  the router or from the LLM.
- Permission levels: `safe` (read-only, e.g. `system_status`), `local_action` (opens an app
  or site; allowed without confirmation), `consequential` (delete, send message, submit
  form, purchase, shell command → **always** confirm in the UI).
- The LLM receives tool JSON schemas and conversation history. Its output is parsed as a
  structured tool call or plain text. Any attempt to return code is treated as text.

## 5. UI

- **Eel** serves `ultron/ui/web/` in a Chromium app window (Edge WebView2 or Chrome, both
  present on this machine).
- Panel sections: reactive orb (Three.js, inherited concept from the previous iteration),
  state badge (idle/listening/thinking/speaking), live transcript, assistant reply, activity
  feed (tool runs with status), command history, text input fallback, Stop button, settings
  (mic device, voice, LLM provider, wake word on/off, camera on/off, data controls).
- Python → JS: `eel.on_state(json)`, `eel.on_transcript(json)`, `eel.on_level(float)`,
  `eel.on_activity(json)`, `eel.ask_confirmation(json)`.
- JS → Python: `eel.submit_text(text)`, `eel.press_mic()`, `eel.stop()`,
  `eel.confirm(id, ok)`, `eel.update_setting(key, value)`.
- The orb's speech swell uses the `SpeechLevel` envelope from TTS, the same idea that was
  verified visually in the previous iteration (scale ≈ 0.78–1.38, camera fixed).

## 6. Persistence (SQLite)

Tables (Phase 5 unless noted): `preferences(key, value, updated_at)`,
`conversations(id, started_at)`, `messages(id, conv_id, role, text, created_at)`,
`notes(id, title, body, created_at, updated_at)`, `tasks(id, title, due_at, done_at)`,
`reminders(id, kind alarm|reminder, fire_at, text, fired_at, cancelled_at)`,
`contacts(id, name, phone)`, `audit(id, at, tool, args_redacted, status, duration_ms)` (Phase 3),
`documents` / `chunks` / `embeddings` (Phase 6).

Rules: API keys never enter any table or log. A "Data" settings page lists what is stored and
offers per-table delete. Migrations are plain numbered SQL files applied at startup.

## 7. Voice stack (implemented in Phase 2)

| Concern | Choice | Why | Fallback |
|---|---|---|---|
| Mic capture | `sounddevice` (PortAudio) 30 ms float32 frames at 16 kHz, resampled if the device refuses 16 kHz | Device enumeration, callback API | — |
| Utterance detection | `Segmenter`: RMS gate (3× measured noise floor, min 0.006), 700 ms silence ends, 300 ms minimum, 15 s cap | Cheap, deterministic, tunable in config | `voice.vad_threshold` fixed value |
| Noise rejection | faster-whisper's bundled Silero VAD + per-segment `no_speech_prob ≤ 0.35` + utterance confidence ≥ 0.3 | Measured separation between speech and phantoms (TESTING.md) | thresholds in `[stt]` |
| Language | `detect_language` restricted to `assistant.languages`; `stt.language` forces one; `hotwords = assistant.name` | Free detection returned Portuguese/Welsh for noise | — |
| Device loss | PortAudio `finished_callback` → error + listening off, re-enable allowed | Otherwise the panel would say LISTENING forever | — |
| STT | `faster-whisper` `small`: cuda/float16 → cpu/int8 | 1.3 s load, 0.3–1.0 s per utterance on the RTX 5060; ~3 s on CPU | `stt.device`, `stt.model` |
| TTS online | `edge-tts` `en-US-EricNeural` +15 % | Natural voice, 1.2–2.4 s per sentence | SAPI |
| TTS offline | Windows SAPI via `pyttsx3` (`save_to_file` → WAV) | Zero setup, always present | — |
| Playback | `miniaudio` decode → mono float32 48 kHz → `sounddevice.play`, 50 ms RMS envelope → `SpeechLevel` | One cancellable path for both voices, drives the orb | — |
| Duplex | Half: mic frames dropped while THINKING/SPEAKING | No AEC in the stack | barge-in later with wake word |
| Wake word | `openWakeWord` (Phase 8) | Local, no key | the Mic button |

Voice event flow:

```
InputStream callback ─► Segmenter ─► AudioSegment ─► Transcriber ─► Transcript
      │                                                             └► TextInput(voice) ─► Assistant
      └► MicLevel (≈11/s) ─► UIServer ─► orb                                │
                                                                            ▼
                                            Reply ─► UIServer     Speaker.speak() (blocking on the
                                                                   assistant thread) ─► SpeechLevel ─► orb
```

GPU status: `ctranslate2 4.8.3` runs on this Blackwell GPU (`sm_120`) with float16; measured
numbers are in `TESTING.md`. CPU int8 remains the acceptance baseline and is selected
automatically when CUDA is unavailable.

## 8. LLM stack decisions (for Phase 4)

- Ollama is installed with `gemma3:1b`. Phase 4 should pull a tool-capable model that fits
  in ~5 GB VRAM alongside Whisper `small` (~1 GB) — candidates: `qwen3:4b`, `llama3.2:3b`,
  `gemma3:4b`. Actual VRAM will be measured with `nvidia-smi` and recorded in
  `docs/TESTING.md`.
- `LLMProvider` interface: `chat(messages, tools, timeout) -> Reply | ToolCall`,
  `health() -> bool`. Ollama's native tool-calling API is preferred over prompt-parsing.
- Cloud provider is optional, configured by `.env`, and chosen only when the user sets it.
- LangGraph is deferred until a workflow needs branching state (Phase 7).

## 9. Browser and desktop automation (for Phase 3)

- **Playwright** (Chromium, persistent context in `%LOCALAPPDATA%\Ultron_2.0\browser`) for
  navigate/extract/search. It owns its own browser, so hotkeys never hit the wrong window.
- Opening a URL in the **user's** browser stays a simple `os.startfile(url)` /
  `webbrowser.open`.
- `pyautogui` is used only for `media_control` and only after `integrations.windows`
  confirms the foreground window is the intended browser/player; otherwise the tool returns
  a clear "player is not in front" result. `pyautogui.FAILSAFE` stays on.
- `open_application` resolves spoken names against an allowlist (`config.toml`
  `[apps]` table: name → exe path or Start-menu name). Unknown names are rejected with a
  reply, never passed to `subprocess`.

## 10. Vision (for Phase 7)

- Camera is off unless the user turns it on in the UI or asks "what is this" (which turns it
  on for one capture, shows a camera badge, and releases it).
- VLM: local via Ollama (`moondream` ~1.7 GB or `llava:7b` ~4.7 GB, mutually exclusive with
  a larger chat model in VRAM) or cloud. Budget is measured, not assumed.
- Hand-gesture orb control from the previous iteration is optional and opt-in; it ran
  MediaPipe on the main thread and worked on this machine.

## 11. Configuration and secrets

- `config.toml` (non-secret settings: devices, model names, voice, allowlisted apps, site
  catalogue, feature flags). `config.example.toml` is checked in; the real file is not.
- `.env` for secrets (`OPENAI_API_KEY`, etc.). `.env.example` has placeholders.
- `ultron.config.Settings` (pydantic-settings) merges toml + env + CLI and validates at
  startup; `python -m ultron --check` prints diagnostics and exits.

## 12. Cross-cutting

- Logging: `logging` with a JSON-ish formatter to `logs/ultron.log` (rotating) and colour
  console; a `SecretFilter` redacts anything that looks like a key.
- Errors: subclasses of `UltronError`; services report failures as `Error` events the UI
  shows, never silent `except: pass`.
- Tests: `pytest`; hardware boundaries (`sounddevice`, `pyautogui`, `cv2`, Ollama, Eel) are
  behind small interfaces with fakes so the suite runs with no mic, camera or window.
- Lint/format: `ruff`. Type checking: `mypy` on `ultron/` (strict where practical).
