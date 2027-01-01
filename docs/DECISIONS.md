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

## D-004 Canvas 2D geodesic orb, no Three.js

Chosen: Canvas 2D icosphere plexus (162 vertices, triangle edges) plus a dust nebula for
idle, matching TecTimmy's [JARVIS 2.0 short](https://youtu.be/xKlcRGy8JsQ) (REFERENCE_ANALYSIS
§8). Considered: vendoring `three.module.js`. Reason: the look is a geodesic mesh and a
glow, both doable in 2D with additive blending; zero dependencies; works offline. Speaking
zooms into the mesh the way the reference camera does. Three.js can return in Phase 8 if
WebGL effects are wanted.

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

## D-011 faster-whisper `small`, GPU first, CPU int8 fallback (Phase 2)

Chosen: `faster-whisper` with `device = "auto"` meaning try `cuda/float16`, then
`cpu/int8`; model files cached in `<data_dir>\models`. Considered: Windows Speech
Recognition (online, English-centric), Vosk (weaker Hindi), whisper.cpp bindings.
Reason: measured on this machine — 1.3 s load and 0.3–1.0 s per utterance on the RTX 5060;
the CPU path still answers in ~3 s, so the assistant works without a GPU driver.
`small` is the default because Hindi needs more than `base`; `medium` is one config line
away if Hindi quality matters more than latency.

## D-012 Energy gate + Whisper's own no-speech score, not a custom VAD

Chosen: a cheap RMS gate (`Segmenter`) decides *when* an utterance ends, faster-whisper's
bundled Silero VAD trims non-speech inside it, and segments with
`no_speech_prob > stt.max_no_speech_prob` are discarded. Considered: running Silero/WebRTC
VAD ourselves in the audio callback. Reason: the gate is deliberately permissive (false
triggers cost one GPU call, ~0.3 s) and the discriminating signal comes from the model that
is running anyway. Thresholds were set from measured segments (`TESTING.md`), not guessed.

## D-013 Half-duplex voice: the mic is muted while ULTRON speaks

Chosen: `Microphone` drops frames while the state is THINKING/SPEAKING/STOPPING. Considered:
acoustic echo cancellation, barge-in. Reason: no AEC in the stack (and the laptop DSP already
suppresses its own output), so self-hearing would be the main source of phantom commands.
Barge-in can come later with a wake word (Phase 8).

## D-014 Edge neural voice online, Windows SAPI offline, both played through sounddevice

Chosen: `tts.provider = "auto"` = `edge-tts` when online, `pyttsx3`/SAPI otherwise, with
a `ProviderError` fallback between them; audio decoded by `miniaudio` and played by
`sounddevice` so the same `SpeechLevel` envelope drives the orb for both. Considered:
Piper/Kokoro (local neural, extra model downloads; candidates for Phase 8), `pyttsx3`
speaking directly (no level data, blocks the COM thread). Reason: good voice quality
online, always-works voice offline, one playback path to cancel on Stop.

## D-015 Debug audio capture is opt-in and local

`voice.save_segments` writes detected utterances to `<data_dir>\debug_audio`. Off by
default, never uploaded, documented in the user guide. It exists because the two Phase 2
bugs above were only diagnosable from the actual captured audio.

## D-016 Language detection is restricted to the configured languages

Chosen: run Whisper's language detector, then pick the best of `assistant.languages`
(default `["en", "hi"]`) and transcribe with that language forced. Considered: free
detection (returned Portuguese for an English remark in the room), always forcing one
language (breaks Hindi/English switching). Reason: the user has said which languages to
expect; outside that set, any answer is wrong by definition. Cost: one extra encoder pass
(~30 ms on the GPU).

## D-017 Commands are a phrase table with a guarded fuzzy pass; the LLM waits for Phase 4

Chosen: `router.route()` matches normalized text against the phrase table (exact phrases
before slotted ones, longer before shorter), then falls back to `difflib` similarity
≥ 0.75 against slot-free phrases for inputs of at least ten characters and two words.
Devanagari is transliterated on both sides so Whisper's Hindi output meets the Hinglish
table. Power actions are excluded from the fuzzy pass. Considered: exact matching only
(the first Phase 3 build) — live testing showed Whisper `small` turning "naya tab kholo"
into "Naya Ta Kulu" and "नाया ताब खोलूम", both rejected; sending everything to the model —
that is Phase 4, and a miss must never act. Measured ratios: real mishearings 0.77–0.97,
confusables such as "volume down" vs "volume up" 0.70.

## D-018 Consequential tools default to no

