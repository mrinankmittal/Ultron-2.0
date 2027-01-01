# ULTRON 2.0 — Testing

Only results that were actually executed are recorded here, with the command and date.

## How to run

```powershell
.\.venv\Scripts\python.exe -m ultron --verify # ruff + format + pytest + mypy (Phase 9)
.\.venv\Scripts\python.exe -m pytest          # unit tests only (no mic, camera, window or keys)
.\.venv\Scripts\python.exe -m ruff check .    # lint
.\.venv\Scripts\python.exe -m ruff format --check ultron tests
.\.venv\Scripts\python.exe -m mypy            # types
.\.venv\Scripts\python.exe -m ultron --validate  # effective settings; no secrets
.\.venv\Scripts\python.exe -m ultron --check  # machine diagnostics

# Real speech model round trip (downloads/uses the model in <data_dir>\models, a few seconds):
$env:ULTRON_INTEGRATION = "1"; .\.venv\Scripts\python.exe -m pytest tests/integration -s
```

## Phase 1 — 2026-10-23

Machine: Windows 11 (10.0.26300), Ryzen 9 8940HX, 24 GB, RTX 5060 Laptop 8 GB,
CPython 3.11.15 in `.venv` (uv 0.13.3).

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **37 passed** in 0.43 s |
| `python -m ruff check .` | All checks passed |
| `python -m ruff format ultron tests` | 5 files reformatted, then clean |
| `python -m mypy` | Success: no issues found in 18 source files |

Test modules and what they cover:

- `tests/test_config.py` — defaults, toml, env override, deep merge, CLI overrides,
  invalid value / broken toml / missing file → `ConfigError`, cwd discovery.
- `tests/test_events.py` — subscribe/publish/unsubscribe, base-class subscription,
  failing handler → `ErrorEvent` without recursion, frozen events.
- `tests/test_state.py` — legal path, illegal transition raises and keeps state, no-op
  self-transition, STOPPING is terminal, fail/recover, every state can stop.
- `tests/test_supervisor.py` — start order, reverse stop, start failure rolls back and
  raises `ServiceError`, slow stop reported as leak, stop exception does not skip others,
  `ShutdownRequested` sets the flag, non-services rejected.
- `tests/test_assistant.py` — text turn runs on the `assistant` thread, state sequence
  thinking → idle → stopping, reply/activity content, blank input ignored, idempotent stop.
- `tests/test_startup_and_cli.py` — diagnostics coverage with network faked, formatter,
  greeting without toast, `--check` exit 0, bad config exit 2, secret redaction in logs.
- `tests/test_ui_server.py` — bus → outbox mapping, snapshot contents, unsubscribe on stop,
  single "stopping" push with a fake Eel.

### `python -m ultron --check` (actual output)

```
[OK  ] ultron    version 2.0.0a1
[OK  ] python    3.11.15 (D:\Desktop\Ultron 2.0\.venv\Scripts\python.exe)
[OK  ] config    defaults + environment (no config.toml found)
[OK  ] data_dir  C:\Users\mrina\AppData\Local\Ultron_2.0
[OK  ] log_dir   C:\Users\mrina\AppData\Local\Ultron_2.0\logs
[OK  ] browser   chrome: C:\Program Files\Google\Chrome\Application\chrome.exe
[INFO] audio     sounddevice not installed yet (Phase 2)
[INFO] camera    camera is off by design; checked when vision arrives (Phase 7)
[OK  ] ollama    1 model(s): gemma3:1b
[OK  ] gpu       NVIDIA GeForce RTX 5060 Laptop GPU, 8151 MiB, 120 MiB
[OK  ] internet  online
```

### Manual end-to-end (Phase 1 acceptance)

| Step | Expected | Observed |
|---|---|---|
| `python -m ultron --no-window --port 8790`, open URL in a browser | Panel renders orb, "Idle" badge, "connected", greeting reply | Yes (screenshot taken) |
| Type `open chrome`, Enter | Transcript shown, state thinking → idle, reply "I heard: … Phase 3", activity "router / skipped", history entry | Yes; log shows `idle -> thinking open chrome`, `thinking -> idle` |
| Click **Stop** | "stopping" state, process exits 0, port released | Yes; log: `shutdown requested: stop button`, `stopped ui/startup/assistant`, `ULTRON stopped cleanly`; `netstat` shows no listener |
| `python -m ultron` (Chrome app window) | Window opens, panel usable | Yes; user typed "Hi" in the window and pressed Stop; clean shutdown logged |
| Close the window (no Stop) | One-second grace, then clean shutdown | Yes; log: `panel window closed` → `ULTRON stopped cleanly` |
| Refresh the page (F5) | Assistant keeps running | Yes; process alive after reload, no shutdown logged |
| Close the last panel tab | Clean shutdown | Yes; same log sequence, listener gone |

### Fixes made during verification

- `SettingsConfigDict(**parent, toml_file=...)` raised "multiple values for keyword";
  replaced with a dict merge.
- Early bus events were delivered twice to the page (Eel's pre-connection call queue plus
  the snapshot replay). The pump now drops pushes while no page is connected.
- Closing the window shut down instantly, which would also have fired on a page refresh.
  Added a one-second grace check (`UIServer._close_check`).

### Known test-environment artifact

Twice during verification the headless server process vanished without any log line at the
same instant the IDE's embedded browser tab crashed ("Restart Browser"). Launching the
server through WMI (not as a child of the tool shell) and restarting that browser made the
problem disappear. Nothing in the application logs or `faulthandler` output pointed at
ULTRON; this is recorded so it is not mistaken for an application bug later.

### Not verified yet

- Edge fallback when Chrome is absent (Chrome is installed on this machine).
- `ui.mode = "edge"` directly.
- Behaviour when port 8765 is already taken (code path exists, error message untested).

## Phase 2 — Voice I/O — 2026-10-23

Dependencies installed into `.venv` with `uv pip install -e ".[voice,dev]"` (versions from
`uv pip list`): faster-whisper 1.2.1, ctranslate2 4.8.3, onnxruntime 1.31.0 (Silero VAD),
sounddevice 0.5.6, numpy 2.4.6, edge-tts 7.3.1, pyttsx3 2.99, miniaudio 1.71. The Windows
`ctranslate2` wheel bundles `cudnn64_9.dll` and a static cuBLAS, so the GPU path needs
only the NVIDIA driver — no CUDA toolkit and no `nvidia-*` pip packages. Nothing was
installed globally. `requirements-lock.txt` was regenerated with
`uv pip compile pyproject.toml --extra voice --extra dev` and matches the environment.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **69 passed, 1 skipped** in ~3 s (the skip is the opt-in integration test) |
| `ULTRON_INTEGRATION=1 python -m pytest tests/integration -s` | **1 passed**: SAPI-spoken "Ultron, open YouTube and play some music please." → faster-whisper small on cuda/float16 → exact text, 0.64–1.00 s |
| `python -m ruff check .` / `ruff format` | All checks passed / 35 files unchanged |
| `python -m mypy` | Success: no issues found in 22 source files |

