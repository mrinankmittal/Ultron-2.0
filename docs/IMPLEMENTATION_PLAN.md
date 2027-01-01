# ULTRON 2.0 — Implementation Plan

Phase 0 deliverable. Last updated 2026-10-24.

## 0. Current state (repository audit)

- `d:\Desktop\Ultron 2.0` contained a working-but-fragile assistant derived from the
  reference project. It was **deleted in full at the user's request on 2026-10-23**. There
  was no git history, so nothing can be restored from disk. What it did and what broke is
  recorded in `docs/REFERENCE_ANALYSIS.md` §4.
- The folder now contains only `docs/`.
- No git repository is initialised yet.

### Machine facts (measured 2026-10-23)

| Item | Value |
|---|---|
| OS | Windows 11 (build 10.0.26300) |
| GPU | NVIDIA GeForce RTX 5060 Laptop, 8151 MiB, driver 592.82, CUDA 13.1 |
| Python | 3.11.9, 3.12, 3.14 via `py` launcher; uv 0.13.3 also manages 3.11.15 / 3.12.13 |
| Already in Python 3.11 site-packages | `faster-whisper 1.2.1`, `ctranslate2 4.8.1`, `torch 2.12.0`, `edge-tts 7.2.8`, `mediapipe 0.10.18`, `opencv-contrib-python 4.11`, `sounddevice 0.5.5`, `PyAudio 0.2.14`, `ollama 0.6.2` |
| Ollama | installed, models `qwen3.5:4b` (default) and `gemma3:1b` (smaller fallback) present |
| Browsers | Google Chrome 156 |
| Audio | Realtek HD Audio, OMEN Cam & Voice (mic), NVIDIA HD Audio |
| Camera | HP True Vision FHD Camera |
| Git | 2.55.0 |

Python **3.11** is the target (user requirement; faster-whisper/ctranslate2 wheels are
mature there). The project venv will be created with `uv venv --python 3.11` (fallback:
`py -3.11 -m venv .venv`). Globally installed packages above are **not** relied on; the
venv installs its own pinned copies.

## 1. Phase overview

| Phase | Scope | Depends on | Acceptance criteria (must be demonstrated, not claimed) |
|---|---|---|---|
| 0 | Reference analysis, audit, architecture, plan | — | These three docs exist; user approves the stack |
| 1 | Foundation: venv, `pyproject.toml`, package skeleton, config, logging, errors, event bus, supervisor, minimal Eel UI, README, .gitignore, .env.example, first tests, `git init` + first commit | 0 | `python -m ultron` opens the window showing the orb and an "idle" state; `python -m ultron --check` prints config diagnostics; `pytest` passes; Stop button exits with no leftover process |
| 2 | Voice I/O: mic capture + VAD, faster-whisper STT, TTS (edge-tts, SAPI fallback), text input fallback, start/stop/timeout/cancel, transcript + reply shown in UI | 1 | Speak "hello ultron" → transcript appears → assistant echoes a reply by voice while the UI stays responsive; pulling the mic produces a visible error, not a crash; CPU-only path works; latency numbers recorded in TESTING.md |
| 3 | Router + tools: intents, phrase tables (EN + Hinglish), tool base/registry, `open_application` (allowlist), `open_website`, `search_web`, `play_media`, `media_control`, `system_status`, `set_volume`, `set_brightness`, battery alerts, Playwright `browser_navigate`/`browser_extract`, confirmations, audit log, activity feed | 2 | Each tool has unit tests with hardware faked; "open youtube", "naya tab kholo", "volume up", "10 second aage badhao" route to the right tool in tests; unknown app name is rejected with a spoken reply; a `consequential` tool shows the confirm dialog and does nothing on cancel |
| 4 | LLM: provider interface, Ollama provider, optional cloud provider, orchestrator with tool-call validation/timeouts/retries, health checks, offline fallback message | 3 | "what is the capital of France" answers via Ollama; "open notepad" still never calls the LLM; a malformed tool call from the model is rejected and logged; Ollama stopped → clear offline reply; VRAM/latency measured and recorded |
| 5 | Memory: SQLite + migrations, preferences, conversation history, notes, tasks, reminders/alarms with a scheduler service, Data page (inspect/delete) | 4 | Reminder set by voice fires after restart; CRUD tests pass; deleting history from the UI empties the table; no API key appears in the DB or logs (test asserts) |
| 6 | RAG: PDF/DOCX/TXT/MD extraction, chunking, local embeddings, vector index, `search_documents`, grounded answers with file + page citations | 5 | Index a folder, ask a question, get an answer citing document name and page; unindexed topic → "no evidence found" |
| 7 | Advanced (each as its own mini-spec): wake word, camera vision (explicit on/off), weather, web research, workflows, WhatsApp (confirm-gated), gesture orb control, extra voices | 5 (6 for research) | Per feature: spec, tests, measured resource budget, camera/mic released on stop |
| 8 | Polish + reliability: UI refinements, audio visualiser, accessible controls, profiling (CPU/RAM/GPU/latency), startup/shutdown leak fixes, run on target hardware | 7 | Start → use → Stop → Start again ×5 with no leaked mic/camera/thread (checked programmatically); profile numbers in TESTING.md |
| 9 | Packaging: reproducible setup, config validation, lint + tests in one command, PyInstaller notes, release checklist, known limitations | 8 | Fresh clone + README steps launch the app |

