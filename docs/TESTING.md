# ULTRON 2.0 — Testing

Only results that were actually executed are recorded here, with the command and date.

## How to run

```powershell
.\.venv\Scripts\python.exe -m pytest          # unit tests (no mic, camera, window or keys)
.\.venv\Scripts\python.exe -m ruff check .    # lint
.\.venv\Scripts\python.exe -m ruff format --check ultron tests
.\.venv\Scripts\python.exe -m mypy            # types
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