Chosen: shutdown, restart and sleep go through `ConfirmationGate`: the panel shows a
dialog with Cancel focused; Cancel, Escape, the backdrop, a 20 s timeout, or Stop all
mean the tool does not run, and the attempt is audited as `skipped`. A confirmed shutdown
is delayed 30 s so "cancel shutdown" works. Considered: a spoken "yes" — a second
sentence is too easy to misrecognise. Lock and abort need no confirmation.

## D-019 Apps and sites are allowlists merged from code and config

Chosen: `BUILTIN_APPS` / `BUILTIN_SITES` in `config.py`, with `[apps]` / `[sites]` from
`config.toml` layered on top; an empty value removes a built-in. The router resolves a
spoken name to a site first, then an app; a near-miss ("crome", "notpad") is mapped to the
closest known name at ratio ≥ 0.8; anything else reaches `open_application`, which refuses
it out loud. Only the allowlist value is launched, after a check for shell metacharacters.

## D-020 One browser thread per run, relaunched when its window is closed

Chosen: `BrowserSession` owns a Playwright persistent context on a dedicated thread,
started on the first browser command. A failed launch answers that command with the
install hint and frees the slot so the next command retries; a context that the user has
closed is relaunched and the command retried once. Considered: launching per command
(2–3 s each) and a shared browser with the Eel panel (different lifetimes). Verified live
in `TESTING.md`.

## D-021 The model answers questions; it never runs a tool itself

Chosen: unmatched text goes to `Orchestrator.ask()`. The model may propose a registered
tool; the assistant validates arguments and uses the same confirmation gate as a spoken
command. Routed phrases never call the provider. Default is local Ollama `qwen3.5:4b`
(the model the user pulled after dropping `qwen3:4b`) with `think=off` (the think field
is omitted; sending `false` can break Qwen tool calls). `gemma3:1b` remains the smaller
fallback via `llm.model`. Cloud is opt-in and needs `ULTRON_LLM__API_KEY`. Connection
failures retry once; a timeout or a dead host becomes a spoken offline reply. Stop sets
a cancel event so a 45 s HTTP call does not block shutdown. Considered: keeping
`gemma3:1b` as default (faster, no tools) and treating code fences as executable
(forbidden).

## D-022 One SQLite file, one scheduler thread (Phase 5)

Chosen: a single `ultron.db` under the data dir, opened by `Database` which applies
numbered SQL migrations once. `Store` is the only writer for preferences, conversations,
notes, tasks and reminders. `AuditLog` shares the same file. The scheduler is one thread
that `Event.wait`s until the next `fire_at` (or an hour if nothing is pending) and is
`kick()`ed after an insert so a new reminder is not delayed. Fire publishes `SpeakRequest`
plus a toast and an activity line; the row stays with `fired_at` set. Considered:
APScheduler, a JSON file per reminder, and a second SQLite for audit. Reason: one file is
easy to inspect and delete from the Data card; a second process or cron would outlive Stop.

## D-023 Local hash embeddings in the same SQLite file (Phase 6)

Chosen: extract PDF/DOCX/TXT/MD, chunk with the source page, embed with signed token
hashing (256-d, blake2b, no download), store float32 blobs next to memory, retrieve by
cosine plus a content-word overlap gate. The spoken answer is the passage plus
`(filename, page N)`. No evidence → that sentence, not a guess. World questions that miss
the index still go to the language model. Considered: sqlite-vec, Chroma, and MiniLM as
the default (extra VRAM/download). MiniLM remains `rag.embedder = "minilm"` when
`sentence-transformers` is installed. Reason: one file, tests never hit the network, and
the overlap gate stops "president of mars" from citing the reactor manual.

## D-024 Official APIs and a confirm-gated compose URL (Phase 7)

Chosen: Open-Meteo for weather (no key), Wikipedia REST + opensearch for research,
official publisher RSS for India and world headlines (BBC, The Hindu, NDTV,
Indian Express, Times of India, Hindustan Times, India Today, Economic Times,
Zee News, Aaj Tak, India TV, LiveMint, Al Jazeera, The Guardian, NPR, France 24,
Deutsche Welle, ABC News), the WhatsApp Desktop `whatsapp://send` URI after the same confirmation gate as
shutdown (then Enter in that window), a
phrase wake gate (off by default), and OpenCV capture that stays released until asked.
Considered: scraped weather or news sites, WhatsApp Web click-automation, and
OpenWakeWord. Reason: Web WhatsApp is not used; the desktop app is the user's own
client. Image generation and a phone camera stream stay deferred. `search for weather
in delhi` remains a Google search so the existing phrase does not change meaning.

