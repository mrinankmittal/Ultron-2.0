# ULTRON 2.0

A modular, voice-driven personal desktop assistant for Windows 11, built in Python with a
futuristic control panel. Inspired by the NetHyTech "Jarvis" series and rebuilt from the
ground up with a service architecture, typed tools, local-first AI, and explicit safety
controls.

Current phase: **2 - Voice I/O**. The panel opens, ULTRON greets you by voice, and with the
microphone on it transcribes what you say (faster-whisper, GPU or CPU) and answers aloud
(Edge neural voice online, Windows voice offline). There is no command router yet: every
command is acknowledged with "Command handling arrives in Phase 3". See
`docs/IMPLEMENTATION_PLAN.md`.

## Requirements

- Windows 11
- Python 3.11 (`py -3.11 --version`)
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Google Chrome or Microsoft Edge for the panel window (optional: `ui.mode = "none"`
  serves the panel to any browser)

## Install

```powershell
cd "d:\Desktop\Ultron 2.0"
uv venv --python 3.11 .venv
uv pip install -e ".[voice,dev]"
```

Without uv:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[voice,dev]"
```

`.[voice]` brings faster-whisper (with CUDA libraries for the GPU path), sounddevice,
edge-tts, pyttsx3 and miniaudio. The speech model (`small`, ~460 MB) downloads into
`%LOCALAPPDATA%\Ultron_2.0\models` the first time the assistant starts; later starts load
it in about a second. Later phases add `.[tools]` and `.[llm]`. For a fully pinned
environment use `uv pip sync requirements-lock.txt`.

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
.\.venv\Scripts\python.exe -m ultron --no-window  # serve the panel; open the printed URL
```

`ultron` is also installed as a console script inside the venv.

Stop the assistant with the **Stop** button in the panel, by closing the window, or with
`Ctrl+C` in the console. All services shut down in reverse start order and the exit code
is non-zero if any of them failed to stop (that is a bug to report, not a warning to
ignore).

## Test and lint

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy
```

Results that were actually run are recorded in `docs/TESTING.md`.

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

## Documentation

- `docs/REFERENCE_ANALYSIS.md` - what the reference playlist/repo contains and how it maps here
- `docs/ARCHITECTURE.md` - modules, responsibilities, data flow
- `docs/IMPLEMENTATION_PLAN.md` - phases, acceptance criteria, risks
- `docs/DECISIONS.md` - technical decisions and trade-offs
- `docs/TESTING.md` - tests and verification results
- `docs/USER_GUIDE.md` - commands, settings and safety controls