### Status

| Phase | State | Commit |
|---|---|---|
| 0 | Done | docs only |
| 1 | Done, acceptance verified (`TESTING.md`) | `caf65e2` |
| 2 | Done, acceptance verified with a live speaker; Hindi quality and no-GPU machine not yet verified | this commit |
| 3 | Done, acceptance verified live (`TESTING.md`); Hinglish near-misses fuzzy-matched | not yet committed |
| 4 | Done, acceptance verified live (`TESTING.md`) | not yet committed |
| 5 | Done, acceptance verified live (`TESTING.md`) | not yet committed |
| 6 | Done, acceptance verified live (`TESTING.md`) | not yet committed |
| 7 | Done, acceptance verified in tests (`TESTING.md`) | not yet committed |
| 8 | Done, acceptance verified in tests (`TESTING.md`) | not yet committed |
| 9 | Done, acceptance verified (`TESTING.md`) | not yet committed |

## 2. Phase 1 in detail (done)

1. `uv venv --python 3.11 .venv` and `pyproject.toml` with dependency groups:
   - core: `eel`, `pydantic`, `pydantic-settings`, `tomli`/stdlib `tomllib`, `winotify`,
     `psutil`, `rich` (console), `colorlog` or stdlib formatter
   - voice (Phase 2): `faster-whisper`, `sounddevice`, `numpy`, `edge-tts`, `pyttsx3`,
     `miniaudio` (decode Edge MP3 / SAPI WAV for playback through sounddevice)
   - tools (Phase 3): `playwright`, `pyautogui`, `pycaw`, `comtypes`, `wmi`, `requests`
   - llm (Phase 4): `ollama`, `httpx`
   - dev: `pytest`, `pytest-asyncio`, `ruff`, `mypy`
   Versions are pinned after the first successful install (`uv pip compile` → lock).
2. Package skeleton as in ARCHITECTURE §2 with `config.py`, `logging_setup.py`, `errors.py`,
   `events.py`, `app.py`, `ui/server.py`, `ui/web/`.
3. Minimal UI: orb + state badge + text input + Stop. The orb is a fresh, smaller Three.js
   scene (the earlier one was ~23 KB of hand-tuned code; it is rebuilt deliberately, with
   the known-good speaking-scale constants).
4. `python -m ultron --check` diagnostics: Python version, config path, data dir writable,
   audio devices, camera present, Ollama reachable, GPU visible.
5. Tests: config loading/validation, event bus, supervisor start/stop ordering, state
   machine transitions.
6. `README.md`, `.gitignore`, `.env.example`, `config.example.toml`, `docs/DECISIONS.md`,
   `docs/TESTING.md` (with the real Phase 1 results), `docs/USER_GUIDE.md` (skeleton).
7. `git init` and a "Phase 1 foundation" commit.

## 3. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `ctranslate2` GPU kernels for Blackwell (`sm_120`) missing or slow | ~~Medium~~ Resolved | STT latency | Measured in Phase 2: `small` on cuda/float16 loads in 1.3 s and transcribes 2–4 s utterances in 0.3–1.0 s; CPU int8 fallback ≈3 s (TESTING.md) |
| 8 GB VRAM shared by Whisper + LLM (+ VLM later) | High | OOM / swapping | Load models lazily, unload idle ones, pick ≤4B chat models, record `nvidia-smi` numbers per phase |
| Eel's bundled Chromium window vs. Edge WebView2 availability | Low | UI fails to open | Eel `mode='chrome'` first, `mode='edge'` fallback, `mode=None` + system browser as last resort |
| Playwright Chromium download (~150 MB) and Smart App Control | Low–Medium | Browser tools blocked | Playwright ships signed binaries; verified in Phase 3 before building on it |
| Hinglish recognition quality | Medium | Mis-routed commands | Whisper `small` with language auto-detect; phrase tables carry both languages; router logs unmatched transcripts for review |
| `pyautogui` keys hitting the wrong window | Medium (seen before) | Wrong app receives keys | Focus verification in `integrations.windows`; Playwright for anything browser-side |
| Unofficial APIs (StreamElements, webscout/Phind, DeepInfra embed) | High | Breakage, ToS | Not used. Official/local alternatives chosen |
| Scope creep from the 43-video feature list | High | Nothing finished | Phases 3–5 are the core; everything in Phase 7 needs its own mini-spec and budget first |
| Reminders/alarms firing while TTS is speaking or UI is closed | Medium | Missed alert | Scheduler emits events; notify toast always fires; TTS queued |
| Secrets leaking into logs/DB | Low | Security | `SecretFilter`, tests that grep logs/DB for env values |