New test modules:

- `tests/test_audio_io.py` — `resample` length/dtype, `rms`, `Segmenter` calibration then
  one utterance, fixed-threshold blip rejection, `max_utterance_s` cut, level tracking,
  **frames are copied out of a reused driver buffer** (regression for the bug below),
  `AudioPlayer.envelope` normalisation, WAV decode through miniaudio.
- `tests/test_microphone.py` — `Microphone` against a fake `sounddevice` module: on/off
  events and device selection, speech → `AudioSegment`, muted while speaking, device loss →
  error + listening off + recoverable, intentional close not reported, listen timeout,
  `auto_listen`, stop while the callback is running.
- `tests/test_stt.py` — fake provider: segment → `Transcript` + `TextInput(source="voice")`,
  blank text dropped, low-confidence utterance ignored with a "skipped" activity, load
  failure → `ErrorEvent` and clean stop, `save_segments` writes a 16 kHz WAV, `provider=none`.
- `tests/test_tts.py` — first provider used and `SpeechLevel` stream ends at 0.0, fallback
  on `ProviderError`, offline skips Edge, all-fail → `False` + activity, disabled speaker,
  `build_tts` honours `auto|sapi|none`.
- `tests/test_assistant.py` — reply spoken with thinking → speaking → idle, listening
  changes the resting state (… → speaking → listening), `SpeakRequest` shown and spoken,
  `stop()` cancels speech.

### Hardware probes (actual numbers, this machine)

| Probe | Result |
|---|---|
| Default input device | Microphone Array (AMD Audio Device), 16 kHz accepted directly, 11 input devices listed by `--check` |
| faster-whisper `small`, first load | cuda/float16: 145 s (model download ~460 MB), transcribe 2.90 s cold / 0.48 s warm |
| faster-whisper `small`, cached | cuda/float16 loads in **1.2–1.4 s**; 2–4 s utterances transcribe in **0.3–1.0 s** |
| faster-whisper `small` on CPU int8 | load 1.4 s, transcribe 3.1–3.4 s for a 3 s utterance (fallback path, works) |
| VRAM (`nvidia-smi` via `--check`) | 120 MiB idle → 758 MiB with `small` float16 loaded (≈ 640 MB for the model) |
| Edge TTS (`en-US-EricNeural`) | 1.2–2.4 s to synthesise a one-sentence reply (network bound) |
| Windows SAPI (offline) | 3.2 s WAV for one sentence, synthesised in well under a second |
| Voice round trip (end of speech → reply starts) | ≈ 0.7 s STT + 1.2–2.4 s TTS ≈ **2–3 s** |

### Manual end-to-end (Phase 2 acceptance)

Server launched with `python -m ultron --no-window --port 8791 --log-level DEBUG`, panel in
a browser, user at the machine.

| Step | Expected | Observed |
|---|---|---|
| Start | Greeting shown **and spoken**; `stt ready: faster-whisper small on cuda/float16` in the activity feed | Yes; `thinking -> speaking -> idle`, `edge synthesized 14400 bytes in 2.00s` |
| Click **Mic** (or the orb) | Button turns green "Mic on", badge LISTENING, `mic listening on Microphone Array` activity | Yes (screenshot) |
| Speak "What are you capable of?" | Transcript, reply shown and spoken, mic muted while speaking, back to LISTENING | Yes: `heard 'What are you capable of?' (en, 69%, 1.98s audio in 0.71s)` → `listening -> thinking -> speaking -> listening` |
| Speak "Who are you?" | Same | Yes, 51 %, 0.61 s |
| Speak in Hindi | Detected as `hi`, transcript shown | Detected `hi` (54 %); the `small` model's Hindi text was garbled — see "Not verified" |
| Sit quietly for 3 min with the mic on | No phantom replies | Yes: zero utterances emitted |
| Play speech through the laptop speakers | — | Mic hears energy but Whisper finds no speech (`no_speech_prob` 0.69): the AMD audio DSP cancels its own output. Loopback is not a valid mic test on this machine; a human voice is. |
| `voice.input_device = "NoSuchMicrophone"`, click Mic | Error in the feed, assistant keeps running | Yes: `ErrorEvent` + `mic could not start: no input device matches …`, `set_listening` returns `False`, clean stop |
| `tts.provider = "sapi"` (offline voice) | Greeting and reply spoken with the Windows voice | Yes: `voices: sapi`, 165 level events, settles at 0.0 |
| **Stop** while listening | Mic released, all six services stop, exit 0 | Yes: `stopped microphone in 0.04s`, `ULTRON stopped cleanly`, port released |

### Bugs found and fixed during verification

- **Captured utterances were silence.** `Segmenter` stored the frame arrays the PortAudio
  callback handed it; those are views into a buffer the driver reuses, so by the time an
  utterance was assembled it was zeros/garbage (`rms=0.0000` in the log for 2–12 s
  "utterances"). Frames are now copied on retention. `test_segmenter_copies_frames_from_a_reused_buffer`
  fails on the old code and passes on the new.
- **Noise became words.** Whisper turns keyboard clicks and room noise into "you", "Thank
  you." or Welsh. Measured on saved segments: genuine speech has `no_speech_prob` ≤ 0.25,
  phantoms ≥ 0.45, while `avg_logprob` does *not* separate them (a genuine "Open YouTube."
  scores −0.78, a phantom −0.69). Defaults are therefore `stt.max_no_speech_prob = 0.35`
  (segment-level, the real filter) and `stt.min_confidence = 0.3` (utterance-level floor),
  plus faster-whisper's bundled Silero VAD. With these, 3 minutes of quiet produced nothing.
- `miniaudio.decode` silently resampled everything to 44.1 kHz; playback rate is now
  explicit (`AudioPlayer.PLAYBACK_RATE = 48000`).
- `httpcore2`/`httpx2`/`faster_whisper` debug logging drowned the application log at
  `--log-level DEBUG`; silenced to WARNING.

### Remaining acceptance items, closed 2026-10-23 (second pass)