## D-025 Ship the venv, not a frozen exe (Phase 9)

Chosen: `scripts/setup.ps1` + `python -m ultron --verify` / `--validate` as the
install and release gate. A MIT `LICENSE`, `docs/PACKAGING.md` (PyInstaller notes,
checklist, known limitations), and an `all` extra in `pyproject.toml`. Considered:
PyInstaller onefile, a signed Inno/MSIX installer, and a GitHub Actions GPU image.
Reason: faster-whisper CUDA wheels, Playwright Chromium, Eel panel files, and a
separate Ollama process do not fold into one unsigned exe that Windows will trust.
The acceptance criterion is "fresh clone + README steps launch the app", which the
setup script is written to match. Revisit if someone takes on code-signing and a
private model cache.

## D-026 Deep research without LangChain (2026-10-24)

Chosen: a linear `deep_research` tool that copies the Sheryians four *roles* (search,
read, write, critic) using Wikipedia REST, official news RSS, and the existing Ollama
provider. Considered: vendoring LangChain + Tavily + BeautifulSoup + Streamlit from
the official tutorial repo. Reason: D-024 forbids unofficial scrapes; D-003 keeps one
Eel panel; the pipeline is not a graph. `research {query}` stays the fast Wikipedia
briefing. Notes are saved only when the user says `and note it`. Tavily is unwired
until a key is wanted.

## D-027 Meeting notes without LangChain (2026-10-24)