## 4. Technology choices and alternatives

| Area | Recommended | Alternatives considered | Why recommended |
|---|---|---|---|
| UI | Eel + HTML/CSS/JS (Three.js orb) | PyQt5 (reference used it), Tkinter, Tauri/Electron, FastAPI + browser tab | Python-first, reuses the orb idea, no JS build step, user asked for it; PyQt cannot host the WebGL orb without extra work |
| Package/venv | uv + `pyproject.toml` | pip + requirements.txt, poetry | uv is installed, fast, produces a lockfile |
| STT | faster-whisper | Whisper.cpp (pywhispercpp), Vosk, Web Speech API via browser (reference) | Installed, accurate, local, multilingual; browser approach proved fragile here |
| TTS | edge-tts online, SAPI offline, evaluate Piper | pyttsx3 only, StreamElements (reference), Kokoro | edge-tts quality is proven here; SAPI is zero-setup; Piper later for quality offline |
| LLM | Ollama provider; optional OpenAI-compatible cloud | webscout (reference), direct cloud only | Local, tool-calling API, already installed |
| Routing | Phrase tables + pydantic intents | Everything through LLM, rasa, spaCy | Deterministic, testable, free, fast |
| Browser automation | Playwright | Selenium + chromedriver (reference), pyautogui only | Signed browsers, no driver mismatch, async API |
| Storage | SQLite (stdlib) | TinyDB, JSON files (reference), Postgres | Zero setup, transactions, easy export/delete |
| Vector store (Phase 6) | `sqlite-vec` or Chroma | FAISS, Qdrant | Keeps one file DB; Chroma if sqlite-vec wheels are awkward |
| Notifications | winotify | win10toast (broken), plyer | Proven on this machine |
| Scheduler | Own thread with `Event.wait` + SQLite | APScheduler, schedule | Small surface, explicit lifecycle; APScheduler if cron-style repeats are wanted |
| Vision (Phase 7) | OpenCV capture + Ollama VLM | DeepInfra LLaVA (reference), cloud vision | Local, no key; budget measured first |

## 5. Decisions that need your input before Phase 1

1. **Approve the stack above** (or name any swap). The only choices that materially change
   Phase 1 code are UI (Eel vs PyQt) and package manager (uv vs pip).
2. **Primary language(s) for commands.** English plus Hinglish is assumed from the previous
   iteration. Confirm, or list the exact Hindi phrases you want supported first.
3. **Data location.** `%LOCALAPPDATA%\Ultron_2.0\` (recommended) or inside the project folder.
4. **WhatsApp automation.** Keep in Phase 7 behind confirmation, or drop it.
5. **Playlist transcripts.** If you want any specific video reproduced faithfully, send its
   transcript or notes; otherwise the plan follows the author's repository and your
   enhancement list.

## 6. Phase 7 in detail (done)

Each item is a small, testable module. No unofficial scrape APIs. Image generation and
a phone-camera stream stay deferred.

1. **Wake word (phrase gate).** `voice.wake_word` (default off). Spoken turns wait for
   `hey`/`ok`/`okay` plus the assistant name, or the name alone. After a hit the gate
   stays armed until Stop (`voice.wake_hold_s = 0`). A positive hold restores the old
   expire window. Name-only speaks the startup
   greeting. Typed
   panel input is never gated. No OpenWakeWord model.
2. **Weather.** `get_weather` uses Open-Meteo (no key). Indian states, Union Territories,
   major cities, and country capitals resolve from a local catalog; any other city is
   geocoded. `weather across india` / `world weather` speak temperature snapshots.
   Empty place uses `tools.home_place`. `search for weather in delhi` still opens Google.
3. **News.** `get_news` reads official publisher RSS (no scrape, no key). `latest news`
   mixes briefing channels; a channel name (`ndtv news`, `bbc news`) reads that feed;
   `list news channels` names the catalog. `search for latest news` still opens Google.
4. **Research.** `research_topic` reads Wikipedia REST summary, then opensearch. Spoken
   briefing + desktop URL. Not a generic web scrape. `search {site} for {query}` opens
   that site or app's official search page (YouTube, Amazon, Flipkart, Chrome, Store, …).
5. **WhatsApp.** `send_whatsapp` opens the desktop chat and presses Enter.
   `call_whatsapp` opens `whatsapp://call?phone=` and clicks Video (or Voice).
   A spoken message on a video-call phrase is sent first, then the call starts.
   Same contact book. No panel confirm. No WhatsApp Web.