| Item | How it was exercised | Result |
|---|---|---|
| CPU-only recognition through the app | `ULTRON_STT__DEVICE=cpu`, services built by `app.build()`, SAPI sentence published as an `AudioSegment` | `whisper small loaded on cpu/int8 in 1.9s`; exact transcript `'Ultron, open YouTube, and play some music please.'` in **3.07 s**; reply published |
| Stop while ULTRON is mid-sentence | `Speaker.speak()` of a ~7 s sentence on a thread, `cancel()` after 0.6 s | `speak()` returned **0.23 s** after cancel with `False`; last `SpeechLevel` = 0.0 |
| Edge TTS fails for real, mid-session | `socket.getaddrinfo` made to fail for hostnames only (IP probes still work, as in a DNS outage / captive portal) | `is_online()` = True, `edge-tts failed: ClientConnectorDNSError … speech.platform.bing.com`, SAPI spoke the sentence, total 2.97 s |
| Microphone lost while listening | PortAudio's `finished_callback` now handled (`Microphone._on_stream_finished`); fake-stream test `test_device_loss_turns_listening_off_with_an_error` plus `test_intentional_close_is_not_reported_as_loss` | `ErrorEvent` "microphone stopped: device unplugged or in use", activity `microphone lost`, `ListeningChanged(False, "device lost")`, mic can be turned on again. **Not physically tested** — the only microphone here is the built-in array, which cannot be unplugged |
| `voice.auto_listen = true` on real hardware | `ULTRON_VOICE__AUTO_LISTEN=1` | Mic open before the greeting: `idle -> listening auto_listen`, then `-> thinking -> speaking -> listening` |
| `voice.listen_timeout_s` on real hardware | `ULTRON_VOICE__LISTEN_TIMEOUT_S=8` | `listening -> idle timeout` once 8 s had passed since the last speech (the mic is muted while ULTRON speaks, so the clock effectively runs from the end of the exchange) |
| Hindi recognition (`small`) | SAPI *Hemant* Hindi voice, six commands, `assistant.languages = ["en","hi"]` | 3/6 recognised as Hindi and phonetically close (`समे` for `समय`, `क्रूम` for `क्रोम`); 3/6 came out as romanised English (`Avaach Barhow`, `The second Aage Bharhao`). Usable for Hinglish phrase matching in Phase 3, not for dictation |
| Hindi recognition (`medium`, ~1.5 GB, cuda/float16) | same probe | **6/6 semantically right**: `अभी समे क्या हुआ है।`, `आवाज बर्हाओ`, `नेया टेब कोलो`, `10 सेकंड आगे बढाओ`; two were rendered as English (`Ultron, open YouTube`, `Turn off the Chrome`). 1.0–2.1 s per utterance vs 0.3–0.6 s for `small`. `small` stays the default; `stt.model = "medium"` is the documented Hindi option |

Findings that changed the code in this pass:

- Free language detection returned **Portuguese** (`Tem um trabalho, não?`, 42 %) for room
  speech. `FasterWhisperSTT._pick_language` now runs `detect_language` and keeps only the
  configured `assistant.languages`; a single configured language is forced outright.
- The **first** utterance after start took 3.08 s on the GPU (CUDA kernel compilation), the
  next 0.67 s. `Transcriber` now warms the model with one silent second after loading.
- `hotwords=assistant.name` biases decoding towards "Ultron".
- `comtypes` INFO chatter silenced.

### Still not verified

- Physical microphone loss (see above). The code path is covered by tests with a fake
  PortAudio stream.
- A machine with no CUDA driver at all (the CPU path was *forced*, not *fallen back to*).

## Phase 3 — 2026-10-24

The first Phase 3 build was removed and rebuilt in full at the user's request. Before the
rebuild the tree was taken back to the Phase 2 state plus the orb work and re-checked:
**69 passed**, 1 skipped; ruff and mypy clean; `--check` all OK. The numbers below are for
the rebuild. `.[tools]` was installed (`playwright 1.64.1`, `pycaw 20260927`,
`pyautogui 0.9.54`, `wmi 1.5.1`, `comtypes 1.4.17`) and `playwright install chromium`
run; `requirements-lock.txt` regenerated with `--extra tools`.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **141 passed**, 1 skipped (real-Whisper integration, opt-in), 2.1 s |
| `python -m ruff check ultron tests` / `ruff format --check` | All checks passed / 62 files unchanged |
| `python -m mypy` | Success: no issues found in 45 source files |
| `python -m ultron --check` | all required checks OK (python 3.11.15, chrome, 11 input devices, ollama `gemma3:1b`, RTX 5060, online) |

New test modules:

- `tests/test_router.py` — the acceptance phrases (`open youtube`, `naya tab kholo`, `volume up`, `10 second aage badhao` → seek +10, `aage badhao` → seek +5) and 17 more, exact-beats-slotted ordering, wake word / punctuation stripping, Devanagari (`नया टैब खोलो`, `यूट्यूब खोलो`, `आवाज बढ़ाओ`), the live mishearings (`Naya Ta Kulu`, `नाया ताब खोलूम`, `10 सेकंड आगे बढाओ`, `open a new tap`, `open crome`, `open notpad`, `yootube kholo`), and that power actions / `volume down` / short or unrelated text are never fuzzy-matched.
- `tests/test_tools.py` — every tool with its hardware replaced: unknown app never reaches the launcher; the allowlist value (and only that) is launched; shell metacharacters rejected; extra arguments rejected by pydantic; catalogue URL opened; search/play URLs encoded; seek presses arrows only with a player title in front; media keys never use arrows; volume/brightness step, clamp, mute; missing `pycaw`/`wmi` reported; power risk per action; shutdown builds `shutdown /s /t 45`; abort reports "no shutdown"; non-http link never reaches the browser; missing Playwright reported with the install hint and the session retries.
- `tests/test_phase3.py` — through the real `Assistant`: cancel runs nothing and audits `skipped / not confirmed`; accept runs `shutdown /s /t 30`; an answer with the wrong request id is ignored and the timeout means no; Stop interrupts a pending confirmation in < 1.5 s; unknown app → spoken refusal; unmatched text → honest reply; tool result reaches Reply, Activity and the audit row; secret-shaped values redacted; battery alerts once per discharge and re-arms after recovery; the panel queues `ask_confirmation` / `close_confirmation`.

### Voice → router → tool (real Whisper, real launch)

`SapiTTS` synthesised "Ultron, open notepad.", the app was built with `app.build()`
(UI mode none, TTS off) and the audio published as an `AudioSegment`:

