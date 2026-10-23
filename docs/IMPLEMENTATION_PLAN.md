# ULTRON 2.0 — Implementation Plan

Phase 0 deliverable. Last updated 2026-10-23.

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
| Ollama | installed, model `gemma3:1b` present |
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
| 3 | Next | — |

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

## 6. Out of scope for now

- Clap detection (replaced by wake word / push-to-talk).
- Image generation and mobile-camera vision until Phase 7 and only with a spec.
- Any feature that needs an unofficial or scraped API.
