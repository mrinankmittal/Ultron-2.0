# ULTRON 2.0 — User Guide

This guide grows with each phase. Sections marked *(coming)* describe planned behaviour
and are not available yet.

## Starting and stopping

| Action | How |
|---|---|
| Start | `.\.venv\Scripts\python.exe -m ultron` from the project folder |
| Start without a window | add `--no-window`, then open the printed URL in any browser |
| TripMate web app (optional) | `pip install -e ".[tripmate]"`, fill Groq/Postgres/Tavily/AviationStack/OpenWeather in `.env`, then `python -m ultron --tripmate` → http://127.0.0.1:8000/ . This is a **second app**. Everyday trips still use `plan a trip to Jaipur` in Ultron. |
| Diagnostics | `python -m ultron --check` |
| Settings report | `python -m ultron --validate` (no secrets; extras and warnings) |
| Lint + tests | `python -m ultron --verify` or `scripts/verify.ps1` |
| Profile | `python -m ultron --profile` (CPU, RAM, GPU, worker threads) |
| Stop | **Stop** button in the panel, close the window, or `Ctrl+C` in the console |

A short toast appears on start. With the wake word on, it says to say **Ultron**
(turn the toast off with `assistant.startup_toast = false`).

## The panel

- **Command frame** — left navigation (Home, Agents, Workspace, Memory,
  Automation, Analytics, Settings) and a right-hand glass dashboard. The
  dashboard clock, agent status, rings, and current context come from ULTRON.
  The center stays the live hologram.
- **Hologram** — a Three.js scan head (point cloud + wireframe) that tints with
  state. Speaking swells it with the voice; pinch/twist still scale and spin it.
  The state **badge** is blue / green / amber / violet / red. Clicking the head
  toggles the microphone. Green bars under it are the microphone visualiser.
- **Now** — beside the hologram: the current workspace, undelivered notices,
  recent decisions, and an offer that is still waiting. A narrow window keeps
  this card and hides the older side lists.
- **State badge** — the same state as text, for accessibility.
- **Connection** — "connected" means the page is talking to the Python process.
- **Mic** — turns listening on (green "Mic on") or off. Off at every start unless
  `voice.auto_listen = true`.
- **Cam** — turns the camera on (amber "Cam on") or off. Off at every start. A preview
  appears in the corner with a MediaPipe dashboard: magenta dots on thumb and index, a
  line between them (orange idle, green when pinched). Spread thumb and index to grow the
  orb; pinch them together to shrink it; twist that pair to spin the orb. A *quick* pinch
  and release toggles the microphone; holding the pinch only changes size. The orb follows
  the hand. Hold still,
  then flick sideways for volume (quiet, no spoken reply). Palm / fist also toggle the
  mic. Or say `start listening` / `stop listening`. **Stop** always releases the camera.
- **Transcript / Reply** — what you said (or typed) and what ULTRON answered.
- **Report** — the full deep-research write-up and critic notes, on the right of the
  orb. Ultron only *speaks* a short briefing; the card holds the rest. Hide closes it.
- **Activity** — every action ULTRON takes or skips, with a status dot. Speech events
  appear here too: `stt ready`, `mic listening on …`, `unsure, ignored: …`.
- **History** — your recent commands.
- **System** — version, UI mode, data folder, languages, speech engines, config file.
- **Text box** — type a command and press Enter. This always works, even without a
  microphone. `/` focuses it. **Alt+M** toggles the mic, **Alt+C** the camera.
  Tab moves between Confirm buttons; Escape cancels. A skip link jumps to the input.

## Talking to ULTRON

On this machine the microphone starts on and waits for **Ultron**. It does not greet
until you say the name. After that it speaks one of the startup lines (`Systems online…`)
and takes spoken commands for the rest of that run. You do not say the name again until
you start Ultron next time.

1. Say **Ultron** (or **hey Ultron**). Typed panel input never needs the name.
2. Speak a command; stop for about a second. ULTRON does not listen while it is speaking,
   so wait for the orb to turn green again.
