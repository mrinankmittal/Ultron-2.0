# ULTRON 2.0

A modular, voice-driven personal desktop assistant for Windows 11, built in Python with a
futuristic control panel. Inspired by the NetHyTech "Jarvis" series and rebuilt from the
ground up with a service architecture, typed tools, local-first AI, and explicit safety
controls.

Current phase: **9 - Packaging**. A fresh clone plus `scripts/setup.ps1` (or the install
steps below) is the supported way to run the assistant. The panel waits for **Ultron**,
then greets you and takes spoken or typed commands. Allowlisted tools cover weather, news,
Wikipedia research, deep research reports (Wikipedia + official RSS, analyst viewpoints,
then a critic),
YouTube or local recording notes (transcript + panel report + document RAG),
site search, WhatsApp Desktop send and calls, trip briefings (weather plus OpenStreetMap
hotels and flights), an optional second FastAPI TripMate app (`--tripmate`), voices, and an explicit
camera with pinch control. Notes, tasks, reminders and a daily water log live in a
local SQLite file.
Documents are cited by file and page. Stop releases the microphone and camera. See
`docs/USER_GUIDE.md` and `docs/PACKAGING.md`.

## Requirements

- Windows 11
- Python 3.11 (`py -3.11 --version`)
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Google Chrome or Microsoft Edge for the panel window (optional: `ui.mode = "none"`
  serves the panel to any browser)

## Install

From the repository root (after `git clone`):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Or by hand, with uv:

```powershell
uv venv --python 3.11 .venv
uv pip install -e ".[voice,tools,llm,rag,vision,media,graph,dev]"
.\.venv\Scripts\playwright.exe install chromium
```

Without uv:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[voice,tools,llm,rag,vision,media,graph,dev]"
.\.venv\Scripts\playwright.exe install chromium
```

`.[voice]` brings faster-whisper (with CUDA libraries for the GPU path), sounddevice,
edge-tts, pyttsx3 and miniaudio. The speech model (`small`, ~460 MB) downloads into
`%LOCALAPPDATA%\Ultron_2.0\models` the first time the assistant starts; later starts load
it in about a second. `.[tools]` brings pycaw (volume), wmi (brightness), pyautogui (seek
arrows) and Playwright; `playwright install chromium` downloads ULTRON's own browser
(~150 MB) into `%LOCALAPPDATA%\ms-playwright`. Without `.[tools]` the assistant still
opens apps and sites, searches, reads system status and asks for confirmations; the
volume, brightness, seek and browser commands say what is missing. `.[llm]` is `ollama`
and `httpx`; without it, questions say the language-model extra is not installed.
`.[rag]` is `pypdf` and `python-docx` so PDF and Word files can be indexed.
`.[vision]` is `opencv-python-headless` for camera capture; without it, camera
commands say the extra is missing. `.[media]` is `yt-dlp` for YouTube audio;
analyzing a video also needs [FFmpeg](https://ffmpeg.org/) on PATH. English
transcription uses the existing Whisper model. For a fully pinned environment use
`uv pip sync requirements-lock.txt`.

Ollama must be running (`ollama serve`) with the configured model pulled
(`ollama pull qwen3.5:4b`). For a smaller, faster model: `llm.model = "gemma3:1b"`.
Optional cloud: set `llm.provider = "cloud"` and
`ULTRON_LLM__API_KEY` in `.env`.

## Configure

```powershell
Copy-Item config.example.toml config.toml   # optional; defaults work out of the box
Copy-Item .env.example .env                 # optional; only needed for cloud keys later
```

Settings precedence (highest first): CLI flags, `ULTRON_*` environment variables,
`.env`, `config.toml` (working directory, then `%LOCALAPPDATA%\Ultron_2.0`), built-in
defaults. Nested keys use `__`: `ULTRON_UI__PORT=9000`.

Runtime data (logs, database, models) lives in `%LOCALAPPDATA%\Ultron_2.0` by default.

## Run

```powershell
.\.venv\Scripts\python.exe -m ultron            # opens the panel in a Chrome app window
.\.venv\Scripts\python.exe -m ultron --check    # diagnostics only, no window
.\.venv\Scripts\python.exe -m ultron --validate # effective settings, extras, warnings
.\.venv\Scripts\python.exe -m ultron --verify   # ruff + format + pytest + mypy
.\.venv\Scripts\python.exe -m ultron --profile  # CPU, RAM, GPU, worker threads
.\.venv\Scripts\python.exe -m ultron --no-window  # serve the panel; open the printed URL
```

`ultron` is also installed as a console script inside the venv.

Stop the assistant with the **Stop** button in the panel, by closing the window, or with
`Ctrl+C` in the console. All services shut down in reverse start order and the exit code
is non-zero if any of them failed to stop (that is a bug to report, not a warning to
ignore).

## Test and lint

```powershell
.\.venv\Scripts\python.exe -m ultron --verify
# same thing:
powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1
```

That is ruff, format check, pytest, and mypy. Results that were actually run are
recorded in `docs/TESTING.md`. Limits of the current build are in `docs/PACKAGING.md`.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `Configuration error: ...` on start | The message names the key. Fix `config.toml` or the `ULTRON_*` variable, or run with `--config path\to\file.toml`. |
| Window does not open | Run `--check`; the `browser` line says whether Chrome/Edge was found. Try `--no-window` and open the URL manually, or set `ui.mode = "edge"`. |
| `could not bind 127.0.0.1:8765` | Another program owns the port. Set `ui.port` or `ULTRON_UI__PORT`. |
| Panel shows "Disconnected" | The Python process stopped. Look at `%LOCALAPPDATA%\Ultron_2.0\logs\ultron.log`. |
| No toast on start | `assistant.startup_toast = false`, or Windows Focus Assist is on. |
| Mic button does nothing / "could not start" | `--check` lists input devices; set `voice.input_device` to one of them (index or part of the name). |
| ULTRON does not hear you | Speak after the orb turns green. If it ignores short phrases, lower `stt.min_confidence`; if it answers to noise, lower `stt.max_no_speech_prob`. `voice.save_segments = true` saves what the mic captured to `<data_dir>\debug_audio` for inspection. |
| Speech recognition is slow | The log line `whisper small loaded on …` says `cuda` or `cpu`. On CPU use `stt.model = "base"`. |
| No voice, or a robotic voice | Online: Edge neural voice; offline: the Windows voice. `tts.provider = "sapi"` forces the offline voice; `tts.provider = "none"` mutes. |
| Questions say the model cannot be reached | `--check` must show `ollama` OK. Start Ollama, or set `llm.provider = "none"` to keep commands only. |
| Answers are slow the first time | The model is loading into VRAM. Warm `qwen3.5:4b` questions are usually a few seconds. |
| Deep research takes minutes | It now makes three local model calls (personas, writer, critic). Set `research.max_analysts = 1` to skip personas, or say `deep research … with 1 analyst`. |
| LangGraph Studio does not start | `pip install -e ".[graph]"`, then `python -m ultron --research-studio`. Studio needs `LANGSMITH_API_KEY` in `.env`. |

## Documentation

- `docs/REFERENCE_ANALYSIS.md` - what the reference playlist/repo contains and how it maps here
- `docs/ARCHITECTURE.md` - modules, responsibilities, data flow
- `docs/IMPLEMENTATION_PLAN.md` - phases, acceptance criteria, risks
- `docs/DECISIONS.md` - technical decisions and trade-offs
- `docs/TESTING.md` - tests and verification results
- `docs/USER_GUIDE.md` - commands, settings and safety controls
- `docs/PACKAGING.md` - fresh-clone setup, `--verify`, PyInstaller notes, release checklist
