# ULTRON 2.0 — User Guide

This guide grows with each phase. Sections marked *(coming)* describe planned behaviour
and are not available yet.

## Starting and stopping

| Action | How |
|---|---|
| Start | `.\.venv\Scripts\python.exe -m ultron` from the project folder |
| Start without a window | add `--no-window`, then open the printed URL in any browser |
| Diagnostics | `python -m ultron --check` |
| Stop | **Stop** button in the panel, close the window, or `Ctrl+C` in the console |

A short toast appears on start (turn it off with `assistant.startup_toast = false`).

## The panel

- **Orb** — the energy core. Blue when idle, green while listening, amber while thinking,
  violet while speaking, red on error. It swells with the voice while speaking (Phase 2).
- **State badge** — the same state as text, for accessibility.
- **Connection** — "connected" means the page is talking to the Python process.
- **Transcript / Reply** — what you said (or typed) and what ULTRON answered.
- **Activity** — every action ULTRON takes or skips, with a status dot.
- **History** — your recent commands.
- **System** — version, UI mode, data folder, languages, config file in use.
- **Text box** — type a command and press Enter. This always works, even without a
  microphone.

## Commands

Phase 1 has no command router. Anything you type is acknowledged with
"Command handling arrives in Phase 3".

*(coming, Phase 3)* English and Hinglish commands such as `open chrome`, `open youtube`,
`naya tab kholo`, `volume up`, `10 second aage badhao`, `battery status`.

*(coming, Phase 4)* Free-form questions answered by a local model through Ollama.

*(coming, Phase 5)* `remind me to … at 7:30 am`, notes, tasks.

## Settings

Edit `config.toml` (copy from `config.example.toml`) or set `ULTRON_*` environment
variables. Key settings in Phase 1:

| Key | Meaning | Default |
|---|---|---|
| `ui.mode` | `chrome`, `edge`, or `none` | `chrome` |
| `ui.port` | local port for the panel | `8765` |
| `paths.data_dir` | logs, database, models | `%LOCALAPPDATA%\Ultron_2.0` |
| `assistant.user_title` | how ULTRON addresses you | `Sir` |
| `assistant.startup_toast` | toast on start | `true` |
| `logging.level` | `DEBUG` … `ERROR` | `INFO` |

## Safety controls

- ULTRON only acts through registered tools *(Phase 3)*. Nothing it hears or generates is
  executed as code or shell.
- Consequential actions (deleting, sending messages, submitting forms, purchases, shell
  commands) will always ask for confirmation in the panel *(Phase 3)*.
- The microphone *(Phase 2)* and camera *(Phase 7)* are off unless you turn them on, and
  the panel shows when they are active.
- API keys are never written to logs or the database; logging redacts anything that looks
  like a key.
- Your data lives in `%LOCALAPPDATA%\Ultron_2.0`. A Data page to inspect and delete it
  arrives in Phase 5; until then, deleting that folder removes everything.

## Where things are

| What | Where |
|---|---|
| Log file | `%LOCALAPPDATA%\Ultron_2.0\logs\ultron.log` |
| Config | `config.toml` next to the project, or in the data folder |
| Secrets | `.env` (never committed) |