| Step | Result |
|---|---|
| Whisper `small` cuda/float16 | loaded 1.2 s, warm-up 0.34 s, heard `'Ultron, Open Notepad'` (en, 70 %) in **0.41 s** |
| Router | `open_application {'name': 'notepad'}` |
| Tool | `launched 'notepad'`; notepad.exe count 0 → 1 (closed afterwards) |
| Stop | all 8 services stopped ok |

### Live panel (STT and TTS on, `--no-window`, real data dir)

Driven from a browser against the panel while the user was also speaking to it.

| Step | Result |
|---|---|
| Spoken by the user: "open chrome" | heard `Open Chrome` (53 %) → Chrome launched |
| Spoken by the user: "naya tab kholo" | heard `Naya Ta Kulu` / `नाया ताब खोलूम` → **not matched** by the exact-only router. Fixed: transliteration + guarded fuzzy pass (D-017); both now route to `browser_navigate new_tab` (ratios 0.77 / 0.87) |
| `system status` | `CPU 9 percent, memory 69 percent, battery 48 percent.` |
| `volume up` / `volume down` | 52 → **62** → 52 (read back through Core Audio) |
| `brightness down` / `brightness up` | 56 → **46** → 56 (WMI) |
| `open foobar` | `foobar is not on my app list, so I won't open it.` nothing launched |
| `open crome` | fuzzy name → `Opening chrome.` |
| `what is the capital of France` | `I don't have a command for …`, activity `router / skipped` |
| `naya tab kholo` | first run: `Browser automation is not available … spawn UNKNOWN` — Chromium had been moved from the sandboxed download path and kept ACLs the Chromium sandbox rejects (`Sandbox cannot access executable … Access is denied`). `icacls … /reset /T` fixed it. Second run: **`Opened a new tab.`** in 1.4 s (window visible) |
| `go to https://example.com` | `Opened Example Domain.` 0.35 s |
| `read the page` | `The page says: This domain is for use in documentation examples …` (limit lowered from 600 to 400 characters: six languages took 27 s to speak) |
| ULTRON's Chromium closed from outside, then `go to https://example.com` | log `browser window was closed; relaunching` → `Opened Example Domain.` in 0.66 s |
| `aage badhao` with Cursor in front | `No media player is in front, so I didn't press anything.` |
| `pause` | `Play, pause.` (global media key) |
| `open youtube` | `Opening youtube.` in the user's browser |
| `shutdown` → **Cancel** | dialog `Shut down this computer in 30 seconds?`, Cancel focused by default, reply `Cancelled. Nothing was done.`, activity `skipped`, `shutdown /a` afterwards → 1116 "no shutdown was in progress" |
| `restart the computer` → **Escape** | dialog shown, Escape declines, same reply |
| Stop (three sessions) | every service stopped in ≤ 0.14 s, `browser closed`, `ULTRON stopped cleanly`, 0 Playwright Chromium processes left |
| Audit | `%LOCALAPPDATA%\Ultron_2.0\ultron.db` `audit` table: 30 rows with tool, redacted args, status, duration |

No confirm dialog was accepted in these sessions.

### Not verified live

- Battery alert (the machine was at 48–61 %); the logic is unit-tested with a fake reader.
- Sleep and lock (`power_action sleep/lock`) — would have interrupted the session; the
  Windows calls are wrapped in `tools/power.py` and unit-tested through fakes.
- Seeking inside a real player: arrow presses were only exercised with a fake front title.

### Recheck 2026-10-24 (phases 3–6 together)

A live in-process pass found **volume up** and **brightness down** failing through the
assistant: `CoInitialize has not been called` / WMI “thread without CoInitialize”.
Those tools run on the tool-runner thread, which had never entered a COM STA. Fixed:
`com_thread()` in `integrations/windows.py`, entered for the life of `ToolRunner` and
around each volume/brightness call. After the fix, the same pass read **52 → 62**
(then restored) and **56 → 46** (then restored). The rest of phases 3–6 still passed
(36/36): unknown-app refusal, shutdown cancel, Ollama `Paris.`, note + 3-second
reminder fire, spoken AM/PM alarm, cited `reactor-manual.pdf, page 2`, no evidence,
France still to the model.

## Phase 4 — 2026-10-24

`.[llm]` was already in the lockfile (`ollama`, `httpx`). Default model: Ollama
`gemma3:1b`, `think=off` (the think field is omitted). `qwen3:4b` is the optional
larger / tools model.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **171 passed**, 1 skipped (real-Whisper integration, opt-in), 3.6 s |
| `python -m ruff check ultron tests` / `ruff format --check` | All checks passed / 69 files unchanged |
| `python -m mypy` | Success: no issues found in 51 source files |
| `python -m ultron --check` | all required checks OK; `ollama gemma3:1b ready; 2 model(s): qwen3:4b, gemma3:1b` |

`tests/test_llm.py` covers: think-block stripping and history; a valid tool call becomes a
proposal; unknown / non-object / invalid / extra-field tool calls are rejected and logged;
connection errors retry once then become `Unavailable`; timeouts are not retried; history
is bounded and tools can be disabled; health probe publishes activity; **routed
`open notepad` never calls the provider**; a question is answered by the model; a model
proposal runs through the tool gate; a model-proposed shutdown still needs confirmation
and cancel runs nothing; a down host gives the offline reply; Stop abandons a slow call
in < 1.5 s; Ollama parse / think-drop / **tools-drop** / missing-model health; cloud
Bearer header and OpenAI-shaped tool calls (malformed JSON args left for the orchestrator).

### Live (Ollama `gemma3:1b`, RTX 5060 8 GB)

Whisper `small` from a concurrent Ultron session was already in VRAM.

| Step | Result |
|---|---|
| `nvidia-smi` before the first ask | 4661 MiB used / 8151 MiB |
| `what is the capital of France` (cold, empty registry) | **Paris.** in **13.2 s** (model load) |
| VRAM after that ask | **5728 MiB** (Δ **+1067 MiB** for `gemma3:1b`) |
| `Name one river in France.` (warm) | **The Seine.** in **0.09 s** |
| Dead host `http://127.0.0.1:1` | `I can't reach the language model right now, so I can only run commands. Ollama is not running at …` (4.6 s, one retry) |
| `open notepad` with a spy provider | launched `notepad`; **0** provider calls |

### Live panel (`--no-window --port 8796`)

First run with the full tool registry: `gemma3:1b` returned HTTP 400
`does not support tools`. The orchestrator retried the same payload and reported offline.
Fixed: the Ollama provider retries once without tools and remembers. Second run:

