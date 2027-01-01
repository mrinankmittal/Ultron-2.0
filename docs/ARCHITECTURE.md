# ULTRON 2.0 — Architecture

Phase 0 proposal, last updated 2026-10-24. Phases 1–4 are implemented along these lines;
sections marked for a later phase are still the plan.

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
│  │  ├─ confirm.py             ConfirmationGate: ask the panel, default to no
│  │  ├─ battery.py             BatteryWatch: spoken + toast alert once per discharge
│  │  ├─ startup.py             Online probe, greeting, boot diagnostics
│  │  ├─ packaging.py           extras inventory, settings report, ship-file list
│  │  ├─ verify.py              ruff + format + pytest + mypy (`--verify`)
│  │  └─ state.py               AssistantState (idle/listening/thinking/speaking/error)
│  ├─ voice/
│  │  ├─ audio_io.py            Device listing, mic capture (sounddevice), VAD, playback
│  │  ├─ stt.py                 STT interface + FasterWhisperSTT (+ optional cloud STT)
│  │  ├─ tts.py                 TTS interface + EdgeTTS, PiperTTS, SapiTTS
│  │  └─ wake.py                Phrase wake gate (name + hold window; typed input never gated)
│  ├─ router/
│  │  ├─ intents.py             Intent dataclass
│  │  ├─ phrases.py             English + Hinglish + Devanagari phrase table
│  │  ├─ hindi.py               Devanagari → Latin transliteration, spelling squash
│  │  ├─ router.py              text → Intent | None (exact longest-match, then guarded fuzzy)
│  │  └─ workflows.py           Named multi-step flows (real tools only; `{last}` chaining)
│  ├─ tools/
│  │  ├─ base.py                Tool[Args]: name, pydantic Args, Risk, timeout, run()
│  │  ├─ registry.py            Registration, lookup, JSON-schema export for the LLM
│  │  ├─ runner.py              One worker thread with a deadline per tool call
│  │  ├─ factory.py             build_registry(): the real Windows backends
│  │  ├─ apps.py                open_application (allowlist)
│  │  ├─ web.py                 open_website, search_web, play_media (user's browser / app)
│  │  ├─ destinations.py        official search URLs for catalogued sites and apps
│  │  ├─ browser.py             BrowserSession (Playwright thread), browser_navigate, browser_extract
│  │  ├─ media.py               media_control (media keys; arrows only when a player is in front)
│  │  ├─ system.py              system_status
│  │  ├─ volume.py              set_volume (pycaw)
│  │  ├─ brightness.py          set_brightness (wmi)
│  │  ├─ power.py               power_action (lock / abort; shutdown / restart / sleep confirmed)
│  │  ├─ notes.py               create_note, list_notes, create_reminder, create_task (Phase 5)
│  │  ├─ documents.py           index_documents, search_documents, list_documents
│  │  ├─ weather.py             get_weather (Open-Meteo; India/world snapshots)
│  │  ├─ places.py              Indian states/cities + country capitals
│  │  ├─ news.py                get_news (official India + world RSS channels)
│  │  ├─ research.py            research_topic (Wikipedia REST), deep_research
│  │  ├─ media_intel.py         analyze_media, ask_meeting (YouTube / local recording notes)
│  │  ├─ water.py               log_water, water_status (daily hydration log)
│  │  ├─ travel.py              plan_trip (OSM flights + hotels; optional paid search keys)
│  │  ├─ coding.py              code_assist (explain / review / draft / write / pytest)
│  │  ├─ whatsapp.py            send_whatsapp / call_whatsapp (Desktop message or video call)
│  │  ├─ voices.py              list_voices, set_voice
│  │  ├─ clock.py               local_time
│  │  └─ vision.py              camera_on, camera_off, describe_scene
│  ├─ research/
│  │  ├─ sources.py             Wikipedia + official RSS; URL allowlist
│  │  ├─ analysts.py            persona parse + fallbacks
│  │  ├─ pipeline.py            search → read → analysts → write → critic
│  │  ├─ graph.py               optional LangGraph + Studio factory
│  │  ├─ tracing.py             opt-in LangSmith
│  │  └─ studio.py              `ultron --research-studio`
│  ├─ coding/
│  │  └─ workspace.py           allowlisted roots; block secrets / .git / .venv
│  ├─ travel/
│  │  ├─ sources.py             Wikipedia + Open-Meteo; optional Tavily / AviationStack
│  │  ├─ pipeline.py            guard → supervisor → specialists → draft → approve
│  │  └─ nodes.py               panel travel graph
│  ├─ media_intel/
│  │  ├─ audio.py               YouTube host allowlist, FFmpeg WAV, optional yt-dlp
│  │  ├─ transcribe.py          File STT via existing Whisper; optional Sarvam
│  │  ├─ extract.py             Title / summary / actions / decisions / questions
│  │  └─ pipeline.py            audio → transcript → notes → index (no LangChain)
│  ├─ llm/
│  │  ├─ base.py                LLMProvider: chat(), health(); ToolCall / LLMResponse
│  │  ├─ ollama_provider.py     Local Ollama HTTP client (drops think/tools if rejected)
│  │  ├─ cloud_provider.py      Optional OpenAI-compatible provider
│  │  ├─ factory.py             auto/ollama/cloud/none → provider or None
│  │  └─ orchestrator.py        Prompt, schema list, validate tool calls, retry, offline reply
│  ├─ memory/
│  │  ├─ db.py                  SQLite connection, numbered SQL migrations
│  │  ├─ store.py               preferences, conversations, notes, tasks, reminders, water
│  │  ├─ when.py                spoken clock phrases → fire_at
│  │  ├─ audit.py               tool audit + secret redaction
│  │  ├─ scheduler.py           Reminder/alarm service (single thread, start/stop)
│  │  └─ migrations/            001_memory.sql, 002_rag.sql, 003_water.sql
│  ├─ rag/
│  │  ├─ extract.py             PDF / DOCX / TXT / MD → (page, text)
│  │  ├─ chunk.py               overlapping passages that keep the page number
│  │  ├─ embed.py               HashEmbedder (default) / optional MiniLM
│  │  ├─ index.py               SQLite documents + chunks + embeddings
│  │  └─ cite.py                passage + (file, page) or "no evidence found"
│  ├─ vision/
│  │  ├─ camera.py              CameraService: off until enable(); holder refcount; released on stop
│  │  ├─ hands.py               OpenCV skin-blob + swipe tracker (fallback)
│  │  ├─ pinch.py               MediaPipe pinch ratio, hysteresis, dashboard overlay
│  │  └─ gestures.py            Classifies the open camera; steers the orb; pinch / swipe
│  ├─ integrations/
│  │  ├─ notify.py              winotify toasts
│  │  ├─ windows.py             Window enumeration/focus helpers (ctypes), used by media/apps
│  │  ├─ network.py             Online probe
│  │  └─ http.py                JSON GET helper (User-Agent ULTRON/2.0)
│  └─ ui/
│     ├─ server.py              Eel bootstrap, exposes Python functions, pushes state events
│     └─ web/                   index.html, styles.css, app.js, orb.js (Canvas 2D icosphere), assets/
├─ tests/                       pytest; unit tests per package, no real mic/camera/keys
├─ docs/                        This folder (includes PACKAGING.md)
├─ scripts/                     setup.ps1 (fresh clone), verify.ps1 (lint + tests)
├─ config.example.toml          Default settings (checked in)
├─ .env.example                 Placeholders only
├─ pyproject.toml               Project metadata, dependencies, tool config (ruff, pytest)
├─ LICENSE                      MIT
├─ README.md
└─ .gitignore
```

Data lives outside the repo tree by default (`%LOCALAPPDATA%\Ultron_2.0\`): `ultron.db`,
`logs/`, `models/`, `documents/`. Paths are configurable.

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
  Unmatched text goes to the orchestrator. With no model configured, the user still gets
  an honest "I don't have a command" reply and nothing runs.
- Confirmation is an event round trip: `ConfirmationRequested` → panel dialog →
  `ConfirmationAnswer(request_id, accepted)` → `ConfirmationClosed`. The assistant thread
  waits with a timeout and is released by Stop. Only an answer with the matching id counts.

## 5. UI

- **Eel** serves `ultron/ui/web/` in a Chromium app window (Edge WebView2 or Chrome, both
  present on this machine).
- Panel sections: reactive orb (Canvas 2D icosphere plexus; look from TecTimmy's JARVIS short),
  state badge (idle/listening/thinking/speaking), live transcript, assistant reply, activity
  feed (tool runs with status), command history, text input fallback, Stop button, settings
  (mic device, voice, LLM provider, wake word in config, camera on/off, data controls).
- Python → JS: `eel.on_state(json)`, `eel.on_transcript(json)`, `eel.on_level(float)`,
  `eel.on_activity(json)`, `eel.on_camera(json)`, `eel.on_gesture(json)`,
  `eel.ask_confirmation(json)`.
- JS → Python: `eel.submit_text(text)`, `eel.set_listening(on)`, `eel.set_camera(on)`,
  `eel.request_stop()`, `eel.confirm(id, ok)`.
- The orb's speech swell uses the `SpeechLevel` envelope from TTS, the same idea that was
  verified visually in the previous iteration (scale ≈ 0.78–1.38, camera fixed).

## 6. Persistence (SQLite)

Tables (Phase 5 unless noted): `preferences(key, value, updated_at)`,
`conversations(id, started_at)`, `messages(id, conv_id, role, text, created_at)`,
`notes(id, title, body, created_at, updated_at)`, `tasks(id, title, due_at, done_at)`,
`reminders(id, kind alarm|reminder, fire_at, text, fired_at, cancelled_at)`,
`contacts(id, name, phone)`, `audit(id, at, tool, args_redacted, status, duration_ms)` (Phase 3),
`documents` / `chunks` / `embeddings` (Phase 6; vectors are float32 blobs, cosine in
process).

Rules: API keys never enter any table or log (`redact` / `redact_text` / `SecretFilter`).
The Data card lists counts and offers per-table delete. Migrations are numbered SQL files
applied once at open (`CREATE TABLE IF NOT EXISTS` so an existing audit table survives).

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

## 8. LLM stack (implemented in Phase 4)

- Default model is Ollama `qwen3.5:4b` (`think=off`, short spoken answers, ~3.3 GB).
  `gemma3:1b` is the smaller / faster option (`llm.model`). Measured VRAM and latency
  are in `TESTING.md`.
- `LLMProvider`: `chat(messages, tools, timeout) -> LLMResponse`, `health() -> HealthReport`.
  Ollama's native tool-calling API is used when the model accepts it; models that return
  HTTP 400 for tools are retried without tools and that fact is remembered.
  `think=off` omits the think field (sending `false` can break Qwen tool calls). An empty
  Qwen reply is retried once with thinking disabled.
- The orchestrator is a service. It never runs a tool: a valid `ToolCall` becomes a
  `ProposedTool` that the assistant dispatches through the same confirm/audit path.
  Unknown names, non-object args, and pydantic failures are logged and dropped.
- Routed commands never reach the model. Connection errors retry once; timeouts do not.
  A dead host produces a spoken offline reply. Stop abandons an in-flight chat.
- Cloud is optional (`llm.provider = "cloud"` plus `ULTRON_LLM__API_KEY`). Deep research
  is linear by default. The optional `.[graph]` extra wraps the same stages in LangGraph
  so LangGraph Studio and LangSmith can inspect them. The Eel panel stays the user UI.
  LangSmith is off until `research.langsmith` is true and a key is set.

## 9. Browser and desktop automation (Phase 3)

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

## 10. Vision (Phase 7)

- Camera is off unless the user turns it on in the panel, says `camera on`, or asks
  `what do you see` / `what is this` (one capture, then release). `CameraChanged` drives
  the Cam badge. `stop()` always releases the device. Holders keep the device open when
  more than one caller wants it; Cam off / `camera off` force-release every holder.
- VLM: local Ollama `vision.vlm_model` (default `moondream`). Missing extra or model is a
  spoken failure, not a crash. Cloud vision is not used.
- Gesture loop reads frames whenever the camera is on (Cam / `camera on` is the usual
  opt-in; `vision.gestures` also opens the camera at boot). MediaPipe Hands is preferred:
  thumb–index pinch ratio with hysteresis scales the orb (spread to grow, pinch to shrink).
  A quick pinch-release toggles the mic; a held pinch only resizes. The preview
  shows the sample's fingertip line and dashboard. A still-then-flick swipe changes
  volume without a spoken turn. OpenCV skin-blob tracking is the fallback if MediaPipe
  is missing. Camera released on stop. No separate OpenCV window — the panel is the
  display, so the webcam is not opened twice.

## 11. Configuration and secrets

- `config.toml` (non-secret settings: devices, model names, voice, allowlisted apps, site
  catalogue, feature flags). `config.example.toml` is checked in; the real file is not.
- `.env` for secrets (`OPENAI_API_KEY`, etc.). `.env.example` has placeholders.
- `ultron.config.Settings` (pydantic-settings) merges toml + env + CLI and validates at
  startup; `python -m ultron --check` prints diagnostics and exits.
  `--validate` prints the effective non-secret settings and extra inventory.
  `--verify` runs ruff, format check, pytest, and mypy.

## 12. Cross-cutting

- Logging: `logging` with a JSON-ish formatter to `logs/ultron.log` (rotating) and colour
  console; a `SecretFilter` redacts anything that looks like a key.
- Errors: subclasses of `UltronError`; services report failures as `Error` events the UI
  shows, never silent `except: pass`.
- Tests: `pytest`; hardware boundaries (`sounddevice`, `pyautogui`, `cv2`, Ollama, Eel) are
  behind small interfaces with fakes so the suite runs with no mic, camera or window.
- Lint/format: `ruff`. Type checking: `mypy` on `ultron/` (strict where practical).
