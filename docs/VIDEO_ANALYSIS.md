# ULTRON 2.0 — Video analysis

**Status: A approved (2026-10-24). Decision: D-033.**

Second process only. Native `plan_trip` is unchanged.

Video: [Build a Full Multi Agent AI App with MCP, Groq, LangGraph, Database & FastAPI](https://youtu.be/LZAGlCqmhZQ)
(`LZAGlCqmhZQ`). This is **not** a NetHyTech / Jarvis video, **not** Sheryians
research (`P22qI2RnNjA`) or video-assistant (`xlYJhtL0qbQ`), **not** Euron water
(`pEiq3sI8dYQ`), **not** AI Career Lab LangGraph research (`fPQ-XjVr26E`), and
**not** the later DSwithBappy HITL video (`BM39OouLNsM`).

The feature being taught is **TripMate with MCP tool servers**: a FastAPI web app
where LangGraph agents call hotel / flight / weather tools through MCP, Groq is the
LLM, and PostgreSQL holds conversation state.

The HITL / supervisor / guardrails design record for `BM39OouLNsM` is now at
[`VIDEO_TRIPMATE_HITL_ANALYSIS.md`](VIDEO_TRIPMATE_HITL_ANALYSIS.md) and
[`TRIPMATE_HITL_INTEGRATION_PLAN.md`](TRIPMATE_HITL_INTEGRATION_PLAN.md).

I did **not** watch this video. Claims below are only from the sources in §1.

---

## 1. Evidence

| # | Source | How accessed | Confidence | Notes |
|---|--------|--------------|------------|-------|
| V1 | YouTube oEmbed | `https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=LZAGlCqmhZQ&format=json` | High | Title; channel **DSwithBappy** (`@dswithbappy`) |
| V3 | Public description / chapter list (indexed copies of the watch page, including Zolotube) | Same title; published **9 Jul 2026**; chapters and truncated GitHub URL | High for chapters and stack list | Official YouTube watch page returned **HTTP 403**; official `timedtext` was **not** fetched |
| L1 | Instructor LinkedIn post (Boktiar Ahmed, 9 Jul 2026) | Same bullet list as V3 | High that V3 matches the creator’s own copy | Marketing wording only |
| S1 | Instructor repo [entbappy/TripMate-AI-Using-MCP](https://github.com/entbappy/TripMate-AI-Using-MCP) | README, `requirements.txt`, `custom_weather_mcp_server.py`, repo file list | High for files, keys, MCP wiring, and HTTP API | MIT. Created 2026-07-09 (same day as V3). Description GitHub link was truncated to `TripMate-…`; this is the matching repo |

**Not accessed:** official YouTube `timedtext`; the YouTube watch-page spoken walkthrough
(403); a live FastAPI demo; `mcp_client.py` / `backend.py` line-by-line beyond the
README’s own description of them.

---

## 2. What the tutorial actually builds

**Verified from V1:** title is *Build a Full Multi Agent AI App with MCP, Groq,
LangGraph, Database & FastAPI*. Channel: DSwithBappy.

**Verified from V3:** chapters:

| Timestamp | Chapter |
|---|---|
| `00:00:00` | Introduction & Overview |
| `00:04:44` | Architecture Overview |
| `00:09:43` | Build MCP Client & Remote MCP Server for Hotel Agent |
| `00:45:51` | Build MCP Client & Local MCP Server for Flight Agent |
| `01:09:43` | Build MCP Client & Custom MCP Server for Weather Agent |
| `01:29:38` | Building & Testing the Agent |

That is a long tutorial (last chapter starts at 1h 29m). Exact total duration was
not independently measured.

**Verified from V3 + L1:** the spoken/marketing list is: what multi-agent apps are;
how MCP works with agents; Groq with LangGraph; LangGraph workflows; PostgreSQL;
a FastAPI backend; an end-to-end agentic app.

**Verified from S1 (README + files):** user-facing product is still TripMate: type a
trip request, get flights + hotels + weather + a day-by-day itinerary via a browser
UI at `http://127.0.0.1:8000/`. Example API body: `Plan a 3-day trip to Tokyo with
a budget of $1200`.

S1 MCP wiring (README):

| Lane | Transport | Backend |
|---|---|---|
| Hotels | Remote MCP `https://mcp.tavily.com/mcp/` | Tavily |
| Flights | Local stdio `uvx aviationstack-mcp` | AviationStack |
| Weather | Custom local MCP `custom_weather_mcp_server.py` | OpenWeather (`OPENWEATHER_API_KEY`) |

Helpers named in the README: `tavily_mcp_search`, `aviation_mcp_call`,
`weather_mcp_search`, `forecast_mcp_search`, `extract_destination` in `mcp_client.py`.
`backend.py` is the LangGraph workflow. `app.py` is FastAPI.

**Verified from S1 `custom_weather_mcp_server.py`:** FastMCP tools `get_current_weather`
and `get_forecast` call `https://api.openweathermap.org/data/2.5/weather` and
`/forecast`. This is an official OpenWeather API (key required), not a scrape.

**Verified from S1 `requirements.txt`:** `langgraph==1.2.2`, `langchain==1.3.2`,
`langchain-groq==1.1.3`, `fastapi==0.136.3`, `langchain-mcp-adapters==0.3.0`,
`mcp==1.28.1`, `langgraph-checkpoint-postgres==3.1.0`, `psycopg[binary]==3.3.4`.

**Required secrets (S1 README `.env`):** `DATABASE_URL`, `GROQ_API_KEY`,
`AVIATIONSTACK_API_KEY`, `TAVILY_API_KEY`, `OPENWEATHER_API_KEY`, plus
`DEFAULT_ORIGIN_IATA=DAC`.

S1 does **not** claim it books tickets.

---

## 3. Feature matrix

| Feature | Evidence | Technical requirements | ULTRON integration | Complexity | Acceptance test | Label |
|---|---|---|---|---|---|---|
| Hotel agent via remote Tavily MCP | V3 `00:09:43`; S1 README | Tavily key + MCP HTTP | Already: OSM hotels + optional Tavily **HTTP** in `ultron/travel/sources.py` | High if MCP; none if keep native | `plan hotels in jaipur` lists named stays | Verified from V3 + S1 |
| Flight agent via local AviationStack MCP | V3 `00:45:51`; S1 README | AviationStack key + `uvx` | Already: OSM airports + optional AviationStack **HTTP** | High if MCP; none if keep native | `plan a trip from delhi to jaipur` names DEL / JAI | Verified from V3 + S1 |
| Weather agent via custom MCP + OpenWeather | V3 `01:09:43`; S1 weather file | OpenWeather key + MCP process | Already: `get_weather` / Open-Meteo (no key) | High if MCP; none if keep native | `weather in jaipur` / trip weather lane | Verified from V3 + S1 |
| LangGraph + Groq + FastAPI + Postgres | V1 title; S1 requirements | Four required cloud/local services | Conflicts with Eel, Ollama, SQLite (D-003, D-007, D-022) | High | Second app on `:8000` | Verified from V1 + S1 |
| Trip briefing the user can speak | S1 example curl | Destination + days | **Working:** `plan_trip` (D-032) | Done | Phrase → Report card + confirm | Verified from Ultron source |

---

## 4. Repository audit (ULTRON 2.0)

Inspected 2026-10-24. Phases 0–9 plus native deep research, meeting notes, water,
optional research LangGraph, and native `plan_trip` are in the tree.

| Area | Status | Notes |
|---|---|---|
| Entry / panel | Working | `python -m ultron` → Eel `8765`. No FastAPI. |
| Voice STT / TTS | Working | Faster-Whisper + local/Edge TTS. Some trip phrases are missed by STT (`plan a flight`, `planetrip`). |
| Phrase router | Working | Deterministic supervisor. LLM only if no phrase matches. |
| `plan_trip` | Working (tests) | Guard → specialist lanes → draft → confirm. Live Kerala / Jaipur / North America routed on 2026-10-24. |
| Weather | Working | Open-Meteo, no key. |
| Flights / hotels | Working without keys | OpenStreetMap Overpass / Nominatim. Optional Tavily / AviationStack HTTP. **No MCP process.** |
| Memory | Working | SQLite. Not Postgres. |
| LLM | Working | Ollama `qwen3.5:4b` in the last live run. |
| LangGraph | Optional, research only | `.[graph]` + D-030. No travel graph runtime. |
| MCP / FastAPI / Groq / Postgres | Missing (by decision) | No matches under `ultron/` for those imports. |
| Preferred-prompt stack (Tauri, Next, FastAPI) | Not present | Do not replace Eel. |

---

## 5. What is useful vs what must not be copied

Useful **behaviours** (already in Ultron after D-032):

- Hotel / flight / weather specialists on one trip request.
- A day-by-day draft.
- A confirm step.
- Official APIs only (OSM + Open-Meteo; Tavily / AviationStack optional).

Must **not** be copied (D-003, D-007, D-022, D-024, D-026, D-031):

- FastAPI + Jinja second UI.
- Required Groq, Postgres, OpenWeather, Tavily, AviationStack.
- MCP client + three extra processes (`uvx aviationstack-mcp`, weather FastMCP, remote Tavily MCP).
- LangChain / `langchain-mcp-adapters` as the feature runtime.

---

## 6. Recommended Ultron shape

Full options: [`INTEGRATION_PLAN.md`](INTEGRATION_PLAN.md).

**Chosen: A.** Vendor the instructor app under `vendor/tripmate` and start it with
`python -m ultron --tripmate` when `.[tripmate]` and the instructor keys are present.

---

## 7. Unknowns

- Official caption track and spoken walkthrough (watch page 403).
- Exact YouTube duration after `01:29:38`.
- Line-by-line prompts in S1 `backend.py` (README workflow only).
- Whether the live recording used a different origin IATA than `DAC`.
- Whether you want MCP *anyway* as a teaching extra (not recommended).