| Step | Result |
|---|---|
| Health / warm-up | `gemma3:1b ready`; model loaded in 0.1 s (already resident) |
| Typed `what is the capital of France` | router miss → `does not accept tools; retrying without them` → **Paris.** in **0.34 s** (101 prompt / 3 completion tokens). Reply and activity `llm / ok` |
| System card | `language model ollama gemma3:1b` |
| Typed `system status` | `command → system_status` (no second model call); `CPU 6 percent, memory 70 percent, battery 94 percent.` |
| Stop | every service, including `llm`, stopped in 0.00 s, `ULTRON stopped cleanly` |

### Live switch to `qwen3:4b` (same machine, 2026-10-24)

`think=false` on this model dumped reasoning into `content` and blocked `tool_calls`.
The provider now **omits** the think field when `llm.think = "off"`. An empty first
reply is retried once with `think=false` and no tools so something can still be spoken.

`gemma3:1b` was unloaded (`keep_alive=0`) so the numbers below are `qwen3:4b` alone.

| Step | Result |
|---|---|
| Ollama `ps` | `qwen3:4b` Q4_K_M, **3878 MiB** at 8192 context |
| `nvidia-smi` | **3925–3942 MiB** used / 8151 MiB |
| `what is the capital of France` (resident) | **The capital of France is Paris.** in **1.54–1.67 s** |
| Follow-up `Name one river in France.` | **The Seine is a major river in France.** in **1.91–2.56 s** |
| `open a writing app` | `ProposedTool open_application {'name': 'writing app'}` (allowlist would refuse) in **3.0 s** |
| `how busy is this computer right now` | `ProposedTool system_status {'focus': 'all'}` in **3.5 s** |
| `France ki rajdhani kya hai` | First turn empty, retry with `think=false` leaked a long reasoning dump (7.2 s). English Q&A is the reliable path |

With Whisper `small` also loaded (~1 GB), expect about **5 GB** used. Fits the 8 GB card.

Default was switched back to `gemma3:1b` at the user's request. To use the larger model:
`llm.model = "qwen3:4b"`.

### Not verified live

- Cloud provider against a real OpenAI-compatible endpoint (unit-tested with `httpx.MockTransport`).
- Whisper + `qwen3:4b` in the same panel session (VRAM added from the separate measurements).

## Phase 5 — 2026-10-24

SQLite + migrations, conversation turns, notes, tasks, reminders/alarms, one-thread
scheduler, Data card. Isolated live data dir so the developer's own `ultron.db` was not
touched. STT/TTS/LLM set to `none` so the check is the memory path, not the model.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **192 passed**, 1 skipped, 5.3 s |
| `python -m ruff check ultron tests` / `ruff format --check` | All checks passed / 77 files already formatted |
| `python -m mypy` | Success: no issues found in 57 source files |

`tests/test_memory.py` covers CRUD for notes/tasks/reminders, conversation turns and
`clear("history")`, preference rewrite, migrations applied once (`id == [1]`), clock
phrases, tool spoken replies, and **no API key in the DB or logs**. `tests/test_phase5.py`
covers a routed `remember that the gate code is 1234` writing a note and both turns, a
routed `remind me to stretch in 8 seconds` at a frozen clock, UI `get_data` /
`clear_data("history")` emptying messages while keeping notes, and a due reminder firing
after a new `Scheduler` is started on the same file.

### Live panel (`--no-window --port 8797`)

| Step | Result |
|---|---|
| Start | `starting scheduler` then the other services; panel at `http://127.0.0.1:8797/index.html` |
| Typed `remember that the gate code is 1234` | `command → create_note {'text': 'the gate code is 1234'}`; reply **Noted: the gate code is 1234**; Data **Notes — 2**, history **4** |
| Typed `remind me to stretch in 8 seconds` at 10:01:55 | reply **I'll remind you to stretch in 8 seconds.** |
| 10:02:03 | log `firing reminder 1`; activity **Reminder: stretch**; Data **Reminders — 1** |
| Data → Delete conversation history | Data **Conversation history — 0**; notes still **2** |
| SQLite after delete | `messages` 0; notes still present; reminder `stretch` has `fired_at` set; `schema_migrations` is `[1]` |
| Stop | `stopped assistant` then `stopped scheduler`, both 0.00 s; `ULTRON stopped cleanly`; exit 0 |

Restart-after-set is proven by the unit test (same db file, new `Scheduler`, due row
fires). The live 8-second fire is the same scheduler on a running process.

## Phase 6 — 2026-10-24

Local RAG: PDF/DOCX/TXT/MD extract, page-aware chunks, hashing embeddings in `ultron.db`,
`search_documents` answers only from retrieved passages.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **209 passed**, 1 skipped, 5.6 s |
| `python -m ruff check ultron tests` / `ruff format --check` | All checks passed |
| `python -m mypy` | Success: no issues found in 64 source files |

`tests/test_rag.py` covers plain/PDF/Word extract, chunk page numbers, a two-page PDF
hit on **page 2**, content-word overlap, and `No evidence found in your documents.`
`tests/test_phase6.py` covers: index then `what coolant does the reactor use` cites
`reactor-manual.pdf, page 2` without calling the model; explicit search for an unindexed
topic returns the no-evidence sentence; `what is the capital of France` still reaches
the model.

### Live (in-process, Ollama `gemma3:1b`)

Indexed a folder with `reactor-manual.pdf` (2 pages) and `notes.md`.

| Step | Result |
|---|---|
| `index my documents` | `Indexed 2 files, 3 passages from …\documents.` |
| `what coolant does the reactor use` | `The reactor coolant is distilled water only. (reactor-manual.pdf, page 2)` |
| `search my documents for the president of mars` | `No evidence found in your documents.` |
| `what is the capital of France` | `Paris.` (model, not the index) |

## Phase 7 — 2026-10-24

Wake-word phrase gate, Open-Meteo weather, Wikipedia research, WhatsApp Desktop send,
catalogued voices, explicit camera, hand gestures on the open camera, and
two workflows. Image generation and a phone-camera stream stay deferred.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **305 passed**, 1 skipped |
| `python -m ruff check ultron tests` / `ruff format --check` | All checks passed |
| `python -m mypy` | Success: no issues found in 82 source files |

