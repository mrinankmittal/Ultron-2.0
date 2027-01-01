# ULTRON 2.0 — Packaging

How to install from a fresh clone, check that the tree is healthy, and (if you must)
think about a frozen executable. The supported ship path is a Python 3.11 virtualenv,
not a signed installer.

## Fresh clone

```powershell
git clone <this-repo>
cd <repo-folder>
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
.\.venv\Scripts\python.exe -m ultron --check
.\.venv\Scripts\python.exe -m ultron
```

`scripts/setup.ps1` creates `.venv` with Python 3.11, installs
`.[voice,tools,llm,rag,vision,media,graph,dev]`, and downloads Playwright Chromium. Use `-NoUv` to
force `py -3.11` + pip, `-SkipPlaywright` to skip the browser download, `-DryRun` to
print the plan only.

Without the script, the same steps are in `README.md`.

Optional after setup:

```powershell
Copy-Item config.example.toml config.toml
Copy-Item .env.example .env          # only if you will use a cloud LLM key
.\.venv\Scripts\python.exe -m ultron --validate
```

`--validate` prints the effective, non-secret settings, which extras are installed, and
warnings (for example wake word on without auto-listen). It never prints API keys or
WhatsApp numbers. Invalid toml still exits 2.

Runtime data stays in `%LOCALAPPDATA%\Ultron_2.0` (database, logs, Whisper models).

Ollama is a separate install. Pull the chat model before the first question:

```powershell
ollama pull qwen3.5:4b
# optional vision: ollama pull moondream
```

## One command: lint + tests + types

```powershell
.\.venv\Scripts\python.exe -m ultron --verify
# or
powershell -ExecutionPolicy Bypass -File .\scripts\verify.ps1
```

That runs `ruff check`, `ruff format --check`, `pytest`, and `mypy` against this
repository. Exit 0 only when every step passes. Needs the `dev` extra.

## PyInstaller notes

A frozen `Ultron.exe` is **not** the supported distribution. Faster-whisper / CTranslate2
CUDA wheels, Playwright's browser, Eel's panel files, and a separate Ollama service do
not fold cleanly into one file. Prefer the venv + `scripts/setup.ps1`.

If you still want an onedir experiment (not a release artifact):

1. `uv pip install pyinstaller` inside the project venv.
2. Collect package data: `ultron/ui/web/*` and `ultron/memory/migrations/*.sql`
   (already declared in `pyproject.toml` `[tool.setuptools.package-data]`).
3. Hidden imports that Eel / pydantic / faster-whisper typically miss:
   `eel`, `bottle`, `gevent`, `geventwebsocket`, `pydantic`, `pydantic_settings`,
   `faster_whisper`, `ctranslate2`, `sounddevice`, `miniaudio`, `edge_tts`, `pyttsx3`.
4. Use **onedir**, not onefile. Onefile extraction fights GPU libraries and antivirus.
5. Keep the console (`console=True`) so `--check` / `--verify` and the log stream work.
6. Do **not** bundle Ollama, Playwright Chromium, or the Whisper weights. Point the
   frozen app at the same `%LOCALAPPDATA%\Ultron_2.0` data dir and a system Ollama.
7. Expect Windows Smart App Control / Defender to flag an unsigned onedir. Code-signing
   is out of scope.

A passing `--verify` on the source tree is the release gate, not a successful
`pyinstaller` run.

## Release checklist

- [ ] Version in `ultron/__init__.py` and `pyproject.toml` matches.
- [ ] `config.example.toml` and `.env.example` still load (`--validate` / Phase 9 tests).
- [ ] `requirements-lock.txt` regenerated if dependencies changed (`uv pip compile`).
- [ ] `python -m ultron --verify` is green.
- [ ] `python -m ultron --check` is green on the target Windows 11 machine.
- [ ] `python -m ultron` opens the panel; Stop exits 0 with `ULTRON stopped cleanly`.
- [ ] Known limitations below still match what the build actually does.
- [ ] No `.env`, `config.toml`, or `%LOCALAPPDATA%\Ultron_2.0` files are committed.
- [ ] Tag the version only after the items above.

## Known limitations

- **Windows 11 + Python 3.11 only.** Other interpreters and OS versions are not tested.
- **No official installer.** Setup is the venv script above. There is no Microsoft Store
  package and no signed `Ultron.exe`.
- **Ollama is external.** Questions need `ollama serve` and a pulled model. Commands
  still work when the model is down; they say so out loud.
- **First STT start downloads ~460 MB** (`stt.model = "small"`) into the data dir.
- **VRAM is shared** by Whisper and the local LLM. An 8 GB laptop GPU is the design
  point; larger Whisper models plus a 4B chat model can evict each other.
- **Hindi STT** with `small` is rough (romanised leftovers). `medium` is better and
  slower; numbers are in `TESTING.md`.
- **Wake word is a phrase gate**, not OpenWakeWord. It listens for the assistant name
  after the microphone is on. Typed panel input is never gated.
- **Fuzzy routing** can steal a near-miss: `what's the weather in Bangalore` may match
  `what is the weather like` and use `tools.home_place` instead of Bangalore. Prefer
  `weather of Bangalore` or `bangalore ka mausam`.
- **WhatsApp** is the Desktop app only (`whatsapp://send`). Video / voice clicks the
  English "Video call" / "Voice call" buttons. There is no WhatsApp Web path and no
  cellular `tel:` call.
- **Shutdown / restart / sleep** stay confirm-gated. WhatsApp send and call do not.
- **Camera** is off until Cam / `camera on` / a one-shot `what do you see`. Gestures
  need MediaPipe; `what do you see` needs a pulled local VLM (`moondream` by default).
- **Startup console** may print `--- Logging error ---` once or twice while handlers
  start. It does not stop the app; `ultron.log` is the record.
- **YouTube / recording notes** need FFmpeg on PATH and `.[media]` (`yt-dlp`) for
  YouTube. Only watch / short / live / embed links are downloaded. `yt-dlp` can break
  when YouTube changes formats. Hinglish Sarvam is off until a key is set.
- **Image generation** and a phone-camera stream are deferred. No unofficial scrape APIs.