3. Click **Mic** to stop listening. **Stop** always releases the microphone.

What you say is processed on this machine (faster-whisper). The reply voice uses
Microsoft's Edge neural voice when online and the Windows voice when offline; the text of
the reply is sent to Microsoft in the online case, nothing else. Short noises are ignored
("unsure, ignored" in the feed). Only the languages in `assistant.languages` (default
English and Hindi) are considered when deciding what you said; Hindi accuracy with the
default `small` model is limited, see Settings. If the microphone is unplugged or taken
over by another program, listening turns off with an error in the feed; click **Mic** to
try again.

## Commands

Type a command or say it with the microphone on. ULTRON matches it against a fixed list
of English and Hinglish phrases (Hindi script is understood too). Near-misses from speech
recognition such as "naya ta kulu" are accepted when they are clearly one of the phrases;
power commands are matched exactly only. When nothing matches, the question goes to the
local language model (Ollama). Commands from the list never reach the model.

| You say | What happens |
|---|---|
| `open chrome`, `notepad kholo`, `open the calculator` | Opens an app from the allowlist. A name that is not on it is refused out loud. |
| `open youtube`, `open nykaa`, `open nytimes.com`, `यूट्यूब खोलो` | Opens that site in your own browser. A saved site uses its address. Any other site name, domain, or https link opens too. Apps such as Notepad stay on the app list. |
| `search for weather in delhi`, `google cats` | Opens a Google search in your browser. |
| `search youtube for lofi`, `search flipkart for buds`, `search nykaa for shoes` | Opens that site's own search page when Ultron knows it. Any other site is searched on Google with `site:`. |
| `search ultron in chrome`, `search files in explorer`, `search store for notepad` | Searches inside that app (Chrome, Edge, File Explorer, Microsoft Store). |
| `list search sites` | Names every website and app Ultron can search. |
| `weather in delhi`, `temperature in kerala`, `pune ka tapman` | Speaks the current weather or temperature from Open-Meteo. Works for Indian states and cities, country names, and cities worldwide. Bare `whats the weather` uses `tools.home_place` if you set one. |
| `weather of all cities`, `saare shehron ka mausam` | Speaks the temperature in every catalogued Indian city (Mumbai, Delhi, Noida, …). |
| `world weather`, `weather around the world` | Speaks temperatures for major cities worldwide. |
| `latest news`, `what is the latest news for today in India?`, `aaj ki khabar` | Speaks live headlines. India is first; then other countries. Natural sentences work. |
| `news in japan`, `latest news around the world`, `news in delhi` | Country or India-city news from official RSS. Also USA, UK, France, Germany, Singapore, China, Nepal. |
| `ndtv news`, `times of india news`, `bbc news`, `aaj tak news` | Speaks headlines from that catalogued channel. |
| `list news channels`, `news from all channels` | Lists every integrated channel, or reads one headline from each. |
| `what time is it`, `what is the time for today`, `kitna baja hai` | Speaks the local time. |
| `research photosynthesis`, `look up photosynthesis` | A short Wikipedia briefing with the source URL. |
| `research photosynthesis and note it` | Same briefing, then saves it as a note. |
| `deep research fusion energy`, `full report on fusion energy` | A longer report: Wikipedia + official news RSS, two analyst viewpoints, a writer, and a critic (needs Ollama). The Report card opens as soon as search starts and shows the node graph (Search → Read → Analysts → Write → Critic → Finalize). Speaks a short briefing when the report is ready. |
| `deep research fusion energy with 3 analysts` | Same report with up to three viewpoints (`research.max_analysts` is the default when you omit the number). |
| `deep research fusion energy and note it` | Same report, then saves it as a note. |
| `explain this file ultron/tools/weather.py`, `review this file tests/test_coding.py` | Reads that project (or coding-workspace) file and speaks a short briefing. Full notes on the Report card. Needs Ollama. |
| `draft code for a fibonacci helper` | Speaks a draft. Does not write a file. |
| `write a file hello.py that adds two numbers` | Confirms, then writes only under `%LOCALAPPDATA%\Ultron_2.0\code`. Secrets and `.git` stay closed. |
| `run tests`, `run pytest`, `run tests for tests/test_coding.py` | Confirms, then runs `python -m pytest` on a tests folder or a `test_*.py` file. No free shell. |
| `plan a trip to jaipur`, `plan a 5 day trip to jaipur` | Trip briefing with **flight + hotel + day-by-day**. Indian metros use a local airport/hotel list so it stays quick; other cities use the map. Origin is `tools.home_place` (Delhi unless you change it). Advice only — nothing is booked. Travel graph on the Report card. |
| `plan a trip from delhi to jaipur`, `plan flights and hotels to goa` | Same plan; the first sets the origin city. |
| `plan flights to goa`, `plan hotels in jaipur` | Same tool, only that lane. |
| `plan a trip to jaipur and note it` | Same briefing, saved as a note. |
| `analyze this video https://youtu.be/…`, `summarize this youtube …` | Uses YouTube captions when they exist (fast). Otherwise transcribes the first 10 minutes. Speaks a short briefing; full notes open on the Report card. Needs FFmpeg; YouTube also needs `.[media]` (yt-dlp). |
| `analyze this file D:/meetings/standup.wav` | Same pipeline on a local audio or video file. |
| `analyze this video … and note it` | Same notes, then saves them and up to five action items as tasks. |
| `what did they decide`, `ask the meeting …` | Answers from the latest indexed meeting transcript. |
| `good morning`, `good afternoon`, `subah ho gai` | Local time, then weather for `tools.home_place` (Delhi unless you change it). |
| `send a message to mummy how are you doing` | Sends in the WhatsApp app to mummy (9891326111). Also: 9810765085, 9958184743. |
| `make a video call to mummy` | Opens mummy's WhatsApp chat and clicks **Video call**. |
| `make a voice call to mummy` | Same chat, then clicks **Voice call**. |
| `make a phone call to mummy` | Opens mummy's WhatsApp chat and clicks **Voice call** (the phone icon). |
| `video call mummy how are you doing` | Sends that message, then starts the video call. |
| `list voices`, `change voice to jenny` | Lists or switches catalogued Edge voices (eric, jenny, ryan, sonia, neerja, swara). |
| `camera on`, `camera off`, `what do you see`, `what is this` | Opens or releases the camera, or describes one frame (needs `.[vision]` and a pulled `vision.vlm_model`). Cam on also starts hand control of the orb. |
| `start listening`, `stop listening` | Turns the microphone on or off by voice. A quick pinch-release does the same. |
| Spread / pinch / twist thumb + index / flick | Grow, shrink, or spin the orb. Quick pinch-release toggles the mic. Flick for volume. |
| `play lofi beats`, `play despacito on youtube`, `arijit singh bajao` | Plays the first YouTube match in Ultron's browser. If that cannot start, it opens the YouTube search. |
| `play sanam re on spotify`, `play sanam re on the spotify app` | Plays the first matching song in the Spotify desktop app. It does not open the Spotify website. |
| `naya tab kholo`, `new tab` | Opens a tab in ULTRON's own browser window. |
| `go to https://example.com` | Opens that http(s) address in ULTRON's browser. |
| `read the page`, `page padho` | Reads the first part of that page back to you. |
| `volume up`, `awaaz kam karo`, `volume 40`, `mute` | System volume. |
| `brightness up`, `roshni kam karo`, `brightness 70` | Screen brightness. |
| `system status`, `battery status`, `battery kitni hai` | CPU, memory and battery. |
| `aage badhao`, `10 second aage badhao`, `15 seconds back` | Seeks the player in front (5 s per step). |
| `pause`, `next track`, `agla gaana` | Media keys, work from any window. |
| `lock screen` | Locks Windows. |
| `shutdown`, `computer band karo`, `restart`, `go to sleep` | Asks you in the panel first. |
| `cancel shutdown` | Aborts a shutdown or restart that is still counting down. |
| `remember that …`, `note down …`, `yaad rakh …` | Saves a note. |
| `keep in mind …` | Saves a fact. Passwords and secret-shaped text are refused. |
| `save procedure name: steps` | Saves a named way of doing something. |
| `what do you know about …` | Reads matching facts, procedures, and work episodes. |
| `what am I working on` | Reads the current workspace. Needs `context.enabled`. |
| `forget what you know about …` | Asks first, then deletes matching facts and procedures. |
| `think about …`, `help me decide …` | Reads memory and the current workspace, then recommends one next step. It does not search, edit files, or send messages. |
| `what did I miss`, `read my notices` | Reads queued break and task-switch notes. |
| `focus mode`, `resume notices` | Holds or resumes spoken notices. The queue is kept either way. |
| `quiet hours from 10 pm to 7 am`, `end quiet hours` | Queues routine spoken notices in that window. Asking still gets an answer. |
| `delegate …`, `offer a fix` | Offers a test run, a file review, or a lookup. Nothing runs yet. |
| `go ahead`, `approve that` | Asks in the panel, then runs the offered step. |
| `decline that` | Drops the offer. |
| `list my notes`, `mere notes` | Reads notes back. |
| `add a task …`, `kaam add karo …` | Adds an open task. |
| `list my tasks`, `done with …` | Lists or completes a matching task. |
| `I drank 250 ml`, `log 2 glasses of water`, `I drank 1 litre` | Logs that amount locally and speaks today’s total against `[water] goal_ml` (default 2000 ml). Glasses are 250 ml unless you change `water.glass_ml`. |
| `water status`, `how much water have I had`, `aaj kitna pani piya` | Speaks today’s total without writing a row. |
| `maine 2 glass pani piya` | Same log, Hinglish. |
| `remind me to drink water in 30 minutes` | Existing reminder. Not a new water tool. |
| `remind me to … in 8 seconds`, `remind me to … at 7:30 am` | Sets a reminder that survives a restart. |
| `wake me up at 7:30 am`, `remind me to wake up at 10.13 am` | Sets an alarm. Spoken times may use a colon or a dot (`10:13` or `10.13`). |
| `set an alarm at 7:30 am` | Same scheduler, spoken as an alarm. |
| `upload a document`, `index this file …` | Adds a PDF, Word `.docx`, text or markdown file to the index (chunked and embedded). |
| `index my documents` | Reads PDF, Word, text and markdown from the documents folder. |
| `search my documents for …`, `what do my documents say about …` | Answers from those files and cites file + page. |
| `list my documents` | Names the files currently indexed. |
| `list reminders`, `cancel reminder` | Lists pending reminders or cancels the next one. |