`tests/test_phase7.py` covers: wake ignore / name-only "Yes?" / typed input never gated;
weather with a fake Open-Meteo payload and the empty-place prompt; Wikipedia research
citation; WhatsApp `whatsapp://send` then Enter with no confirm; voice list/set;
frozen local time; camera off until asked and released on stop; describe-scene one-shot;
gestures off never opens the camera; tracker swipe / palm / fist; Cam-on starts
detection; `good morning` and `research … and note it`; panel `set_camera` + snapshot.
`tests/test_router.py` still maps `search for weather in delhi`
to `search_web`, and adds weather / research / WhatsApp / voice / camera phrases.

### `python -m ultron --check` (this machine)

```
[OK  ] camera    off until you ask (device 0; OpenCV present)
[OK  ] ollama    qwen3.5:4b ready; 2 model(s): qwen3.5:4b, gemma3:1b
[OK  ] internet  online
```

`opencv-python-headless==5.0.0.93` was installed into `.venv` for the live camera path
(`uv pip install "opencv-python-headless>=4.10"`).

### Live (Open-Meteo + Wikipedia, then isolated panel on port 8799)

| Step | Result |
|---|---|
| `GetWeather(place="Delhi")` in-process | `In Delhi, National Capital Territory of Delhi, India it is 29.0 degrees Celsius with partly cloudy skies, humidity 49 percent, wind 4.1 kilometres an hour.` |
| `ResearchTopic(query="photosynthesis")` in-process | Starts `Photosynthesis. Photosynthesis is a system of biological processes…` with the Wikipedia source |
| Panel **Cam off** present, connected | Yes |
| Typed `what time is it` | Activity `local_time` / `It is Saturday, 24 October, 12:48 PM.` |
| Typed `weather in delhi` | Activity `get_weather` / same 29.0 °C Delhi reading |
| Click **Cam** | Badge **Cam on**, activity `camera on`; click again → **Cam off**, `camera off` |
| **Stop** | Camera service stopped in 0.00 s (released). Transcriber overran its 5 s stop while Whisper was still loading (known Phase 2 load/stop race, not new) |

`describe_scene` / `moondream` and the pinch-vs-mic split were finished in the Phase 7
close-out section below. WhatsApp sends in the desktop app with no confirm.
`voice.wake_word` stays off by default.

## Weather catalog + spoken news — 2026-10-24

Worldwide and India weather (catalog + Open-Meteo geocode + India/world snapshots) and
`get_news` from official publisher RSS (India and world channels). Replies are spoken
through the existing TTS path.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **282 passed**, 1 skipped |
| `python -m ruff check ultron tests` | All checks passed |
| `python -m mypy` | Success: no issues found in 80 source files |

Covered in `tests/test_tools.py` (catalog, snapshots, fake RSS), `tests/test_router.py`
(temperature / news phrases; `search for latest news` still opens Google), and
`tests/test_phase7.py` (assistant speaks the news briefing).

### Live (Open-Meteo + BBC RSS, in-process)

| Step | Result |
|---|---|
| `GetWeather(place="kerala")` | Thiruvananthapuram 27.1 °C, rain showers |
| `GetWeather(place="noida", focus="temperature")` | Noida 29.6 °C (not Lucknow) |
| `GetWeather(place="tokyo")` | Tokyo 15.1 °C, light drizzle |
| `GetWeather(place="germany", focus="temperature")` | Berlin 10.7 °C |
| `GetWeather(place="india")` | Snapshot of all 36 states/UTs, starts Andhra Pradesh 30.8 |
| `GetWeather(place="world")` | NY / London / Delhi / Tokyo / Sydney and the other world cities |
| `GetNews(place="india")` | India-only briefing from multiple official Indian feeds |
| Spoken `What is the latest news for today in India?` | Routes to `get_news` with `place=india` (no LLM guess) |
| `GetNews(channel="ndtv")` | "From NDTV." plus five current headlines |
| `GetNews(channel="list")` | Names every India and world channel in the catalog |

## Phase 7 close-out — 2026-10-24

Leftovers closed: pinch no longer fights the microphone, `what do you see` talks to a
pulled local `moondream`, listen can be started by voice, and spoken replies fall back
to SAPI after 6 s if Edge TTS stalls.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **312 passed**, 1 skipped in 9.59 s |
| `python -m ruff check ultron tests` / `ruff format --check` | All checks passed |
| `python -m mypy` | Success: no issues found in 83 source files |
| `python -m ultron --check` | All required checks passed; camera `OpenCV + MediaPipe Hands ready; moondream ready` |

`tests/test_phase7.py` now also covers: a *held* pinch only changes orb scale; a *quick*
pinch-release toggles the mic; `start listening` / `stop listening`; describe reports a
missing VLM; `_model_present` matches `moondream:latest`.

### Live (in-process, 2026-10-24)

| Step | Result | Budget |
|---|---|---|
| `GetWeather(place="delhi")` | New Delhi 30.0 °C, clear skies | 0.87 s |
| `GetNews(place="india")` | India briefing from official RSS | 2.12 s |
| `ResearchTopic(query="photosynthesis")` | Wikipedia summary + source | 0.39 s |
| `ListVoices` | eric, jenny, neerja, ryan, sonia, swara | <0.01 s |
| `SendWhatsApp` (fake opener) | `whatsapp://send?phone=919876543210&text=running%20late` then Enter | <0.01 s |
| `WakeGate` | Name-only arms; follow-ups stay accepted for the session (`hold_s=0`); a positive hold still expires | <0.01 s |
| `good morning` / `research … and note it` | Workflows match local_time+weather / research+create_note | <0.01 s |
| MediaPipe `PinchSession.try_create` | Ready | load once |
| `describe_scene` on a synthetic JPEG via `moondream` | Spoken description of the test image | 0.69 s warm |
| `describe_scene` one-shot on the real camera | Spoken scene; camera released after the frame | ~2 s warm |
| Camera after describe / `stop` | Off | 0.00 s |

`moondream` was pulled (`ollama pull moondream`, ~1.7 GB). The first call can take up to
the 90 s tool timeout while Ollama loads the weights; later calls stay under a second
when the model is warm. `search for latest news` and `search for weather in delhi` still
open Google.

### Resource budget (this machine)

| Path | Typical | Notes |
|---|---|---|
| Phrase route | <1 ms | No model |
| Weather (Open-Meteo) | ~1 s | Catalog hit + one HTTP |
| News (official RSS) | ~2 s | Several feeds |
| Wikipedia research | ~0.4 s | REST summary |
| MediaPipe Hands | CPU XNNPACK | Overlay on the panel, no second window |
| `moondream` describe | ~0.7 s warm / up to 90 s cold | Local Ollama only |
| Camera | Off until Cam / `camera on` / one-shot describe | Released on stop |

