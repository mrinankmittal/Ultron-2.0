# ULTRON 2.0 — Video feature analysis

Implemented 2026-10-24 after approval of approach C (native pipeline). Tavily is **not**
in v1. Notes are saved only on `deep research … and note it` (or `full report on … and
note it`). No LangChain, Streamlit, or open-web scrape.

Video: [Build a Multi-Agent AI Research System with LangChain (Full Project)](https://youtu.be/P22qI2RnNjA?si=Qg90_GZWdGmoeyWn)
(`P22qI2RnNjA`). This is **not** a NetHyTech / Jarvis playlist video.

## 1. Evidence

| # | Source | How accessed | Confidence | Notes |
|---|--------|--------------|------------|-------|
| V1 | YouTube oEmbed | `https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=P22qI2RnNjA&format=json` | High | Title, channel, thumbnail |
| V2 | Video description (mirrors of the watch page) | [helpolos mirror](https://helpolos.com/channel/@sheryiansai/P22qI2RnNjA), [thewikihow mirror](https://thewikihow.com/video_P22qI2RnNjA) | High for description/chapters | Same text on two independent pages |
| V3 | Official code linked in the description | [AkarshVyas/Multi-agent-research-system](https://github.com/AkarshVyas/Multi-agent-research-system) — `requirements.txt`, `tools.py`, `agents.py`, `pipeline.py`, `app.py` read from `raw.githubusercontent.com` | High as a **proxy** for the project shown | Repo created 2026-04-11; video dated 2026-04-13 |
| V4 | Spoken transcript / captions | YouTube `timedtext?v=P22qI2RnNjA&type=list` returned the watch-page HTML, not a caption track. No public transcript found. | **None** | Spoken asides, live demo topics, and ad-libbed design talk are unknown |
| V5 | Third-party write-ups | Course notes / blog posts that describe the same four-stage pipeline | Low | Not treated as the video. Used only to confirm that the public description of the project matches V3 |

### What is missing

- Full spoken transcript and on-screen walkthrough.
- Whether the live demo used extra files that are not in V3 (no README in the repo).
- Whether `streamlit` was installed ad-hoc (it is used in `app.py` but **not** listed in `requirements.txt`).

If you have captions, a transcript, or screenshots of the live run, send them. The
integration design below does **not** depend on unknown spoken details; it depends on
the published feature list (V2) and the linked code (V3).

### Identified video (V1 + V2)

| Field | Value |
|---|---|
| Title | Build a Multi-Agent AI Research System with LangChain (Full Project) |
| Channel | Sheryians AI School ([@SheryiansAI](https://www.youtube.com/@SheryiansAI)) |
| Instructor (description) | Akarsh Vyas |
| Published | 2026-04-13 |
| Duration | 2:01:05 |
| Code | https://github.com/AkarshVyas/Multi-agent-research-system |

Chapters from the description (V2):

| Time | Chapter |
|---|---|
| 00:00:00 | Introduction |
| 00:01:31 | Understanding the Pipeline |
| 00:08:47 | Project Setup & Configuration |
| 00:17:51 | Building Custom Tools |
| 00:45:14 | AI Agents & LCEL Logic |
| 01:16:02 | Final Pipeline & Live Results |
| 01:48:19 | Generating the UI |
| 02:00:14 | Outro & Summary |

## 2. What the tutorial actually teaches

### Primary functionality (V2 + V3)

A **four-stage research pipeline** that turns a topic string into a written report plus
a critic score:

1. **Search agent** — LLM with a `web_search` tool (Tavily, 5 hits: title, URL, 300-char snippet).
2. **Reader agent** — LLM with a `scrape_url` tool (`requests` + BeautifulSoup, first 3000
   characters of visible text). Prompted to pick a URL from the search results and scrape it.
3. **Writer chain** — LCEL `ChatPromptTemplate | ChatOpenAI | StrOutputParser`. No tools.
   Produces Introduction / Key Findings / Conclusion / Sources.
4. **Critic chain** — same LCEL shape. Scores the report `X/10` with strengths, gaps, verdict.

Handoff is a **plain Python dict** (`state`), not LangGraph and not a message bus.
`pipeline.py` creates empty state, runs the four stages in order, and returns
`search_results`, `scraped_content`, `report`, `feedback`.

The Streamlit app (`app.py`, branded “ResearchMind”) is a second UI: topic box, four
status cards (waiting / running / done), markdown report, download `.md`, critic panel.

### Inputs and outputs

| | |
|---|---|
| Input | One topic string (CLI `input()` or Streamlit text box) |
| Required secrets | `OPENAI_API_KEY` (via `langchain-openai` / `gpt-4o-mini`), `TAVILY_API_KEY` |
| Output | Dict with four text blobs; UI also offers a markdown download |
| Side effects | HTTP search (Tavily), HTTP GET of an LLM-chosen URL, four cloud LLM calls |

### Technologies (V3)

| Area | Library / service |
|---|---|
| Agents | `langchain.agents.create_agent` |
| Chains | LangChain LCEL (`ChatPromptTemplate`, `StrOutputParser`) |
| Chat model | `langchain_openai.ChatOpenAI`, `gpt-4o-mini`, temperature 0 |
| Search | `tavily-python` `TavilyClient.search` |
| Scrape | `requests` + `beautifulsoup4` |
| UI | Streamlit (imported; **not** in `requirements.txt`) |
| Config | `python-dotenv` |

### Design decisions visible in the code

- Search and reader are **agents** (they decide when to call a tool). Writer and critic
  are **chains** (no tools, so a ReAct loop would only add latency).
- State is per-run and discarded after return.
- The reader is told to pick **one** URL, not many.
- Scrape is unconstrained: any URL the model chooses is fetched with a generic User-Agent.
- Failures in `scrape_url` become a string (`Could not scrape URL: …`), not a hard abort.
- There are no tests, no timeouts on the agents, no URL allowlist, no local-model path.

### Demonstrated vs assumed

**Demonstrated (V2 + V3):** four-stage pipeline, Tavily search, HTML scrape, OpenAI writer
and critic, Streamlit status UI, shared dict state.

**Not evidenced (no transcript):** live demo topics, measured latency/cost, error handling
shown on camera, any extra files only created in the video.

**Not the same as ULTRON’s existing `research_topic`:** that tool is a Wikipedia REST
summary. The video is a multi-source report + review, not an encyclopedia briefing.

## 3. ULTRON 2.0 audit (no files changed)

Inspected this repository on 2026-10-24.

| Area | Where it lives | Relevant to this video |
|---|---|---|
| Entry | `ultron/__main__.py` → `ultron.cli:main` → `ultron.app.run_app` | Leave unchanged |
| Supervisor | `ultron/app.py` | Leave unchanged |
| Panel | Eel + `ultron/ui/web/` | Reuse activity / reply; **do not** add Streamlit |
| Voice | `ultron/voice/*`, wake gate | New phrases only |
| Router | `ultron/router/{phrases,workflows,router}.py` | New phrases / optional workflow |
| Tools | `ultron/tools/*` + `Registry` | New tool **or** extend research |
| Existing research | `ultron/tools/research.py` `research_topic` | Wikipedia only; **keep** |
| Browser | Playwright `browser_navigate` / `browser_extract` | Prefer this over BeautifulSoup |
| Search | `search_web` opens Google in the **user’s** browser | Not usable as a silent searcher |
| News | Official RSS in `ultron/tools/news.py` | Optional extra sources |
| LLM | `ultron/llm/orchestrator.py` + Ollama / optional cloud | Reuse; do not add a second LangChain stack |
| Memory | SQLite notes (`create_note`) | Optional persist of the report |
| Config / secrets | `config.toml`, `.env`, `SecretFilter` | Optional Tavily key only if approved |
| Tests | `tests/test_tools.py`, `tests/test_router.py`, `tests/test_phase7.py` | New module + phrase tests |
| Policy | `docs/DECISIONS.md` D-024: no unofficial scrapes; D-003: Eel panel | Tutorial scrape + Streamlit conflict |

`docs/ARCHITECTURE.md` already deferred LangGraph “until a workflow needs branching
state.” This pipeline is **linear**. It does not need LangGraph or LangChain.

No existing code implements Tavily, LangChain agents, a critic chain, or a Streamlit
research UI. Duplication risk is only with `research_topic` if we overload `research {query}`.

### Dependency map

| Tutorial piece | ULTRON action |
|---|---|
| Topic string | Reuse typed tool args + phrase slot `{query}` |
| Tavily `web_search` | **Do not copy by default.** Optional extra behind `TAVILY_API_KEY`. Default: Wikipedia opensearch (already used) + optional official RSS keyword hits |
| `requests` + BeautifulSoup `scrape_url` | **Do not add.** Violates D-024 and lets the model fetch arbitrary URLs. Reuse Playwright `browser_extract` on **allowlisted** https URLs, or Wikipedia REST extracts |
| Search / reader `create_agent` | **Leave unused.** ULTRON already forbids the LLM from executing tools directly; the orchestrator only *proposes* validated calls. A fixed pipeline is simpler and safer |
| Writer / critic LCEL | **Replicate the prompts**, not the library. Two `Orchestrator` / provider chats with no tool schema |
| Shared `state` dict | New small module, e.g. `ultron/research/pipeline.py` |
| Streamlit ResearchMind | **Leave unused.** Drive the existing activity feed (step running / done / failed) |
| `gpt-4o-mini` | Default stays local `qwen3.5:4b`. Cloud remains the existing optional provider |
| `OPENAI_API_KEY` / `TAVILY_API_KEY` | `.env` only if those extras are enabled; never committed |

**Reuse:** config, event bus, tool runner + timeout, audit log, Ollama provider, Wikipedia
HTTP helper, Playwright session, notes, phrase router, activity events, TTS for a **short**
spoken summary.

**Extend:** `research.py` or a sibling tool; `phrases.py`; `factory.py`; tests; config
section; `.env.example`.

**Leave unchanged:** STT/TTS, wake gate, WhatsApp, camera, Eel orb, existing
`research_topic` behaviour for `research {query}`.

## 4. Proposed integration (awaiting approval)

### Problem

`research {query}` answers from one Wikipedia summary. The tutorial’s value is a
**deeper, multi-step report with sources and a quality check**. Copying LangChain +
Tavily + open-web scrape would fight ULTRON’s local-first, official-API, single-panel
architecture.

### Recommended approach (simplest reliable)

Add a **new tool** `deep_research` that runs the same four *roles* as the video, using
ULTRON services:

```
topic
  → search   (Wikipedia + optional official RSS / optional Tavily)
  → read     (Wikipedia extract and/or Playwright extract on allowlisted URLs)
  → write    (local or cloud LLM, writer prompt)
  → critic   (same provider, critic prompt)
  → ToolResult (short spoken briefing + critic score)
```

Full markdown report is shown in the activity/reply panel and may be saved with the
existing `create_note` path (`deep research {query} and note it`).

Keep `research {query}` as the fast Wikipedia briefing. New phrases only, for example:

- `deep research {query}`
- `full report on {query}`
- `research report on {query}`
- Hindi/Hinglish equivalents once the English phrases are stable

### User experience

1. User says or types `deep research fusion energy`.
2. Activity: `deep_research / running` then per-stage lines (search → read → write → review).
3. On success: spoken four-to-six sentence briefing + critic score (`Score: 7/10`).
   Full report visible in the panel (not spoken in full; Edge/SAPI would take minutes).
4. On failure: spoken reason (offline, no sources, model timeout). Partial stages stay
   in the activity feed. No fake success.
5. Typed input is never wake-gated (existing rule).

### Data flow

```
TextInput → router (phrase) → Assistant → ToolRunner(deep_research)
    → Pipeline.state
        search_results
        scraped_content   # only allowlisted / official extracts
        report
        feedback
    → ToolResult.message (spoken)
    → Activity (full report + score)
    → optional create_note
```

The LLM never receives a shell, never executes generated Python, and never chooses an
unlisted URL to fetch.

### Modules to add or touch (after approval)

| File | Change |
|---|---|
| `ultron/research/pipeline.py` (new) | Linear pipeline + prompts + stage status |
| `ultron/research/sources.py` (new) | Wikipedia / RSS / optional Tavily adapters |
| `ultron/tools/research.py` | Add `DeepResearch` tool **or** keep a thin wrapper here |
| `ultron/tools/factory.py` | Register the tool |
| `ultron/router/phrases.py` | New phrases; do not steal `research {query}` |
| `ultron/router/workflows.py` | `deep research … and note it` |
| `ultron/config.py` + `config.example.toml` | `[research]` timeouts, max sources, tavily flag |
| `.env.example` | Commented `TAVILY_API_KEY` / reuse `ULTRON_LLM__API_KEY` |
| `tests/test_research_pipeline.py` (new) | Fakes for HTTP, LLM, extract |
| `tests/test_router.py` | Phrase routing |
| Docs listed in §7 of the user brief | After implementation only |

### Dependencies

- **Default path:** no new packages. Wikipedia + existing `httpx`/`requests` + Ollama +
  optional Playwright already in extras.
- **Optional Tavily:** `tavily-python` behind a new extra, e.g. `.[research]`, only if
  you want live web search beyond Wikipedia/RSS.
- **Rejected for the default path:** `langchain*`, Streamlit, BeautifulSoup scrape of
  arbitrary pages, a second OpenAI client.

### Resources (this laptop)

| Resource | Implication |
|---|---|
| CPU / RAM | Small. Pipeline is I/O + LLM |
| GPU / VRAM | Two extra Ollama chats on `qwen3.5:4b` while Whisper may already be loaded. Sequential only. Budget ~20–90 s total |
| Network | Wikipedia (and Tavily/RSS if enabled). Offline → fail the search stage, do not invent a report |
| Latency | Much slower than current `research_topic` (~0.4 s). Must stay on the tool worker thread, not the Eel or mic callback |
| TTS | Speak the briefing only |

### Security and privacy

- No hardcoded keys.
- Tavily/OpenAI keys only in `.env`.
- Reader URLs: `https` + allowlist (Wikipedia, existing news-publisher hosts). No
  `file://`, no RFC1918, no model-chosen random host (the tutorial allows that).
- Audit log already records tool args; do not write full scraped HTML to the DB.
- Critic score is not a permission gate.

### Failure and recovery

| Case | Behaviour |
|---|---|
| Empty / short topic | Validation error from pydantic (`min_length`) |
| Wikipedia / network down | Failed result, no writer call |
| Ollama down | Existing offline sentence |
| Tavily missing when enabled | Warning + Wikipedia-only fallback, or fail if configured `require_tavily` |
| Playwright extra missing | Skip page extract; Wikipedia summary only |
| Stage timeout | Tool runner deadline; activity `failed`; later stages skipped |
| Repeat request | New state dict; previous run discarded |
| Stop during run | Existing tool-runner abandon |

Risk: `LOCAL_ACTION` if Playwright opens pages; `SAFE` if Wikipedia-only. Not
`CONSEQUENTIAL` unless we later add “email this report” or unrestricted scrape.

### Tests (planned, not yet written)

- Happy path with fake search + fake LLM → report + score in state.
- Invalid topic rejected.
- Missing Tavily key does not crash; Wikipedia path still works.
- Fake network error on search → failed, writer not called.
- Timeout / cancelled runner.
- Router: `deep research X` → `deep_research`; `research X` still `research_topic`.
- Secrets never appear in the spoken message or formatted validation.
- No regression on `research {query}` / `research … and note it`.

### Acceptance criteria (after approval)

1. `deep research {topic}` produces a structured report with named sources and a critic
   block, using fakes in tests and a live Wikipedia topic on this machine.
2. `research {topic}` is unchanged (Wikipedia briefing).
3. No Streamlit process, no LangChain import on the default install.
4. Arbitrary URL scrape is impossible (allowlist enforced in a unit test).
5. Activity shows requested → running (per stage) → done or failed.
6. Spoken reply is a short briefing, not the full markdown.
7. `--verify` stays green.
8. Offline / no-model path speaks a failure, not a fabricated report.

### Alternatives considered

| Option | Trade-off | Verdict |
|---|---|---|
| A. Port LangChain + Tavily + BS4 + Streamlit as a sidecar | Matches the video literally; second UI, cloud keys, scrape policy break, extra VRAM-unrelated cost | Reject |
| B. LangChain extra that calls Ollama | Adds a large stack for a linear pipeline ULTRON can already express | Reject |
| C. **Native pipeline + existing services** (recommended) | Same roles as the video; local-first; official sources; Eel stays the UI | **Recommend** |
| D. Wikipedia-only “writer + critic” with no second source | Cheap and offline-friendly; thinner than the tutorial | Fallback when search extras are missing |

## 5. Approval needed

Please confirm:

1. **Approach C** (native four-stage tool, no LangChain / Streamlit / open scrape).
2. Whether **optional Tavily** (`TAVILY_API_KEY` in `.env`) is wanted, or Wikipedia +
   official RSS is enough for v1.
3. Whether a successful run should **auto-save a note**, or only when the user says
   `… and note it`.
4. Any transcript / screenshots if you want spoken details captured later.

Approved and implemented: approach C, Wikipedia + official RSS, notes only when asked.

### What landed

- `ultron/research/sources.py` — Wikipedia REST + official RSS; `allowed_source_url`
- `ultron/research/pipeline.py` — search → read (official extracts) → writer → critic
- `DeepResearch` tool (`deep_research`), phrases, `research.include_rss` / `max_sources`
- Activity lines per stage; spoken reply is a short briefing plus the critic score
- Tests in `tests/test_research_pipeline.py` and router phrase cases