Shutdown, restart and sleep always show a **Confirm** dialog. Cancel, Escape, clicking
outside the card, or ignoring it for 20 seconds all mean no. A confirmed shutdown or
restart waits 30 seconds (`tools.power_delay_s`) so `cancel shutdown` can still stop it.

Seek arrows are only pressed when the front window looks like a player (YouTube, Spotify,
VLC and the other names in `tools.player_titles`); otherwise ULTRON says the player is
not in front. If you close ULTRON's browser window, the next browser command opens a new
one. Every tool run is written to the `audit` table in `%LOCALAPPDATA%\Ultron_2.0\ultron.db`
with the arguments (secret-looking values redacted) and the outcome.

A spoken warning and a toast fire once when the battery drops to
`tools.battery_alert_percent` (default 20) and again after it has recharged.

Volume, brightness, seeking and ULTRON's browser need the `tools` extra (see the
README). Without it those commands say exactly what is missing.

Ask a question in your own words (`what is the capital of France`, `tell me a joke`).
ULTRON answers in one or two short sentences. If Ollama is not running, it says it can
only run commands. The default `qwen3.5:4b` can also propose a registered tool (still
confirmed like a spoken command). Set `llm.model = "gemma3:1b"` for a smaller, faster
model that answers in text only.

Notes, tasks, reminders and the document index live in
`%LOCALAPPDATA%\Ultron_2.0\ultron.db`. Upload a PDF, Word (`.docx`), text or markdown file
from the **Data** card (Upload, or drop it on the card), or say `upload a document`.
Files are copied into `%LOCALAPPDATA%\Ultron_2.0\documents` (or `rag.documents_dir`),
split into passages and embedded. You can also drop files in that folder and say
`index my documents`. Then ask a specific question (a subject, a figure, a name): the matching
line from the file is spoken and cited with file and page. A search that matches nothing is
`No evidence found in your documents.` World questions still go to the language model.
The **Data** card can delete the documents table without touching notes. Secret-shaped
tokens (`sk-…`, `Bearer …`) are stripped before anything is written.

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
| `voice.auto_listen` | start with the microphone on | `false` (on this machine: `true`, so you can say Ultron) |
| `voice.input_device` | microphone index or name fragment (`--check` lists them) | Windows default |
| `voice.silence_ms` | pause that ends an utterance | `700` |
| `voice.listen_timeout_s` | turn the mic off after this much quiet (0 = never) | `0` |
| `voice.save_segments` | save captured utterances to `<data_dir>\debug_audio` | `false` |
| `voice.wake_word` | spoken turns wait for **Ultron** / hey Ultron; that wake speaks the startup greeting | `false` (on this machine: `true`) |
| `voice.wake_hold_s` | `0` keeps the session armed after the first name; a positive value expires it | `0` |
| `voice.quiet_start`, `voice.quiet_end` | queue routine spoken notices between these times. Both empty means off | empty |
| `stt.model` | `tiny`, `base`, `small`, `medium`, `large-v3` | `small` |
| `stt.device` | `auto` (GPU then CPU), `cuda`, `cpu` | `auto` |
| `stt.language` | force a language, e.g. `hi`; empty = detect | detect |
| `stt.max_no_speech_prob` | lower to reject more noise | `0.35` |
| `tts.provider` | `auto`, `edge`, `sapi`, `none` | `auto` |
| `tts.voice` / `tts.rate` | Edge voice name and speed | `en-US-EricNeural`, `+15%` |
| `logging.level` | `DEBUG` … `ERROR` | `INFO` |
| `tools.confirm_timeout_s` | how long the confirm dialog waits before the answer counts as no | `20` |
| `tools.power_delay_s` | delay before a confirmed shutdown or restart | `30` |
| `tools.battery_alert_percent` | warn at or below this charge | `20` |
| `tools.player_titles` | window-title fragments that count as a media player | youtube, spotify, vlc, … |
| `tools.home_place` | city for bare weather / `good morning`, and the default flight origin for `plan_trip` | `Delhi` |
| `vision.gestures` | open the camera at start so hand control is ready | `false` |
| `context.enabled` | record the front app when it changes. Private windows keep the app name only | `false` |
| `context.sample_s` | how often the front window is checked | `5` |
| `proactive.enabled` | queue a note after a long stretch or several task switches | `false` |
| `proactive.speak` | say those notes out loud. Focus mode holds them even when this is true | `false` |
| `vision.vlm_model` | local Ollama model for `what do you see` | `moondream` |
| `vision.device_index` | OpenCV camera index | `0` |
| `[apps]` | spoken name → Start-menu name, exe path or URL protocol; `""` removes a built-in | notepad, calculator, chrome, edge, explorer, paint, terminal, settings |
| `[sites]` | spoken name → https URL | youtube, google, github, gmail, wikipedia |
| `llm.provider` | `auto` / `ollama` (local), `cloud`, or `none` | `auto` |
| `llm.model` | Ollama model name | `qwen3.5:4b` (`gemma3:1b` is the smaller / faster option) |
| `llm.think` | `off`, `low`, `medium`, `high` | `off` |
| `llm.timeout_s` | how long one model call may take | `45` |
| `rag.documents_dir` | folder to index | `%LOCALAPPDATA%\Ultron_2.0\documents` |
| `rag.embedder` | `hash` (always on) or `minilm` (optional sentence-transformers) | `hash` |
| `research.max_sources` | Wikipedia + RSS hits kept for a deep report | `5` |
| `research.include_rss` | add official news headlines to deep research | `true` |
| `travel.enabled` | register `plan_trip` | `true` |
| `travel.max_days` | longest itinerary the tool will accept | `14` |
| `research.max_analysts` | default viewpoints in a deep report (`1` skips the extra model call) | `2` |
| `research.use_langgraph` | run deep research through LangGraph when `.[graph]` is installed | `true` |
| `research.langsmith` | send traces to LangSmith (needs a key; topics leave this machine) | `false` |
| `research.langsmith_project` | LangSmith project name | `ultron-research` |
| `media_intel.max_seconds` | audio cap when captions are missing | `600` (10 min) |
| `media_intel.prefer_captions` | use YouTube captions before downloading audio | `true` |
| `media_intel.chunk_s` | Whisper slice length for long files | `600` |
| `water.enabled` | register the hydration tools | `true` |
| `water.goal_ml` | daily target spoken with each log | `2000` |
| `water.glass_ml` | millilitres for a spoken “glass” | `250` |
| `water.max_ml_per_log` | refuse a single log above this | `3000` |
| `water.llm_feedback` | polish the status with the local model | `true` |

