# ULTRON 2.0 — Integration plan (TripMate MCP / FastAPI app)

**Status: A approved (2026-10-24). Decision: D-033.**

Vendored under `vendor/tripmate`. Launch: `python -m ultron --tripmate`.
Ultron `plan_trip` is unchanged.

Video: [Build a Full Multi Agent AI App with MCP, Groq, LangGraph, Database & FastAPI](https://youtu.be/LZAGlCqmhZQ)
(`LZAGlCqmhZQ`). Evidence: [`VIDEO_ANALYSIS.md`](VIDEO_ANALYSIS.md).

The HITL video plan (`BM39OouLNsM`) is at
[`TRIPMATE_HITL_INTEGRATION_PLAN.md`](TRIPMATE_HITL_INTEGRATION_PLAN.md).

Labels match the analysis doc:

- **Verified from the tutorial** (V1 / V3 / L1)
- **Verified from source code or documentation** (S1 / Ultron)
- **Proposed engineering improvement**
- **Unknown or requiring confirmation**

---

## 1. Feature role inside Ultron

The tutorial’s **user-facing** job is: given a trip request, return flights, hotels,
weather, and a day-by-day plan.

**Verified from S1:** that job is implemented as FastAPI + LangGraph + MCP + Groq +
Postgres. Hotel MCP → Tavily; flight MCP → AviationStack; weather MCP → OpenWeather.

**Verified from Ultron source:** `plan_trip` already does the same job on the Eel
panel (D-032): Open-Meteo weather, OpenStreetMap airports and hotels, optional official
Tavily / AviationStack HTTP, one Ollama draft, confirm. No booking. No MCP process.

This video is a **transport and hosting lesson** (how to wrap those lookups in MCP and
serve them from FastAPI), not a missing desktop feature.

---

## 2. Approaches

### A — Vendor the tutorial stack

Copy [entbappy/TripMate-AI-Using-MCP](https://github.com/entbappy/TripMate-AI-Using-MCP)
into this repo. Run FastAPI on `:8000` beside Ultron. Requires `GROQ_API_KEY`,
`DATABASE_URL`, `TAVILY_API_KEY`, `AVIATIONSTACK_API_KEY`, `OPENWEATHER_API_KEY`,
and `uvx`.

| | |
|---|---|
| Pros | Closest to the video |
| Cons | Second UI (D-003); five required secrets (D-007); Postgres (D-022); LangChain + MCP (D-026, D-031); OpenWeather duplicates Open-Meteo |
| Verdict | Reject unless you explicitly want a second app |

### B — MCP client inside Ultron `plan_trip`

Keep the Eel panel. Replace `ultron/travel/sources.py` HTTP/OSM calls with
`langchain-mcp-adapters` talking to Tavily MCP, `aviationstack-mcp`, and a vendored
weather MCP server.

| | |
|---|---|
| Pros | Same spoken feature; “uses MCP” like the title |
| Cons | Extra processes; keys become required for those lanes; LangChain adapters; weather would *lose* the no-key Open-Meteo path unless both stay |
| Verdict | Only if you insist on MCP as a teaching extra |

### C — Do not port (recommended)

Do not add FastAPI, MCP servers, Groq, OpenWeather, or Postgres from this video.

Keep using `plan_trip` as shipped (D-032). Record that `LZAGlCqmhZQ` is the MCP
hosting chapter of TripMate, not a new Ultron product.

Optional later (only if you ask): add the live-session phrase misses
(`plan a flight to {place}`, `want you to` leader). That is STT/router polish, not
this video’s MCP stack.

---

## 3. Recommended choice

**A was chosen.** The instructor FastAPI/MCP/Groq/Postgres app is vendored as a
second process. Native `plan_trip` remains the default Ultron path.

---

## 4. Files shipped for A

| File | Change |
|---|---|
| `vendor/tripmate/` | MIT copy of the instructor repo + `ULTRON.md` |
| `ultron/tripmate_host.py` | Checks extra + keys, then `uvicorn app:app` |
| `ultron/cli.py` | `--tripmate` |
| `pyproject.toml` | optional `.[tripmate]` extra |
| `tests/test_tripmate_vendor.py` | Vendor present; native travel stays import-clean |

---

## 5. Risks

| Risk | Mitigation |
|---|---|
| Second UI / second process | Opt-in `--tripmate` only; default is still Eel |
| Required cloud keys | Required only for `--tripmate`; `plan_trip` stays no-key |
| MCP process leftover on Stop | Stop the FastAPI process (`Ctrl+C`); Ultron Stop does not own it |
| Duplicate weather | Open-Meteo in Ultron; OpenWeather only in the vendored app |
| Unofficial booking scrape | Neither app books |

---

## 6. Acceptance (A)

1. `vendor/tripmate/app.py` exists with the instructor MIT license.
2. `python -m ultron --tripmate` without `.[tripmate]` or keys exits 1 and explains.
3. `ultron/travel` still has no FastAPI / MCP / Groq / Postgres imports.
4. `python -m pytest` stays green without installing `.[tripmate]`.
