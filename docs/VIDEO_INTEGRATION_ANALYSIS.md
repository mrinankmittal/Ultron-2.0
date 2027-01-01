# ULTRON 2.0 — Video integration analysis

**Status: approach C implemented (2026-10-24).** Analysis below is the design
record. Application code lives in `ultron/media_intel/` and `ultron/tools/media_intel.py`.

Video: [AI Video Assistant With RAG | Full Project in Python](https://youtu.be/xlYJhtL0qbQ)
(`xlYJhtL0qbQ`). This is **not** a NetHyTech / Jarvis playlist video, and it is **not**
the earlier Sheryians research tutorial (`P22qI2RnNjA`).

## 1. Evidence

| # | Source | How accessed | Confidence | Notes |
|---|--------|--------------|------------|-------|
| V1 | YouTube oEmbed | `https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=xlYJhtL0qbQ&format=json` | High | Title, channel, thumbnail |
| V2 | Video description (two independent watch-page mirrors) | [helpolos](https://helpolos.com/channel/@sheryiansai/xlYJhtL0qbQ), [thewikihow](https://thewikihow.com/video_xlYJhtL0qbQ) | High for description/chapters | Same feature list, stack, timestamps, and GitHub URL |
| V3 | Official code linked in the description | [AkarshVyas/AI-Video-Assistant-](https://github.com/AkarshVyas/AI-Video-Assistant-) — `Requirements.txt`, `main.py`, `app.py`, `utils/audio_processor.py`, `core/*.py` read from `raw.githubusercontent.com` | High as a **proxy** for the project shown | Repo created 2026-05-07; video dated 2026-05-08. No README. `__pycache__` is committed |
| V4 | Spoken transcript / captions | YouTube `timedtext?v=xlYJhtL0qbQ&type=list` returned the watch-page HTML, not a caption track | **None** | Spoken asides, live demo URLs, and ad-libbed design talk are unknown |
| V5 | Third-party forks | Student copies of the same pipeline (Whisper / Sarvam / Mistral / Chroma / Streamlit) | Low | Used only to confirm the public description matches V3. **Not** treated as the video |

### What is missing

- Full spoken transcript and on-screen walkthrough.
- Whether the live demo used files that are not in V3 (`translator.py` is in the
  chapter list but **not** in the repo).
- PDF / TXT export is promised in the description; `reportlab` / `fpdf2` are in
  `Requirements.txt` but **no export code** exists in `app.py` or `main.py`.
- `langchain-chroma` is imported in `vector_store.py` but is **not** listed in
  `Requirements.txt`.

If you have captions, a transcript, or screenshots of the live run, send them. The
design below does **not** depend on unknown spoken details; it depends on the published
feature list (V2) and the linked code (V3).

### Identified video (V1 + V2)

| Field | Value |
|---|---|
| Title | AI Video Assistant With RAG \| Full Project in Python |
| Channel | Sheryians AI School ([@SheryiansAI](https://www.youtube.com/@SheryiansAI)) |
| Published | 2026-05-08 |
| Duration | 3:11:55 |
| Code | https://github.com/AkarshVyas/AI-Video-Assistant- |

Chapters from the description (V2):

| Time | Chapter |
|---|---|
| 00:00:00 | Introduction & Project Overview |
| 00:02:43 | Intro |
| 00:06:30 | About the AI Video Assistant Project |
| 00:08:00 | Tools Used & API Connections Setup |
| 00:11:00 | Project Folder Structure & Virtual Environment Setup |
| 00:12:35 | .env File Configuration & Mistral AI API Setup |
| 00:16:17 | requirements.txt File Creation & Dependencies |
| 00:19:29 | `utils/audio_processor.py` |
| 00:22:10 | Import Required Libraries |
| 00:27:40 | Extract Audio from Video |
| 00:36:15 | Audio Processing & Optimization |
| 00:49:30 | `transcriber.py` |
| 00:55:20 | Generate Transcript using Speech-to-Text |
| 01:07:00 | Testing File Creation & Execution |
| 01:15:32 | `translator.py` |
| 01:20:45 | Translate Hindi/English Transcript to Clean English |
| 01:28:10 | Mistral AI + LangChain Integration |
| 01:33:00 | `summarise.py` |
| 01:40:22 | Structured Transcript Summarization using LangChain + Mistral |
| 01:54:00 | `extractor.py` |
| 02:01:18 | Extract Action Items, Decisions & Questions |
| 02:14:12 | `vector_store.py` |
| 02:20:40 | Create Embeddings & Store Vectors |
| 02:30:00 | `rag_engine.py` |
| 02:37:35 | Retrieval-Augmented Generation (RAG) Workflow |
| 02:47:28 | `main.py` |
| 02:50:12 | Generate AI Title, Summary, Questions & Key Decisions |
| 02:57:00 | Chat with AI Model using RAG |
| 03:03:14 | Final Streamlit UI Creation & Demo |

## 2. What the tutorial actually teaches

### Primary functionality (V2 + V3)

A **meeting / video intelligence pipeline**: take a YouTube URL or a local audio/video
file, turn it into a transcript, then produce a title, bullet summary, action items,
key decisions, and open questions. The transcript is embedded so the user can chat
against it (RAG).

Linear CLI (`main.py` `run_pipeline`) and a Streamlit UI (`app.py`) share the same
stages:

1. **Audio** — `yt-dlp` + FFmpeg for YouTube; `pydub` converts a local file to 16 kHz
   mono WAV; audio is sliced into **10-minute** chunks (`utils/audio_processor.py`).
2. **Transcribe** — `english` → local `openai-whisper` (`WHISPER_MODEL`, default
   `small`). `hinglish` → [Sarvam](https://dashboard.sarvam.ai) STT-translate
   (`saaras:v2.5`), 25 s pieces, audio uploaded to `api.sarvam.ai` (V3; description
   also names Sarvam).
3. **Title** — Mistral `mistral-small-latest` via LangChain LCEL; first 2000 characters.
4. **Summary** — map-reduce: chunk 3000 / overlap 200, summarize each, then combine
   into bullet points.
5. **Extract** — three separate LLM calls: action items (task / owner / deadline),
   key decisions, open questions.
6. **RAG** — `RecursiveCharacterTextSplitter` 500 / 50, HuggingFace
   `all-MiniLM-L6-v2` on **CPU**, Chroma persist dir `vector_db`, collection
   `meeting_transcript`, top-k 4. Answers must stay inside the retrieved context or
   say the fact was not in the transcript.

Handoff is a **plain Python dict**, not LangGraph. The Streamlit app stores that dict
in `st.session_state` and chats with `rag_chain.invoke(question)`.

### Description vs code (do not treat these as implemented)

| Claim (V2) | Code (V3) |
|---|---|
| Export full report as PDF or TXT | `reportlab` / `fpdf2` listed; **no export path** in `app.py` / `main.py` |
| Chapter `translator.py` | File **does not exist**. Hinglish Englishing is Sarvam STT-translate |
| `deep-translator` in `Requirements.txt` | Unused in the files that were read |
| `langchain-huggingface` in `Requirements.txt` | `vector_store.py` uses `langchain_community.embeddings.HuggingFaceEmbeddings` and `langchain_chroma` (the latter is **not** listed) |

### Inputs and outputs

| | |
|---|---|
| Input | YouTube URL **or** local file path; language `english` / `hinglish` |
| Required secrets | `MISTRAL_API_KEY` (always, for title/summary/extract/chat). `SARVAM_API_KEY` only for Hinglish |
| Side effects | Writes under `downloades/` (typo in V3), chunk WAVs, Chroma `vector_db/` |
| Output | Title, transcript, summary, action items, decisions, questions; then interactive Q&A |
| Runtime | FFmpeg binary required by `yt-dlp` postprocessor and `pydub`. Whisper `small` + PyTorch on GPU or CPU. MiniLM on CPU |

### Confirmed facts vs assumptions

**Confirmed (V1–V3):** title, duration, feature list, official repo, linear six-stage
pipeline, Whisper vs Sarvam routing, Mistral LCEL prompts, Chroma + MiniLM, Streamlit
sidebar Analyse button.

**Assumptions (not used as requirements):** spoken demo topic; whether FFmpeg was
bundled on screen; whether PDF export was added live and never committed.

## 3. ULTRON audit (what already exists)

Inspected on 2026-10-24. Entry: `python -m ultron` → `ultron.cli` → `ultron.app`.
Panel: Eel + `ultron/ui/web/` (D-003). One process, tool worker thread, 120 s default
tool cap.

| ULTRON piece | Path | Reuse? |
|---|---|---|
| Phrase router + tools | `ultron/router/`, `ultron/tools/` | Yes — new tool ids, do not steal `search youtube` / `play … on youtube` |
| Mic STT | `ultron/voice/stt.py` `faster-whisper` `small` on CUDA | **Reuse for file audio.** Do not add `openai-whisper` + PyTorch beside it (8 GB VRAM) |
| Local LLM | `ultron/llm/` Ollama `qwen3.5:4b`; `complete()` already used by deep research | **Reuse** instead of Mistral + LangChain (D-026) |
| Document RAG | `ultron/rag/` extract / chunk / HashEmbedder or MiniLM; SQLite `DocumentIndex`; `search_documents` | **Reuse** instead of Chroma |
| Notes / tasks | `ultron/tools/notes.py` | Optional: save action items as tasks only on `… and note it` |
| Panel report card | `PanelReport` + `#report-card` | Show title, summary, extracts; do not speak the full transcript |
| Deep research | `ultron/research/pipeline.py` | Different feature (web sources). Keep both |
| YouTube today | `open_website` / `play_media` / `search_web` open the **user's** browser | Must not change those phrases |
| Streamlit | none | Do not add (D-003) |

Gaps vs the tutorial: no YouTube/audio ingest, no long-file transcription, no meeting
extractors, no “chat with this recording” scoped to a transcript.

## 4. Integration design (proposed)

### What it will do inside ULTRON

A new tool **`analyze_media`** (spoken names: “analyze this video”, “summarize this
meeting”) that:

1. Accepts a `youtube.com` / `youtu.be` URL **or** a local audio/video path.
2. Obtains 16 kHz mono WAV (download only those hosts, or convert the local file).
3. Transcribes with the **existing** `faster-whisper` model (English / auto). Optional
   Sarvam Hinglish behind `SARVAM_API_KEY` — off unless you set it.
4. Writes the transcript as a `.md` into the documents folder and **indexes** it
   through `DocumentIndex` (same RAG you already ask with `search my documents`).
5. Calls Ollama (same `complete()` as deep research) for title, bullet summary, action
   items, decisions, questions. Prompts copied in spirit from V3, not via LangChain.
6. Speaks a short briefing (title + 2–3 bullets + “full notes are on the panel”).
7. Opens the existing **Report** card with the structured notes. Follow-up questions
   use `search_documents` on that file (`what did they decide`, `ask the meeting …`).

Notes / tasks are saved only when the user says **`and note it`**.

### How the user invokes it

| Phrase | Tool |
|---|---|
| `analyze this video {url}`, `summarize this youtube {url}`, `analyze meeting {query}` | `analyze_media` |
| `analyze this video {url} and note it` | `analyze_media` + `save_note=True` |
| `what did they decide`, `ask the meeting {query}` | `search_documents` on the latest indexed transcript |

Typed panel input never wake-gated (existing rule). Voice still needs **Ultron** first.

`search youtube for …` / `play … on youtube` stay browser/search.

### Files to create or modify (after approval)

| File | Change |
|---|---|
| `ultron/media_intel/audio.py` (new) | Allowlisted YouTube URL or local file → WAV chunks |
| `ultron/media_intel/transcribe.py` (new) | File STT via existing faster-whisper; optional Sarvam |
| `ultron/media_intel/extract.py` (new) | Title / summary / items / decisions / questions via `complete()` |
| `ultron/media_intel/pipeline.py` (new) | Linear stages + `on_stage` |
| `ultron/tools/media_intel.py` (new) | `AnalyzeMedia` tool |
| `ultron/tools/factory.py`, `ultron/app.py` | Register tool, wire `complete` + index + `PanelReport` |
| `ultron/router/phrases.py` | New phrases only |
| `ultron/config.py`, `config.example.toml`, `.env.example` | `[media_intel]` + commented `SARVAM_API_KEY` |
| `ultron/rag/extract.py` | Already indexes `.md` — no format change if we write markdown |
| `pyproject.toml` | Optional extra e.g. `media = ["yt-dlp", "pydub"]` — **not** torch/whisper/chroma/langchain |
| `tests/test_media_intel.py` | Fakes for download, STT, LLM |
| `docs/USER_GUIDE.md`, `README.md`, `docs/DECISIONS.md` | After implementation |

FFmpeg remains an **external** binary (same as the tutorial). Document it; do not vendor it.

### Packages and install (only if approach C is approved)

```text
pip install -e ".[media]"
# plus a system FFmpeg on PATH
```

Do **not** install `openai-whisper`, `torch`, `chromadb`, `langchain*`, `streamlit`,
`mistralai`, or `sentence-transformers` for this feature. ULTRON already has
faster-whisper, Ollama, and SQLite RAG (optional MiniLM).

### Resource budget (this machine: 8 GB VRAM, 24 GB RAM)

| Step | Cost | Risk |
|---|---|---|
| `yt-dlp` + FFmpeg | CPU, disk under `%LOCALAPPDATA%\Ultron_2.0\media` | Long videos; timeout |
| File Whisper (`small`, already loaded) | Shares the live STT GPU model | Mic STT pauses while a long file transcribes — run on the **tool thread**, not the mic callback |
| Ollama extractors (4–5 chat calls) | Same 4B as deep research; minutes, not seconds | Raise this tool’s timeout to 180 s |
| Index | Hash embedder is cheap; MiniLM if already configured | No second vector DB |
| Sarvam (optional) | Network + **cloud upload of audio** | Privacy: off by default |

Do not load a second Whisper or MiniLM “just because the tutorial did.”

### Failure handling and security

- URL host allowlist: `youtube.com`, `www.youtube.com`, `youtu.be` only. No arbitrary HTTP.
- Local paths: must be an existing file; reject `..` escapes the way uploads already do.
- Missing FFmpeg / `yt-dlp`: spoken “I need FFmpeg and the media extra.”
- Empty / failed STT: fail the tool; do not invent a meeting.
- LLM timeout: keep the indexed transcript; speak that notes are incomplete.
- Sarvam errors: fail Hinglish with a clear key/network message; do not silently send
  English audio to Sarvam.
- Cancel / Stop: tool runner already drops a late result; temp WAVs deleted in `finally`.
- Secrets: `SARVAM_API_KEY` / any Mistral key stay in `.env`; `SecretFilter` already redacts.

Privacy: English path can stay **fully local** (Whisper + Ollama + SQLite). Hinglish
Sarvam sends audio off-machine — only when the user sets the key and chooses that mode.

### Tests and acceptance

Automated (fakes, no YouTube, no GPU):

- Allowlist rejects `https://evil.example/x.mp3`.
- Local missing file / empty transcript → failed `ToolResult`.
- Fake STT + fake `complete()` → title, three extract blocks, transcript indexed,
  `PanelReport` published, spoken line short.
- `save_note=False` does not write tasks; `True` writes note and/or tasks.
- Router: `analyze this video https://youtu.be/dQw4w9wg` → `analyze_media`;
  `search youtube for cats` still `search_web` / play.
- No Streamlit / LangChain import anywhere in `ultron/`.

Manual (your machine, after approval):

- One short YouTube URL and one local `.mp4` / `.wav`.
- Spoken briefing + Report card + `what did they decide`.
- Confirm FFmpeg missing message if you temporarily hide it.
- Confirm the mic still works after the tool finishes (model not leaked).

## 5. Approaches (pick one)

| | Approach | Why consider | Why not |
|---|---|---|---|
| **A** | Vendor the tutorial stack (LangChain, Streamlit, Chroma, Mistral, openai-whisper, torch) | Closest pixel copy | Violates D-003 / D-026; second UI; 8 GB VRAM likely OOM; extra API keys required for the happy path |
| **B** | Hybrid: yt-dlp + our Whisper, but keep Chroma + Mistral | Matches tutorial RAG brand names | Second vector store and a cloud LLM we do not need |
| **C (recommended)** | Native six *roles* on existing Ultron services | Same user-visible feature; one panel; local default; tests stay fakeable | YouTube ingest uses `yt-dlp` (not an official YouTube Data API). Document that honestly |
| **D** | Captions-only (YouTube timedtext, no audio download) | No FFmpeg, more D-024-aligned | Many videos have no captions (this tutorial itself has none). Local files would still need STT |

**Recommendation: C.** Same roles as the video (audio → transcript → title → summary →
extract → RAG chat), implemented the way deep research was: native pipeline, existing
Ollama, existing document index, existing Report card. No LangChain, Streamlit, Tavily,
Chroma, or Mistral in v1. Sarvam optional and off by default.

## 6. Unknowns and limits

- No public captions for `xlYJhtL0qbQ`; spoken demo details unknown.
- Hindi STT quality without Sarvam will match today’s small Whisper (already imperfect).
- A one-hour meeting will take minutes and may hit the tool deadline — cap or warn.
- `yt-dlp` can break when YouTube changes formats; treat as a documented dependency.
- PDF export from the tutorial description is **out of v1** (not in V3). The Report
  card plus an indexed `.md` covers “full notes on the panel.”

## 7. Approval

**C approved and implemented** on 2026-10-24. See `ultron/media_intel/`,
`ultron/tools/media_intel.py`, `tests/test_media_intel.py`, D-027, and
`docs/TESTING.md` (Meeting / video notes).