Hindi: with `small`, about half of the Hindi test commands came out as rough romanised
text. `stt.model = "medium"` (≈1.5 GB download, 1–2 s per utterance on this GPU instead
of under a second) got all six right in testing; `stt.language = "hi"` also helps when you
only speak Hindi. Numbers are in `docs/TESTING.md`.

## Safety controls

- ULTRON only acts through registered tools, each with validated arguments. Nothing it
  hears is executed as code or passed to a shell. App names are looked up in the
  allowlist and only the allowlist value is launched; the words you said never are.
- Shutdown, restart and sleep always ask in the panel first and default to no. Later
  consequential actions (deleting, sending, submitting, purchasing) will use the same gate.
- The microphone is off until you turn it on, the panel shows green while it is on, and
  **Stop** always releases it. Audio is never recorded to disk unless you set
  `voice.save_segments = true` yourself. The camera is off until you turn it on and
  **Stop** always releases it. WhatsApp sends in the desktop app and can start a video call.
- API keys are never written to logs or the database; logging redacts anything that looks
  like a key. YouTube notes download only `youtube.com` / `youtu.be` watch links (no
  playlists). English transcription stays on this machine. Hinglish (`analyze this
  hinglish video …`) uploads audio to Sarvam only when `SARVAM_API_KEY` is set.
  Deep-research LangSmith traces are off until you set `research.langsmith = true` and a
  `LANGSMITH_API_KEY`; then the topic and report leave this machine. LangGraph Studio
  (`python -m ultron --research-studio`) is a developer view of the same graph, not a
  second assistant.
- Your data lives in `%LOCALAPPDATA%\Ultron_2.0`. The Data card lists what is stored and
  can delete one table at a time, including water intake. Deleting the whole folder still
  removes everything. Water amounts are a personal wellness log, not medical advice.

## Where things are

| What | Where |
|---|---|
| Log file | `%LOCALAPPDATA%\Ultron_2.0\logs\ultron.log` |
| Database | `%LOCALAPPDATA%\Ultron_2.0\ultron.db` |
| Documents to index | `%LOCALAPPDATA%\Ultron_2.0\documents` |
| Coding workspace | `%LOCALAPPDATA%\Ultron_2.0\code` |
| Config | `config.toml` next to the project, or in the data folder |
| Secrets | `.env` (never committed) |