6. **Voices.** Catalogued Edge names: eric, jenny, ryan, sonia, neerja, swara.
7. **Camera.** Off until `camera on`, the Cam button, or a one-shot `what do you see`.
   `CameraService.stop` always releases the device. Describe uses local Ollama
   `vision.vlm_model` (default `moondream`) when pulled. Extra: `.[vision]`
   (`opencv-python-headless`).
8. **Gestures.** Detect whenever the camera is on (Cam / `camera on`; `vision.gestures`
   also opens it at boot). MediaPipe pinch (thumb–index ratio + hysteresis) scales the
   orb (spread to grow, pinch to shrink, twist the pair to spin). A *quick* pinch-release toggles the mic; a
   held pinch only resizes, so sizing never keeps opening the microphone. Flick
   sideways for volume. OpenCV outline is the fallback.
   Overlay is drawn on the panel preview, not a second `imshow` window. Camera released
   on stop.
9. **Workflows.** Exact phrases: `good morning` / `subah ho gai` → local time + weather;
   `research {query} and note it` → research then `create_note` with `{last}`.

## 7. Phase 8 in detail (done)

Polish on the same stack. No new unofficial APIs.

1. **Audio visualiser.** Mic energy already drives the orb. A 24-bar meter under the
   orb follows `MicLevel`. Hidden when `prefers-reduced-motion` is set.
2. **Accessible controls.** Skip link to the command box. `aria-label` on Mic / Cam /
   Stop. **Alt+M** / **Alt+C**. `/` focuses the input. Confirm dialog traps Tab and
   still treats Escape as no.
3. **Wake hint.** When `voice.wake_word` is on and the mic is listening, the panel
   shows "Say Ultron to wake me" until a turn starts.
4. **Lifecycle.** `ultron.core.lifecycle` lists leftover worker threads after stop
   (`assistant`, `gestures`, `transcriber`, …). `run_app` exits 1 if any remain or a
   service overruns its stop timeout. `python -m ultron --profile` prints RSS / CPU /
   GPU / workers. `--check` includes a `process` line.
5. **Cycles.** `tests/test_phase8.py` starts camera + gestures + assistant, stops,
   and repeats five times. Camera is off and no extra worker threads remain.

## 9. Phase 9 in detail (done)

Packaging on the same stack. No frozen exe as the supported ship path.

1. **Reproducible setup.** `scripts/setup.ps1` creates a Python 3.11 venv, installs
   `.[voice,tools,llm,rag,vision,media,graph,dev]`, and downloads Playwright Chromium. README
   install steps no longer hard-code a Desktop path.
2. **Config validation.** `python -m ultron --validate` prints the effective,
   non-secret settings, installed extras, and warnings (wake without auto-listen,
   empty `home_place`, extras missing). Secrets and WhatsApp numbers are omitted.
   `config.example.toml` is loaded in tests. `--check` also reports an `extras` line.
3. **One command.** `python -m ultron --verify` (or `scripts/verify.ps1`) runs ruff,
   format check, pytest, and mypy. Exit 0 only when every step passes.
4. **PyInstaller.** Notes and a release checklist live in `docs/PACKAGING.md`.
   A venv plus the setup script is what a fresh clone is expected to run.
5. **Known limitations.** Same document: Windows 11 / 3.11 only, external Ollama,
   Hindi STT, phrase wake gate, WhatsApp Desktop English buttons, no official installer.

## 10. Post-phase 9 — deep research (video feature)

