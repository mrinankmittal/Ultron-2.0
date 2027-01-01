# ULTRON 2.0 — Reference Analysis

Phase 0 deliverable. Last updated 2026-10-23.

This document records what is actually known about the reference project, how it was
learned, and how each confirmed reference feature maps to ULTRON 2.0. Anything marked
**Unverified** was not inspected and must not be treated as fact.

## 1. Evidence sources

| # | Source | How it was accessed | Confidence | Notes |
|---|--------|---------------------|------------|-------|
| S1 | YouTube playlist `PL1ZJkqyWjoCwJgnQKZf8jocRf1VjUIPxt` | Loaded in the IDE browser on 2026-10-23; video titles, IDs, durations and the playlist description were read from the page | High for titles/metadata | Title: *"Jarvis 2.0 : Build the Ultimate AI Assistant with Advanced Features \| Bring Jarvis to Life"*. Channel: **NetHyTech** (Anubhav Chaturvedi). 43 entries (one duplicate), ~392K views, uploaded ~2 years ago. |
| S2 | Video transcripts / spoken content | **Not inspected** | None | Transcripts were not fetched. Any claim about *how* a feature was built in a given video comes from S3, not from watching the video. |
| S3 | GitHub repo `AnubhavChaturvedi-GitHub/jarvis-ai-assistant` (homepage links to `youtube.com/@NetHyTech`) | Repo tree from the GitHub API; the files listed in §3 were read in full from `raw.githubusercontent.com` | High | GPL-3.0 licence. README says "Python 3.10+", "Google Chrome used by browser automation". |
| S4 | The previous ULTRON 2.0 codebase in this workspace (deleted on 2026-10-23 at the user's request) | Worked on extensively in this chat before deletion | High for behaviour, no files remain | Module names matched S3 one-to-one (`co_brain`, `Automation_Brain`, `Time_Operations/brain.py`, `throw_alert.py`, `Battery.py`, `DLG_Data.py`, `Alert.py`, `NetHyTech_STT`), so S4 is treated as a derivative of S3. |
| S5 | Web search | Used only to locate S3 | Low | A search summary suggested an unrelated repo (`JoelShine/Jarvis-v2.0`); that was **rejected** because it does not belong to the playlist author. |

### What this means
- The playlist author's own repository (S3) is the best available proxy for the source
  code shown in the videos. It is still a proxy: the repository may be ahead of or behind
  individual videos.
- Feature names below are taken from video titles (S1) and confirmed against code in S3
  wherever a file was read. Where only a title exists, the row says so.

## 2. Playlist inventory (S1)

Duration and title copied from the playlist page. Video IDs are included so a video can be
opened directly if transcripts are supplied later.

| Day / # | Video ID | Title (abridged) | Duration | Topic inferred from title |
|---|---|---|---|---|
| 1 | `bVMuU8SwKc4` | Day 1 — Creating Real Life Jarvis, 365 Days Challenge, VS Code, Python | 9:13 | Project setup |
| 2 | `_qvs_PGoWho` | Day 2 — Python advanced tutorial | 16:00 | Basics |
| 3 | `REaqKrT3RXs` | Day 3 — The Best Speech Recognition | 50:00 | Speech-to-text |
| 4 | `vGlPpW8_3Y8` | Day 4 — VS Code vs Google Colab | 10:55 | Tooling |
| 5 | `VhDpPdb2r9Q` | Day 5 — 365 days challenge | 1:09:00 | Unknown from title |
| 6 | `ddZn78HnjgA` | Day 6 — Make your own package & publish it | 30:00 | Packaging (likely the `NetHyTechSTT` package) |
| 7 | `-UX5TqJGjy8` | Day 7 — Best Text to Speech, Pyttsx3 | 13:54 | TTS (pyttsx3) |
| 8 | `cjyYENU3Gck` | Day 8 — Best Text to Speech, Brian TTS | 32:00 | TTS (StreamElements "Brian") |
| 9 | `qbBH7X7S30g` | Day 9 — AI Voices, Deep Fake, Free, Unlimited | 27:00 | TTS voices |
| 10 | `34WOnfCDouc` | Day 10 — Jarvis Advance Tutorial | 23:00 | Unknown from title |
| 11 | `6mcVS4UlNj0` | Day 11 — Live feedback stream | 1:00:00 | Community |
| 12 | `EUr_anvS6Hw` | Day 12 — Best TTS system, British Brian | 26:00 | TTS |
| 13 | `0ruFm4yYFu4` | Day 13 — Jarvis creation | 23:00 | Unknown from title |
| 14 | `Vm2Qh4BfF4o` | Day 14 — Advance Automated Assistant | 23:00 | Automation |
| 15 | `GsishJhDKhY` | Day 15 — Best automation in Python, source code | 16:00 | Automation |
| 16 | `B7Ryq0ECGQA` | Day 16 — Brain of Jarvis | 15:00 | LLM "brain" |
| 17 | `Rk43wXKyLaE` | Day 17 — Play music | 20:00 | Music playback |
| 18 | `nZmdD-JfD3o` | Day 18 — Advance and Faster | 14:31 | Performance |
| 19 | `2583qAcHNLo` | Day 19 — Voice control system (Hindi) | 16:00 | Voice control |
| 20 | `wGyR_YSN22Q` | Day 20 — Battery automation | 48:00 | Battery alerts |
| 21 | `fST02aMt0yY` | Day 21 — Created a real life Jarvis (Hindi) | 1:03:00 | Integration |
| 22 | `SUwZ6uqHDMg` | Day 22 — Best tool for Jarvis (Hindi) | 20:00 | Unknown from title |
| 23 | `Q4YecQWeH6Y` | Day 23 — Super Advanced Jarvis (Hindi) | 23:00 | Unknown from title |
| 24 | `UFOVZWrR9N0` | Day 24 — Perfect AI assistant | 37:00 | Unknown from title |
| 25 | `jg3llcOTMt4` | Day 25 — End of Automation, all automation in one video | 55:00 | Automation recap |
| 26 | `wBQdtjp2924` | Day 26 — Best tool for time management | 1:11:00 | Scheduling / reminders |
| 27 | `6omsPTpmIEI` | Day 27 — Alarm clock in Python (Hindi) | 1:16:00 | Alarms |
| 28 | `d-SRGcYmEPo` | Day 28 — Check internet speed | 26:00 | Internet speed |
| 29 | `lcsw5OFQ3So` | Day 29 — Brain in 10 minutes (Hindi) | 31:00 | LLM "brain" |
| 30 | `c6okni_90TQ` | Day 30 — All the perfect abilities | 20:00 | Integration |
| 31 | `xTxgyTMgJPs` | Day 31 — Crafting Jarvis | 31:00 | Unknown from title |
| — | `IFXDjVTMN1s` | Solve all the errors | 14:45 | Troubleshooting |
| — | `qYK0D-yVFIk` | Build Your Own Jarvis in 10 Minutes (30 days in one) | 11:39 | Recap |
| — | `xC07Z878gZg` | Jarvis has eyes now — image-to-text | 7:39 | Vision |
| — | `_S6YV_8xgSg` | Jarvis Vision model in 10 minutes | 10:38 | Vision |
| — | `N_Fs2JE7DQ0` | Give Jarvis eyes using mobile camera | 11:41 | Vision (phone camera) |
| — | `7KMIbfsl2L0` | Weather report | 11:37 | Weather |
| 38 | `OYWHVg1oRwI` | Day 38 — Complete WhatsApp automation | 41:00 | WhatsApp |
| 39 | `mtHgiQTHENk` | Day 39 — Complete Jarvis tutorial (listed twice) | 8:28 | Recap |
| — | `m1ShrQNXP9Y` | Advanced Brain, Machine Learning + Python | 13:45 | LLM / ML |
| — | `Af75NkFvj4o` | Jarvis using Python complete source code | 15:00 | Source walkthrough |
| — | `_M_q2HruNhU` | Convert .py to .exe | 5:24 | Packaging |

Days 32–37 do not appear as numbered titles; the vision/weather videos sit in that slot.

## 3. Reference implementation details (S3, files read in full)

| File | What it does | Technologies | Problems observed |
|---|---|---|---|
| `jarvis.py` | Entry point. If online, speaks a greeting, then starts threads for battery plug monitor, schedule checker, alarm checker, and the assistant loop. If offline, shows a toast only. | `threading`, `winotify` (via `Alert.py`) | No offline mode beyond a toast. Threads are joined forever; no shutdown path. |
| `co_brain.py` | Polls `input.txt` every loop; routes by string prefix: `tell me` → schedule, `set alarm` → alarm, `jarvis` → LLM, `create file`, `what is this` → camera + vision, `check weather`, `send message on whatsapp`, `generate image`, mic/speaker/brightness/volume checks. | File polling, `if/elif` chains | Busy-wait file polling, no intent confidence, global state, writes conversation log to `log.txt`. |
| `NetHyTechSTT/listen.py` | Selenium drives headless Chrome to a Netlify page that uses the browser **Web Speech API**; polls a DOM element and writes the text to `input.txt`. | `selenium`, bundled `chromedriver.exe`, hosted HTML page | Depends on a third-party web page, a matching chromedriver, and a hidden Chrome instance. In S4 this exact design broke repeatedly (occluded/hidden Chrome froze recognition; unsigned chromedriver blocked by Smart App Control). |
| `TextToSpeech/Fast_DF_TTS.py` | Calls the StreamElements `kappa/v2/speech` endpoint (voice "Matthew"), saves MP3, plays with `playsound==1.2.2`. | `requests`, `playsound` | Unofficial API; S4 later moved to `edge-tts` for this reason. |
| `Brain/brain.py` | `webscout.PhindSearch(...).chat(text)` with a hard-coded Windows path for history. | `webscout` | Unofficial scraper; hard-coded absolute path. |
| `Vision/Vbrain.py` | Captures one OpenCV frame, base64-encodes it, posts to DeepInfra's OpenAI-compatible endpoint with `llava-1.5-7b` and the prompt "What is written in this image?". | `opencv-python`, `requests` | Unauthenticated use of a paid API's embed endpoint; fixed prompt. Camera is released after each capture (good). |
| `Real_Time/google_small.py` | Headless Selenium opens Google, types the query, scrapes `div.g` text as the "real-time" answer. | `selenium` | Fragile scraping; hard-coded chromedriver path. |
| `Automation/open_App.py` | `subprocess.run(text)`; on failure presses Win, types the name, presses Enter. | `pyautogui`, `subprocess` | Executes spoken text directly as a command. No allowlist. |
| `Whatsapp_automation/wa.py` | Conversational flow via `input.txt`; sends with `pywhatkit.sendwhatmsg`. Contact number hard-coded. | `pywhatkit` | Personal phone number committed to source; `str.replace` results discarded. |
| `ui.py` | PyQt5 frameless window with an animated GIF; runs `main.py` as a subprocess and pulses the GIF when it prints. | `PyQt5` | Hard-coded absolute path; UI knows nothing about assistant state. |
| `requirements.txt` | `requests winotify pyautogui pywhatkit playsound==1.2.2 psutil selenium webdriver_manager webscout lxml_html_clean gradio_client colorlog yaspin opencv-python pyaudio scipy wmi comtypes pycaw` | — | Unpinned apart from `playsound`. |

Files present in S3 but **not read** (titles only): `Automation/{Battery,Play_Music_YT,Web_Data,Web_Open,Youtube_play_back,playmusic_Sfy,scrool_system,tab_automation}.py`, `Features/*` (brightness, volume, running apps, clap detection, IP, jokes, advice, mic/speaker health, internet speed), `Time_Operations/*`, `Weather_Check/check_weather.py`, `TextToImage/gen_image.py`, `Vision/MVbrain.py`, `Real_Time/google_big.py`. Their purpose is inferred from file names and from S4, where equivalents existed.

## 4. Lessons from the previous ULTRON 2.0 iteration (S4)

These are first-hand observations from the code that lived in this workspace until today.
They are the strongest evidence available about what works on **this machine**.

| Area | What was tried | Outcome | Carry forward |
|---|---|---|---|
| STT | Web Speech API in a hidden/off-screen Chrome, driven first by Selenium, later by raw CDP | Hidden or occluded Chrome stops delivering results; headless and `SW_HIDE` kill the mic; unsigned chromedriver blocked by Smart App Control. Worked only with a visible (alpha-0 layered) window and `en-IN`, one utterance per pause. | **Replace** with local `faster-whisper` (already installed for Python 3.11). Keep the browser approach only as an optional fallback if ever needed. |
| TTS | StreamElements → `edge-tts` (`en-US-EricNeural`) with Windows SAPI offline fallback | `edge-tts` is good quality but needs internet; SAPI fallback worked offline. | Keep `edge-tts` as online voice, evaluate Piper/Kokoro for local voice, keep SAPI as last resort. |
| Music | `pywhatkit.playonyt` | Broken (scrapes stale page markup, "No Video Found"). | Query YouTube results page, regex the first `watch?v=` ID, open in browser. |
| Browser tab control | `pyautogui` hotkeys | Keys landed on the wrong window (the hidden STT Chrome or the orb). Needed `EnumWindows` + `AttachThreadInput` tricks to focus a real browser first. | Use Playwright for browser automation; use hotkeys only with explicit window-focus verification. |
| UI | Three.js particle "orb" in `ultron.html`, served by a local `http.server` on `127.0.0.1:8765`; MediaPipe hand landmarks rotated/scaled the orb; speech envelope swelled it | Visually strong, worked on this GPU; the orb page polled `/api/gesture` and `/api/speech`. Camera had to stay on the main thread. | Keep the orb concept. Serve it through Eel (or the same tiny HTTP server) with a proper state model instead of ad-hoc JSON polling. Camera must be opt-in. |
| Notifications | `win10toast` (broken on current Windows) → `winotify` | `winotify` works. | Keep `winotify`. |
| Reminders | `tell me … at 7:30 AM` parsed by regex into `schedule.txt`; a thread polls every 60 s | Worked after fixing word-stripping bugs. | Move to SQLite + `apscheduler` or a single scheduler thread with proper lifecycle. |
| Routing | `if/elif` substring chain in `Automation_Brain.py` | Order-sensitive ("seek forward" shadowed "seek forward 10 seconds"); Hinglish mis-hearings required adding aliases by hand. | Deterministic router with longest-match phrase tables and an explicit intent schema; LLM only for free-form questions. |
| Process model | Many daemon threads, file-based IPC via `input.txt` | Race conditions (first line vs whole file), hard to stop cleanly. | In-process queues/events; one supervisor that can start and stop every subsystem. |

## 5. Feature map

Legend — **R**: confirmed in reference (S1 title + S3 code or S4 equivalent). **U**: requested by the user in the master prompt. **A**: assistant recommendation.

| Capability | Origin | Reference evidence | ULTRON 2.0 implementation (planned module) | Phase |
|---|---|---|---|---|
| Voice input (STT) | R, U | Day 3; `NetHyTechSTT/listen.py` | `ultron/voice/stt.py` — `faster-whisper` local, mic via `sounddevice` | 2 |
| Voice output (TTS) | R, U | Days 7, 8, 9, 12; `Fast_DF_TTS.py` | `ultron/voice/tts.py` — `edge-tts` online, Piper/SAPI offline | 2 |
| Wake word + manual activation | U | — | `ultron/voice/wake.py` — `openWakeWord`, push-to-talk button | 7 |
| Greeting / online check | R | `jarvis.py`, `internet_check.py`, `DLG_Data.py` | `ultron/core/startup.py` | 1 |
| Desktop toast alerts | R | `Alert.py` (`winotify`) | `ultron/integrations/notify.py` | 1 |
| Intent routing | R, U | `co_brain.py`, `Automation_Brain.py` | `ultron/router/` — phrase tables + typed intents | 3 |
| Open applications | R, U | `Automation/open_App.py` | tool `open_application` with an allowlist | 3 |
| Open websites | R, U | `Automation/Web_Open.py`, `Web_Data.py` (names only) | tool `open_website` with a site catalogue | 3 |
| Web search | R, U | `Real_Time/google_small.py` | tool `search_web` (results URL, optional Playwright extract) | 3 |
| Browser tab control | R | `Automation/tab_automation.py` (name only), S4 | tool `browser_*` via Playwright; hotkeys only with focus check | 3 |
| Play music (YouTube/Spotify) | R | Day 17; `Play_Music_YT.py`, `playmusic_Sfy.py` (names) | tool `play_media` | 3 |
| YouTube playback keys | R | `Automation/Youtube_play_back.py` (name), S4 | tool `media_control` | 3 |
| Battery alerts | R | Day 20; `Automation/Battery.py` | `ultron/integrations/system_status.py` (`psutil`) | 3 |
| System status (CPU/RAM/GPU) | U | — | tool `system_status` | 3 |
| Internet speed | R | Day 28; `Features/check_internet_speed.py` (name) | optional tool, Phase 7 | 7 |
| Brightness / volume | R | `Features/set_br.py`, `set_get_volume.py` (names) | tool `set_volume`, `set_brightness` (`pycaw`, `wmi`) | 3 |
| LLM "brain" | R, U | Days 16, 29; `Brain/brain.py` (webscout) | `ultron/llm/` provider interface — Ollama local, optional cloud | 4 |
| Conversation memory | R, U | `log.txt`, `chat_hystory.txt` | SQLite `conversations` table | 5 |
| Reminders / schedule | R, U | Day 26; `Time_Operations/*` | SQLite + scheduler service | 5 |
| Alarms | R | Day 27; `input_manage_Alam`, `Alam_data.txt` | same scheduler, `alarm` kind | 5 |
| Notes / tasks / contacts | U | — | SQLite tables + tools | 5 |
| Create file | R | `Features/create_file.py` (name) | tool `create_note` / `create_file` with confirmation | 5 |
| Document RAG | U | — | `ultron/rag/` — local embeddings + SQLite-vec or Chroma | 6 |
| Camera vision (what is this) | R, U | Vision videos; `Vision/Vbrain.py` (LLaVA via DeepInfra) | `ultron/vision/` — explicit camera on/off, local VLM via Ollama (e.g. `moondream`/`llava`) or cloud | 7 |
| Mobile camera vision | R | `Vision/MVbrain.py` (name) | Deferred; needs phone-stream design | 7 |
| Hand-gesture orb control | S4 only | MediaPipe hand landmarks | Optional, opt-in | 7 |
| Weather | R | `Weather_Check/check_weather.py` (name) | tool `get_weather` (Open-Meteo, no key) | 7 |
| WhatsApp messaging | R | Day 38; `Whatsapp_automation/wa.py` | **Requires confirmation** before send; contacts from DB | 7 |
| Image generation | R | `TextToImage/gen_image.py` (name) | Optional, Phase 7 | 7 |
| Jokes / advice / IP | R | `Features/*` (names) | Low priority | 7 |
| Clap detection | R | `Features/clap_d.py` (name) | Not planned (replaced by wake word) | — |
| Futuristic UI | R, U | `ui.py` (PyQt5 GIF); S4 Three.js orb | Eel + HTML/CSS/JS control panel with the orb | 1, 8 |
| Multi-step workflows | U | — | `ultron/router/workflows.py`; LangGraph only if needed | 7 |
| Plugins | U | — | tool registry with entry-point discovery | 3 |
| Offline degraded mode | U | partial (`jarvis.py` toast) | provider availability checks, SAPI TTS, local STT | 2, 4 |
| Package to .exe | R | last video | PyInstaller notes | 9 |

## 6. Unknowns and open questions

1. **Transcripts not inspected.** If the videos show implementation details that differ from
   S3 (for example a different TTS provider or a different STT page), those details are
   unknown. Provide transcripts or notes for any day you want reproduced exactly.
2. **Unread S3 modules** (listed in §3) are mapped by file name only.
3. **Vision model placement.** S3 uses a cloud LLaVA endpoint. Running a VLM locally on an
   8 GB GPU alongside an LLM and Whisper will need measurement (see IMPLEMENTATION_PLAN risk
   table).
4. **WhatsApp automation** touches a third-party service's web client. It is kept in Phase 7
   and gated behind explicit confirmation; whether to include it at all is a product decision.
5. **Language.** The reference is taught in Hindi/English and S4 commands were Hinglish
   (`naya tab kholo`). Whisper handles Hindi/English code-switching reasonably with the
   `small`/`medium` models; the phrase tables will need both languages from the start.

## 7. Licensing note

S3 is GPL-3.0. ULTRON 2.0 is being written from scratch against the feature list above, with
its own code. If any S3 file is ever copied verbatim, the project must carry a compatible
licence and attribution.

## 8. Orb visual reference (S5)

**Source.** TecTimmy, YouTube Short *"POV: Building JARVIS 2.0 for my PC"*,
`https://youtu.be/xKlcRGy8JsQ` (30 s, 608x1080, uploaded 2026-05-29). This video is **not**
in the playlist; the user supplied it separately as the look to copy for the panel orb. It was
downloaded with `yt-dlp` and inspected frame by frame (contact sheets at 2 fps plus dense
sampling of the three transitions). Only the orb animation was studied; the video's code is
not shown and nothing from it was copied.

**Observed states** (times from extracted 720p frames, 2026-10-23):

| Clip time | On-screen cue | Orb appearance |
|---|---|---|
| 1.2 s | "HOW" overlay, before the reply | soft cyan **nebula**: white-hot core, fine dust, almost no lines, organic glow |
| 3.8 s | "thinking.." | hollow **geodesic plexus sphere** — triangular mesh, pinpoint nodes, slow rotation |
| 5.0–10 s | weather numbers 56 / 52 / 59 | camera **dives into** the same mesh; thin cyan edges fill the frame |
| 14 s onward | wind map of New England | orb is gone; those frames are not a visual reference |

**Palette.** Single cyan hue (`~#2ad4ff`) with white-hot highlights; no secondary colours. The
video shows no red/error state, so ULTRON's red error tint and the grey stopping tint are our
own additions and are documented as such in `DECISIONS.md` D-004.

**What was carried into `ultron/ui/web/orb.js`.** An icosphere (2 subdivisions, 162 vertices,
triangle edges) for the thinking/speaking mesh; a 900-particle dust cloud + radial glow for
idle; listening expands the dust; speaking zooms into the mesh. Additive blending and frame
persistence. Canvas 2D, no Three.js. Public API used by `app.js` (`setState`, `setLevel`,
`setMicLevel`) is unchanged. Nothing was copied from the video's (unshown) source.
