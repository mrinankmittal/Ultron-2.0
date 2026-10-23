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

- **Orb** — the energy core. Blue when idle, green while listening (and it breathes with
  the room's loudness), amber while thinking, violet and swelling with the voice while
  speaking, red on error. Clicking the orb toggles the microphone.
- **State badge** — the same state as text, for accessibility.
- **Connection** — "connected" means the page is talking to the Python process.
- **Mic** — turns listening on (green "Mic on") or off. Off at every start unless
  `voice.auto_listen = true`.
- **Transcript / Reply** — what you said (or typed) and what ULTRON answered.
- **Activity** — every action ULTRON takes or skips, with a status dot. Speech events
  appear here too: `stt ready`, `mic listening on …`, `unsure, ignored: …`.
- **History** — your recent commands.
- **System** — version, UI mode, data folder, languages, speech engines, config file.
- **Text box** — type a command and press Enter. This always works, even without a
  microphone.

## Talking to ULTRON

1. Click **Mic** (or the orb). The badge says LISTENING and the activity feed names the
   microphone in use.
2. Speak normally; stop for about a second. The utterance is transcribed and the reply is
   shown and spoken. ULTRON does not listen while it is speaking, so wait for the orb to
   turn green again.
3. Click **Mic** again to stop listening. **Stop** always releases the microphone.

What you say is processed on this machine (faster-whisper). The reply voice uses
Microsoft's Edge neural voice when online and the Windows voice when offline; the text of
the reply is sent to Microsoft in the online case, nothing else. Short noises are ignored
("unsure, ignored" in the feed). Only the languages in `assistant.languages` (default
English and Hindi) are considered when deciding what you said; Hindi accuracy with the
default `small` model is limited, see Settings. If the microphone is unplugged or taken
over by another program, listening turns off with an error in the feed; click **Mic** to
try again.

## Commands

There is no command router yet. Anything you type or say is acknowledged with
"Command handling arrives in Phase 3".

*(coming, Phase 3)* English and Hinglish commands such as `open chrome`, `open youtube`,
`naya tab kholo`, `volume up`, `10 second aage badhao`, `battery status`.

*(coming, Phase 4)* Free-form questions answered by a local model through Ollama.

*(coming, Phase 5)* `remind me to … at 7:30 am`, notes, tasks.

## Settings

Edit `config.toml` (copy from `config.example.toml`) or set `ULTRON_*` environment
variables. Key settings:

| Key | Meaning | Default |
|---|---|---|
| `ui.mode` | `chrome`, `edge`, or `none` | `chrome` |
| `ui.port` | local port for the panel | `8765` |
| `paths.data_dir` | logs, database, models | `%LOCALAPPDATA%\Ultron_2.0` |
| `assistant.user_title` | how ULTRON addresses you | `Sir` |
| `assistant.startup_toast` | toast on start | `true` |
| `voice.auto_listen` | start with the microphone on | `false` |
| `voice.input_device` | microphone index or name fragment (`--check` lists them) | Windows default |
| `voice.silence_ms` | pause that ends an utterance | `700` |
| `voice.listen_timeout_s` | turn the mic off after this much quiet (0 = never) | `0` |
| `voice.save_segments` | save captured utterances to `<data_dir>\debug_audio` | `false` |
| `stt.model` | `tiny`, `base`, `small`, `medium`, `large-v3` | `small` |
| `stt.device` | `auto` (GPU then CPU), `cuda`, `cpu` | `auto` |
| `stt.language` | force a language, e.g. `hi`; empty = detect | detect |
| `stt.max_no_speech_prob` | lower to reject more noise | `0.35` |
| `tts.provider` | `auto`, `edge`, `sapi`, `none` | `auto` |
| `tts.voice` / `tts.rate` | Edge voice name and speed | `en-US-EricNeural`, `+15%` |
| `logging.level` | `DEBUG` … `ERROR` | `INFO` |

Hindi: with `small`, about half of the Hindi test commands came out as rough romanised
text. `stt.model = "medium"` (≈1.5 GB download, 1–2 s per utterance on this GPU instead
of under a second) got all six right in testing; `stt.language = "hi"` also helps when you
only speak Hindi. Numbers are in `docs/TESTING.md`.

## Safety controls

- ULTRON only acts through registered tools *(Phase 3)*. Nothing it hears or generates is
  executed as code or shell.
- Consequential actions (deleting, sending messages, submitting forms, purchases, shell
  commands) will always ask for confirmation in the panel *(Phase 3)*.
- The microphone is off until you turn it on, the panel shows green while it is on, and
  **Stop** always releases it. Audio is never recorded to disk unless you set
  `voice.save_segments = true` yourself. The camera *(Phase 7)* follows the same rule.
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
