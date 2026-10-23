# ULTRON 2.0 — Testing

Only results that were actually executed are recorded here, with the command and date.

## How to run

```powershell
.\.venv\Scripts\python.exe -m pytest          # unit tests (no mic, camera, window or keys)
.\.venv\Scripts\python.exe -m ruff check .    # lint
.\.venv\Scripts\python.exe -m ruff format --check ultron tests
.\.venv\Scripts\python.exe -m mypy            # types
.\.venv\Scripts\python.exe -m ultron --check  # machine diagnostics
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