Sheryians “Multi-Agent AI Research System” ([P22qI2RnNjA](https://youtu.be/P22qI2RnNjA)).
Native four-stage tool `deep_research` (Wikipedia + official RSS, Ollama writer and
critic). No LangChain, Streamlit, Tavily, or open-web scrape. Phrases:
`deep research {query}`, `full report on {query}`, `… and note it`.
`research {query}` is unchanged. Design record: `docs/VIDEO_FEATURE_ANALYSIS.md`.

## 11. Post-phase 9 — meeting / video notes (video feature)

Sheryians “AI Video Assistant With RAG” ([xlYJhtL0qbQ](https://youtu.be/xlYJhtL0qbQ)).
Native `analyze_media` + `ask_meeting` (allowlisted YouTube or local file → existing
Whisper → Ollama notes → SQLite document index → Report card). No LangChain, Streamlit,
Chroma, or Mistral. Phrases: `analyze this video {url}`, `summarize this youtube {url}`,
`analyze this file {path}`, `what did they decide`, `… and note it`.
Design record: `docs/VIDEO_INTEGRATION_ANALYSIS.md`. Decision: D-027.

## 12. Post-phase 9 — daily water intake (video feature)

Euron “AI Agent for Tracking Daily Water Intake” ([pEiq3sI8dYQ](https://youtu.be/pEiq3sI8dYQ)).
Native `log_water` / `water_status` on `ultron.db` (migration `003_water.sql`). Rule-based
status plus optional local `complete()`. No FastAPI, Streamlit, LangChain, or extra
OpenAI key. Phrases: `I drank 250 ml`, `log 2 glasses of water`, `water status`,
`maine 2 glass pani piya`. `remind me to drink water in 30 minutes` stays a reminder.
Design record: `docs/VIDEO_WATER_ANALYSIS.md` and `docs/WATER_INTEGRATION_PLAN.md`.
Decision: D-028.

## 13. Post-phase 9 — multi-analyst research (video feature)

AI Career Lab “LangGraph FULL Project Research Agent”
([fPQ-XjVr26E](https://youtu.be/fPQ-XjVr26E)). Native analyst personas on the existing
`deep_research` tool (Wikipedia + official RSS, one planner `complete()`, writer, critic).
No LangGraph, LangChain, LangGraph Studio, OpenAI, or Tavily. Phrases:
`deep research {query}`, `deep research {query} with {n} analysts`, `… and note it`.
`research {query}` is unchanged. Optional `.[graph]` extra wraps the same stages for
LangGraph Studio (`python -m ultron --research-studio`) and opt-in LangSmith.
Design record: `docs/VIDEO_LANGGRAPH_ANALYSIS.md` and `docs/LANGGRAPH_INTEGRATION_PLAN.md`.
Decisions: D-029, D-030.

## 14. Post-phase 9 — TripMate multi-agent travel (native briefing)

DSwithBappy “LangGraph, MCP, Supervisor, Guardrails & HITL”
([BM39OouLNsM](https://youtu.be/BM39OouLNsM)). Reopened from C to native **C+**:
`plan_trip` on the Eel panel (guard, supervisor, Open-Meteo, OpenStreetMap
airports and hotels, optional Tavily / AviationStack, one local draft, confirm).
No FastAPI, MCP, Groq, or Postgres. Never books a ticket.
Phrases: `plan a trip to {place}`, `plan a trip from {origin} to {place}`,
`plan flights and hotels to {place}`, `… and note it`.
Design record: `docs/VIDEO_TRIPMATE_HITL_ANALYSIS.md` and
`docs/TRIPMATE_HITL_INTEGRATION_PLAN.md`.
Decisions: D-031, D-032.

## 15. Post-phase 9 — TripMate MCP hosting video (analysis only)

DSwithBappy “Full Multi Agent AI App with MCP, Groq, LangGraph, Database & FastAPI”
([LZAGlCqmhZQ](https://youtu.be/LZAGlCqmhZQ)). Same TripMate product as §14; this
video teaches MCP servers (Tavily hotels, AviationStack flights, OpenWeather).
Approved **A** (D-033): vendored
[entbappy/TripMate-AI-Using-MCP](https://github.com/entbappy/TripMate-AI-Using-MCP)
as `vendor/tripmate`. `python -m ultron --tripmate` starts FastAPI on `:8000` after
`.[tripmate]` and Groq / Postgres / Tavily / AviationStack / OpenWeather keys.
Native `plan_trip` is unchanged.
Design record: `docs/VIDEO_ANALYSIS.md` and `docs/INTEGRATION_PLAN.md`.

## 16. Logical agent catalog — removed

The D-034 28-role overlay (`list_agents`, `ultron/agents`) was removed at the
user's request. Research, travel, water, media, and coding tools stay.

## 17. Coding agent

`code_assist` explains, reviews, drafts, writes allowlisted files, or runs
pytest. Writes stay in the data-dir coding workspace. No unrestricted shell.
Decision: D-035.

## 18. Out of scope for now

- Clap detection (replaced by the phrase wake gate / push-to-talk).
- Image generation and mobile-camera vision.
- Any feature that needs an unofficial or scraped API.