WhatsApp sends in the desktop app with no confirm. Image generation and a phone-camera stream stay deferred.

## Phase 8 — 2026-10-24

UI polish (mic visualiser, skip link, Alt+M / Alt+C, wake hint), process profile, and
five start/stop cycles with no leftover worker threads.

### Automated

| Command | Result |
|---|---|
| `python -m pytest` | **passed** (see suite; `tests/test_phase8.py` is the new module) |
| `python -m ruff check ultron tests` | All checks passed after format |
| `python -m mypy` | Success: no issues found in 86 source files |
| `python -m ultron --profile` | `rss 36.3 MiB, cpu 0.0%, 4 threads, workers: none; gpu NVIDIA GeForce RTX 5060 Laptop GPU, 4005, 8151` |
| `python -m ultron --check` | All required checks passed; new `process` line `rss 106.2 MiB, cpu 0.0%, 30 threads, workers: none` |

`tests/test_phase8.py` starts camera + gestures + assistant, stops, and repeats five
times. After each cycle the camera is off and no extra Ultron worker threads remain.

### Resource snapshot (this machine, idle `--check`)

| Item | Value |
|---|---|
| Process RSS | 106 MiB |
| CPU (short sample) | ~0% idle |
| Threads | 30 (process; workers none) |
| GPU | RTX 5060 Laptop, ~4.0 / 8.2 GiB in use (Ollama + desktop) |

Stop still logs leftover workers and exits 1 if a service overruns its timeout.

## Phase 9 — 2026-10-24

Packaging: `scripts/setup.ps1`, `--validate`, `--verify`, extras line on `--check`,
`docs/PACKAGING.md`, MIT `LICENSE`.

### Automated

| Command | Result |
|---|---|
| `python -m ultron --verify` | **ruff / format / pytest / mypy all OK** — **385 passed**, 1 skipped in 14.32 s; mypy 88 files |
| `python -m ultron --validate` | Exit 0. `wake_word=on auto_listen=on`, extras all `yes`, `warnings none`. No API key or phone numbers in the report |
| `python -m ultron --check` | All required checks passed; new `extras` line `voice=yes tools=yes llm=yes rag=yes vision=yes` |
| `scripts/setup.ps1 -DryRun` | Prints project path, Python 3.11, extras, Playwright Chromium; installs nothing |
| `tests/test_phase9.py` | example `config.toml` loads; ship files present; secrets redacted; verify runner injected |

`tests/test_phase9.py` also covers: wake-without-auto-listen warning, verify timeout,
format failure marking, `project_root` discovery.

### Live (panel serve, 2026-10-24)

| Step | Result |
|---|---|
| `python -m ultron --no-window --port 8799` | Panel served at `http://127.0.0.1:8799/index.html` |
| `GET /index.html` | HTTP 200; page contains ULTRON and the mic visualiser |
| Process stopped | Port 8799 released |

A full `scripts/setup.ps1` (re-creating `.venv` and re-downloading wheels) was not
re-run on this already-installed tree; the dry-run plus `--check` / `--verify` /
`--no-window` is what was executed.

## Deep research (Sheryians video) — 2026-10-24

Native four-stage pipeline (`deep_research`): Wikipedia + official RSS, then local
Ollama writer and critic. No LangChain / Tavily / HTML scrape.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_research_pipeline.py tests/test_router.py …` | **passed** (allowlist, empty search, missing model, note-it workflow, phrases) |
| `python -m pytest` | **passed** (full suite after the new module) |
| `python -m mypy ultron/research …` | Success |

`research photosynthesis` still routes to `research_topic`. `deep research fusion energy`
and `deep research … and note it` route to `deep_research`.

### Live (in-process, Wikipedia + `qwen3.5:4b`, RSS off)

| Step | Result |
|---|---|
| Search / read | `https://en.wikipedia.org/wiki/Photosynthesis` |
| Writer | 30.5 s, structured report |
| Critic | 21.6 s, `Score: 4/10` (local 4B, expected to be strict) |
| Total | 52.8 s |
| Spoken | briefing + critic score + “The full report is on the panel.” |

A first attempt with the default 45 s LLM timeout failed on the writer. Writer/critic
calls now use at least 60 s; the tool deadline is 180 s (one extra planner call for
analysts). Cold Ollama can still miss that window. Tavily and open-web scrape were not
used.

## Multi-analyst research (AI Career Lab `fPQ-XjVr26E`) — 2026-10-24

Native personas on `deep_research`. No LangGraph, LangChain, Studio, OpenAI, or Tavily.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_research_pipeline.py tests/test_router.py tests/test_config.py` | **196 passed** (labeled/JSON personas, fallback pad, planner skip at 1, planner error fallback, `with {n} analysts`, note-it strip, no LangGraph import, config default 2) |
| `python -m pytest` | **487 passed**, 1 skipped (488 collected) |
| `python -m ruff check` on changed modules | All checks passed |
| `python -m mypy ultron` | Success, 98 source files |

`research photosynthesis` still routes to `research_topic`. `deep research fusion energy
with 2 analysts` sets `max_analysts=2`.

### Manual (not run in this pass)

| Step | Needs |
|---|---|
| Typed `deep research photosynthesis` | Running Ultron, Ollama, network |
| Report card shows Analysts + critic | Same run |
| `deep research photosynthesis with 1 analyst` | Faster; no planner call |
| Ollama stopped | Spoken language-model error; no invented report |

## LangGraph Studio + LangSmith (`fPQ-XjVr26E` follow-up) — 2026-10-24

Optional `.[graph]` extra. Same Wikipedia/RSS/Ollama stages. Studio is a developer view.
LangSmith is off without a key.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_research_graph.py` | **8 passed** (graph == linear report, search fail skips writer, Studio compile, tool path, state round-trip, `langgraph.json`, LangSmith opt-in, linear fallback) |
| `pytest tests/test_research_pipeline.py tests/test_phase9.py` | **passed** (linear modules still have no `from langgraph`, extras include `graph`, `langgraph.json` is a ship file) |
| `python -m pytest` | **495 passed**, 1 skipped |
| `python -m ruff check` on changed modules | All checks passed |
| `python -m mypy ultron` | Success, 101 source files |

### Manual (not run in this pass)

| Step | Needs |
|---|---|
| `python -m ultron --research-studio` | `.[graph]`, `LANGSMITH_API_KEY`, browser |
| Typed `deep research photosynthesis` with `research.langsmith = true` | Key + LangSmith project `ultron-research` |
| `research.langsmith = false` | No traces even if a key exists |