Chosen: a linear `analyze_media` tool that copies the Sheryians video-assistant *roles*
(audio → transcript → title/summary → action items/decisions/questions → RAG chat)
using allowlisted `yt-dlp` + FFmpeg, the existing faster-whisper model, Ollama
`complete()`, SQLite `DocumentIndex`, and the Report card. Follow-ups are `ask_meeting`.
Considered: vendoring LangChain + Streamlit + Chroma + Mistral + openai-whisper from
[AkarshVyas/AI-Video-Assistant-](https://github.com/AkarshVyas/AI-Video-Assistant-).
Reason: D-003 keeps one Eel panel; D-026 already rejected LangChain; a second Whisper
on 8 GB VRAM is unsafe. Notes and tasks are saved only on `and note it`. Sarvam
Hinglish is off until `SARVAM_API_KEY` is set (that path uploads audio). YouTube
hosts only; no playlists. Design record: `docs/VIDEO_INTEGRATION_ANALYSIS.md`.

## D-028 Water intake without LangChain (2026-10-24)

Chosen: native `log_water` / `water_status` tools on the existing SQLite file, with a
rule-based daily status and optional Ollama `complete()` polish. Considered: vendoring
the Euron tutorial’s FastAPI + LangChain GPT-4 + Streamlit stack
([pEiq3sI8dYQ](https://youtu.be/pEiq3sI8dYQ)). Reason: D-003 keeps one Eel panel;
D-022 keeps one database; D-026 / D-027 already rejected LangChain. Today’s **sum** is
what the spoken analysis uses, not the last sip. `[water] enabled = false` omits the
tools. No new API key. Design record: `docs/WATER_INTEGRATION_PLAN.md` and `docs/VIDEO_WATER_ANALYSIS.md`.

## D-029 Analyst personas without LangGraph (2026-10-24)

Chosen: add a native `analysts` stage to the existing `deep_research` pipeline (one
`complete()` for personas, then the existing writer and critic). Considered: vendoring
LangGraph + LangChain + OpenAI + Tavily + LangGraph Studio from
[fPQ-XjVr26E](https://youtu.be/fPQ-XjVr26E). Reason: D-003 keeps one Eel panel; D-026
already rejected LangChain; D-007 forbids a new required secret; a local 4B model cannot
cheaply host parallel interview subgraphs. Wikipedia REST + official RSS stay the only
sources. `research.max_analysts = 1` skips personas. Tavily stays unwired. Design record:
`docs/LANGGRAPH_INTEGRATION_PLAN.md` and `docs/VIDEO_LANGGRAPH_ANALYSIS.md`.

## D-030 Optional LangGraph Studio and LangSmith (2026-10-24)

Chosen: optional `.[graph]` extra that wraps the existing research *stages* in a
LangGraph `StateGraph`, plus opt-in LangSmith tracing. The Eel panel stays the user UI;
`python -m ultron --research-studio` starts LangGraph Studio on `langgraph.json`.
Considered: replacing `deep_research` with the tutorial’s OpenAI + Tavily + Studio-only
app. Reason: the user asked for Studio and LangSmith in this project; D-003 still forbids
a second assistant; D-007 still forbids a required cloud key. Linear fallback remains if
the extra is missing. `research.langsmith` defaults to false. Tavily and required OpenAI
stay out. Decision updates D-029’s “no LangGraph in the tree” to “LangGraph only behind
`.[graph]`”.

## D-031 No TripMate / MCP travel port (2026-10-24)

Chosen: document only. Do not add FastAPI TripMate, MCP servers, Groq, Tavily,
AviationStack, or Postgres from
[BM39OouLNsM](https://youtu.be/BM39OouLNsM). Considered: vendoring the instructor
repo (A), a LangGraph travel graph (B), or a native `plan_trip` briefing (C+).
Reason: D-003 keeps one Eel panel; D-007 forbids a new required secret; D-022 is
SQLite; D-024 prefers official no-key APIs; D-026 already rejected LangChain feature
ports. Ultron already covers the reusable ideas (phrase router, `ConfirmationGate`,
`get_weather`). Design record: `docs/INTEGRATION_PLAN.md` and `docs/VIDEO_ANALYSIS.md`.

## D-032 Native trip briefing after C was reopened (2026-10-24)

Chosen: native `plan_trip` on the Eel panel (guard → supervisor → weather /
OpenStreetMap airports and hotels → optional AviationStack + Tavily → itinerary
draft → confirm). Considered: FastAPI +
MCP + Groq + Postgres from [BM39OouLNsM](https://youtu.be/BM39OouLNsM). Reason: the
user asked for the missing behaviours; D-003 / D-007 / D-022 still forbid a second
app and required cloud keys. No MCP process. No bookings. Keys stay optional.
Design record: `docs/VIDEO_TRIPMATE_HITL_ANALYSIS.md` and
`docs/TRIPMATE_HITL_INTEGRATION_PLAN.md`. Updates D-031.

## D-033 Vendored TripMate MCP app as an optional second process (2026-10-24)

Chosen: approach **A** for [LZAGlCqmhZQ](https://youtu.be/LZAGlCqmhZQ). Vendor
[entbappy/TripMate-AI-Using-MCP](https://github.com/entbappy/TripMate-AI-Using-MCP)
under `vendor/tripmate` and launch it with `python -m ultron --tripmate` after
`.[tripmate]` and the instructor keys. Considered: MCP inside `plan_trip` (B) or
document-only (C). Reason: the user chose A. Ultron's Eel panel and native
`plan_trip` stay the default (D-003, D-007). Groq, Postgres, OpenWeather, Tavily,
AviationStack, and `uvx` are required **only** for that second process. No bookings.
Design record: `docs/VIDEO_ANALYSIS.md` and `docs/INTEGRATION_PLAN.md`.

## D-034 Logical agent catalog over existing tools (2026-10-25)

Chosen: a typed `AgentSpec` catalog and `agent_tasks` log on the current phrase
router, tool registry, and `ConfirmationGate`. Only roles with real tools are
available. Considered: 54 LangGraph agent processes, FastAPI agent API, or
replacing the router with an LLM planner. Reason: the brief asked for a unified
foundation without overwriting a working desktop stack (D-003, D-017, D-018).
Permissions stay in the execution layer. Design record: `docs/AGENTS.md`.
Superseded by D-036 (catalog removed).

## D-035 Allowlisted coding agent (2026-10-25)

Chosen: a single `code_assist` tool (explain / review / draft / write / pytest)
with an allowlisted workspace. Writes stay in `<data_dir>/code`. Reads may use
the Ultron project root. Pytest is `sys.executable -m pytest` only. Write and
test are `Risk.CONSEQUENTIAL`. Considered: an unrestricted shell agent, or a
second FastAPI/MCP coding app. Reason: the user asked for a real coding agent
after D-034, without replacing the phrase router or opening the filesystem.
No DevOps / git / email / IoT roles. Updates `docs/AGENTS.md`.

## D-036 Remove the logical agent catalog (2026-10-25)

Chosen: delete `ultron/agents`, `list_agents`, and `AgentsSettings`. Keep the
real tools (research, travel, water, media, coding). The unused `agent_tasks`
migration stays so existing databases keep applying 004. Reason: the user asked
to remove the extra catalog roles they had added. Updates D-034.

## D-038 Three.js holographic head (2026-10-25)

Chosen: vendor Three.js r160 (ES modules) plus the Lee Perry-Smith head
(CC BY 3.0) and replace the Canvas 2D orb with a WebGL hologram on `#orb`.
Point cloud, feature-edge wireframe, fresnel overlay, neural filaments, and
the same `UltronOrb` hooks (`setState` / `setLevel` / `setMicLevel` /
`setGesture` / `setScale`). Updates D-004: the user asked for this look even
if the orb went away. No JS build step; files live under `ultron/ui/web/`.

## D-046 Proof without a new subsystem (2026-11-02)

Chosen: `tests/test_sovereign_proof.py` locks the command map, the shutdown
confirm gate, and the delegation allowlist. A private window title and a
secret-shaped token stay out of the database. `open folder` stays on the app
allowlist. `open nykaa` stays a website. No new service, model, or package.
Considered: a performance rewrite or a second test runner. Reason: Phase 8
asked to prove the existing boundaries still hold.

## D-045 Panel rows beside the hologram (2026-11-02)

Chosen: the existing side column gains a Now card: current workspace, undelivered
notices, the latest decisions, and an offer that is still waiting. The
Three.js hologram and its public calls stay as they are. A narrow window
keeps that card and hides the older side lists. Considered: a second canvas
or a new dashboard process. Reason: Phase 7 asked the panel to show the new
state without redrawing the face.

## D-044 Quiet hours on the existing microphone (2026-11-02)

Chosen: spoken commands for consult, memory, notices, and delegation already
travel through the one wake gate and the phrase router. Quiet hours, from
config or from `quiet hours from 10 pm to 7 am`, stop routine proactive
speech and leave the note in the queue. A direct question still gets a spoken
answer. Reminders and the battery warning are unchanged. Considered: a second
listener, Whisper.cpp, or holding every utterance. Reason: Phase 6 asked to
connect the new commands to the current voice pipeline, and proactive speech
has to respect a user-set quiet window.

## D-043 Confirmed delegation of an allowlisted step (2026-11-02)

Chosen: `delegate …` stores one offer (pytest, a file review, or a research
lookup). `go ahead` is confirm-gated and then runs that registered tool.
`decline that` drops it. Writes and sends are not offers. Considered: running
the step inside the offer, or an open-ended agent shell. Reason: Phase 5 asked
for a suggested fix that is applied only after the existing confirm gate, and
D-035 keeps code changes inside the coding tool.

## D-042 Rule-based notice queue (2026-11-02)

Chosen: `ProactiveWatch`, off by default, reads episode times already stored by
the workspace watcher. A long coding or reading stretch, or several task
switches in one window, queues one P3 note. Speech happens only when
`proactive.speak` is true and focus mode is off. Wording stays "possible
elevated workload". Considered: a sentiment model, keystroke timing, or an
always-on voice nudge. Reason: Phase 4 asked for interruption control without
a mood or health claim, and without another model on the GPU.

## D-041 One consult supervisor, not a role catalog (2026-11-02)

Chosen: `think about …` runs five typed notes (context, memory, coding,
research, communication) and stores one decision: summary, evidence,
confidence, action, priority. It never sends a message, edits a file, or
starts research. The phrase router still owns direct commands. Considered:
nine always-on LangGraph agents, or restoring the D-034 catalog. Reason:
Phase 3 asked for coordination on an explicit request, and D-036 removed the
catalog. LangGraph stays the optional research extra.

## D-040 Layered memory on the same SQLite file (2026-11-02)

Chosen: one current workspace row, work episodes rolled up from the watcher,
user facts, and named procedures. `remember` still saves a note. Facts and
procedures refuse secret-shaped text and the private-window word list.
Retrieval is a SQL search, not a second vector database. Considered: Chroma,
FAISS, or an LLM summary of the day. Reason: Phase 2 asked for memory kinds
without another store or another model on the 8 GB GPU.

## D-039 Opt-in foreground workspace log (2026-11-02)

Chosen: a `WorkspaceWatch` service, off by default, sampling the process name
and window title with the existing Windows helpers. A change is one SQLite row.
Chat, banking, password, and secret-shaped titles store `[private]` and no
project. No screenshot, no keystrokes, no model call, no speech. Considered:
pywin32, UI Automation, or always-on capture. Reason: Phase 1 of the sovereign
plan asked for workspace context inside the current supervisor, and the camera
stays off until the user enables it.

## D-037 Play YouTube and Spotify without unofficial APIs (2026-10-25)

Chosen: `play_media` takes `site` (`youtube` default, `spotify`). YouTube clicks
the first `/watch` result in Ultron's Chromium, then falls back to the official
search URL. Spotify opens `spotify:search:` (desktop app), then the official
open.spotify.com search. No Innertube scrape, no Spotify API key. `play pause`
stays `media_control`.
