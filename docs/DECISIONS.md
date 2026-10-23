# ULTRON 2.0 — Decisions

Important technical decisions, in the order they were made. Each entry says what was
chosen, what else was considered, and why. Revisit an entry rather than silently diverging.

## D-001 Rebuild instead of refactor (2026-10-23)

The previous codebase (a derivative of the NetHyTech Jarvis repo) was deleted at the
user's request. Its lessons are kept in `REFERENCE_ANALYSIS.md` §4; its code is not.
Reason: file-based IPC, hidden-browser speech recognition, unofficial APIs and a dozen
daemon threads with no shutdown path were structural, not local, problems.

## D-002 Python 3.11 in a uv-managed venv

Chosen: CPython 3.11 (`uv venv --python 3.11`), dependencies in `pyproject.toml`, lock in
`requirements-lock.txt`. Considered: the system 3.14 (used by the old code), pip +
`requirements.txt`. Reason: 3.11 is what the user asked for and what `faster-whisper` /
`ctranslate2` wheels target best; uv is installed and fast. Global site-packages are never
relied on.

## D-003 Eel for the desktop panel

Chosen: Eel serving `ultron/ui/web/` in a Chrome `--app` window, Edge as fallback,
`mode = "none"` for a plain browser. Considered: PyQt5 (reference used it), Tkinter,
Tauri/Electron, FastAPI + browser. Reason: Python-first with no JS build step, the
HTML/Canvas orb carries over, and the same page works headless for tests. Trade-off: Eel's
websocket layer is gevent-based and single-loop, so all pushes go through one greenlet
(`UIServer._pump`).

## D-004 Canvas 2D orb, no Three.js (for now)

Chosen: a ~150-line Canvas 2D particle sphere. Considered: vendoring `three.module.js`
(~1.2 MB) as the old orb did. Reason: zero dependencies, works offline, renders fine on
this GPU and on integrated graphics. The speaking-swell constants that were verified
visually in the old orb (scale 0.78–1.38, attack 22 / release 9) are preserved. Three.js can
return in Phase 8 if WebGL effects are wanted.

## D-005 Synchronous in-process event bus

Chosen: `EventBus.publish()` calls handlers on the publisher's thread; handlers must be
quick and hand work to their own queue. Considered: asyncio-only design, a thread-safe
queue per subscriber. Reason: simplest thing that keeps services decoupled; the rule
"handlers enqueue, never block" is enforced by review and by `Assistant` / `UIServer`
being the only consumers so far. Failures in a handler become `ErrorEvent`s, never
exceptions in the publisher.

## D-006 Supervisor with reverse-order stop and leak reports

Chosen: every service implements `start()` / `stop(timeout)`; the supervisor stops in
reverse and returns `StopReport`s. The process exit code is 1 if any service failed or
overran its timeout. Reason: the previous app leaked the mic, camera and threads on exit;
making a leak an exit-code failure keeps it visible.

## D-007 Configuration precedence

CLI overrides > `ULTRON_*` env (nested with `__`) > `.env` > `config.toml` (cwd, then data
dir) > defaults, implemented with pydantic-settings and a `TomlConfigSettingsSource`.
Secrets only ever come from env/.env. The real `config.toml` and `.env` are git-ignored;
`config.example.toml` and `.env.example` are committed.

## D-008 Data directory `%LOCALAPPDATA%\Ultron_2.0`

Logs, database and models live outside the repository. The folder name was set by the
user (`APP_DIR_NAME` in `ultron/config.py`); docs follow it.

## D-009 Shutdown semantics of the panel

Stop button → `ShutdownRequested` → page shown "stopping" and closes itself → `SystemExit`
raised from a gevent greenlet → `eel.start` returns → supervisor stops services. Closing the
window → Eel `close_callback` → one-second grace (a page refresh also drops to zero sockets)
→ same path. Verified manually in `TESTING.md`.

## D-010 Phase 1 assistant reply is explicit about missing capabilities

`Assistant.handle()` replies “Command handling arrives in Phase 3” instead of guessing.
Reason: engineering rule 12 (no placeholders disguised as features). The state machine,
threading and UI plumbing are what Phase 1 delivers.