## TripMate travel planner (DSwithBappy `BM39OouLNsM`) — 2026-10-24

Reopened to native **C+** (D-032): `plan_trip` on the Eel panel. Flights and hotels
come from OpenStreetMap (no key). No FastAPI, MCP, Groq, or Postgres. Tavily /
AviationStack stay optional extras.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_travel.py tests/test_router.py tests/test_config.py` | **passed** (OSM flight route + hotel names, supervisor, optional official APIs) |
| `python -m pytest` | **519 passed**, 1 skipped (before the `LZAGlCqmhZQ` vendor) |

## TripMate MCP web app (`LZAGlCqmhZQ`) — 2026-10-24

Approach **A** (D-033): vendored instructor FastAPI app. Native `plan_trip` unchanged.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_tripmate_vendor.py tests/test_phase9.py tests/test_travel.py` | **passed** |
| `python -m pytest` | **525 passed**, 1 skipped (before the agent catalog) |

## Logical agent catalog — 2026-10-25

Foundation only (D-034). Removed later the same day (D-036).

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_agents.py tests/test_router.py tests/test_memory.py tests/test_config.py` | **passed** |
| `python -m pytest` | **536 passed**, 1 skipped |

## Coding agent — 2026-10-25

Allowlisted `code_assist` (D-035). No unrestricted shell.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_coding.py tests/test_router.py tests/test_config.py` | **passed** (catalog later removed) |
| `python -m pytest` | **551 passed**, 1 skipped |
| `python -m mypy ultron` | Success, 117 source files |

### Manual (needs keys; not run in this pass)

| Step | Needs |
|---|---|
| `pip install -e ".[tripmate]"` | Groq, Postgres, Tavily, AviationStack, OpenWeather, `uvx` |
| `python -m ultron --tripmate` | Browser at http://127.0.0.1:8000/ |

## Meeting / video notes (Sheryians video `xlYJhtL0qbQ`) — 2026-10-24

Native `analyze_media` + `ask_meeting`. No LangChain, Streamlit, Chroma, or Mistral.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_media_intel.py` | **16 passed** (allowlist, missing file, empty transcript, missing model, note save, hinglish without key, workflow, ask_meeting, no tutorial imports) |
| `pytest tests/test_router.py` | **passed** including `analyze this video https://youtu.be/…`, `search youtube for lofi beats` still `search_web`, URL case preserved |
| `python -m pytest` | **444 passed**, 1 skipped in 11.35 s |
| `python -m mypy ultron` | Success, 95 source files |
| `ruff check` on new modules | All checks passed |

FFmpeg is on PATH on this machine. `yt-dlp==2026.10.21` was installed into this venv
via `uv pip install -e ".[media]"` after the tests above.

Speed-up (same day): YouTube captions first, 10-minute audio cap, one notes call,
`transcribe_long` (beam 1, no language detect). Extra unit tests for captions skip,
VTT flatten, and a single `complete()` call.

### Manual (not run in this pass)

| Step | Needs |
|---|---|
| `analyze this video https://youtu.be/<id>` | Network, `.[media]`, FFmpeg, loaded Whisper, Ollama |
| `analyze this file <local.mp4>` | FFmpeg, Whisper, Ollama |
| Spoken briefing + Report card + `what did they decide` | A completed analyze |
| Hide FFmpeg and confirm the spoken missing-binary message | Your PATH |
| Confirm the mic still works after a long file | Live panel |

A live YouTube download was **not** executed here. English path stays local. Hinglish
Sarvam was not called (no key in tests).

## Daily water intake (Euron video `pEiq3sI8dYQ`) — 2026-10-24

Native `log_water` / `water_status`. No FastAPI, Streamlit, LangChain, or extra OpenAI key.

### Automated

| Command | Result |
|---|---|
| `pytest tests/test_water.py` | **14 passed** (units, day bounds, store sum/clear, two logs, glass/liter, status read-only, invalid/over-limit, LLM polish + fallback, llm_feedback off, factory on/off, env goal, Data-card wipe, no tutorial imports) |
| `pytest tests/test_router.py` | **passed** including `I drank 250 ml`, `I drunk 250ml`, glasses/litres, Hinglish, `water status`, and `remind me to drink water in 30 minutes` still `create_reminder` |
| `pytest tests/test_memory.py tests/test_config.py tests/test_phase9.py` | **passed** (migration ids `[1, 2, 3]`, `[water]` defaults) |
| `python -m pytest` | **474 passed**, 1 skipped in 11.52 s |
| `python -m mypy ultron` | Success, 97 source files |
| `ruff check` on new modules | All checks passed |

No new third-party packages. FastAPI / Streamlit / LangChain / pandas do not appear in `ultron/`.

### Live (same machine, 2026-10-24 20:57–20:59)

Ultron was already running with the first water build. Spoken results:

| Heard | What happened |
|---|---|
| `i drag 150 ml of water` | Logged **150 ml**. STT said “drag”; fuzzy mapped it to an ml phrase. Row is in `%LOCALAPPDATA%\Ultron_2.0\ultron.db`. |
| `i drank 350 ml of water` (20:58:42) | Ignored: wake hold had expired (~23 s after the previous turn). |
| `i drank 350ml of water` | **Failed.** Fuzzy matched `i drank {n} liter of water` (0.90). 350 L is above `max_ml_per_log`, so nothing was inserted. |

Fix after that run: exact phrase `i drank {n} ml of water`, Whisper `i drag` → `i drank` when the line is about water, and a fuzzy guard so `ml` cannot become litres. Restart Ultron to load it. The 150 ml row is still the only intake in the live database.

## Sovereign proof — 2026-11-02

No new tool or service. `tests/test_sovereign_proof.py` locks the command map,
the shutdown confirm gate, the delegation allowlist, private window titles, and
secret redaction. `open folder` is still refused by the app list. `open nykaa`
still opens as a website.

### Automated

| Command | Result |
|---|---|
| `python -m pytest tests/test_sovereign_proof.py` | **22 passed** |
| `python -m pytest` | **628 passed**, 1 skipped, 14.88 s |
| `ruff check tests/test_sovereign_proof.py` | All checks passed |

### Manual (not run in this pass)

| Step | Needs |
|---|---|
| Speak `I drank 250 ml` | Microphone, running assistant |
| Typed `I drank 250 ml` with wake-word on | Live panel |
| `water status` after two logs | Same day, local timezone |
| Ollama stopped, then log again | Rule sentence, row still stored |
| `remind me to drink water in 1 minute` | Existing scheduler toast |
