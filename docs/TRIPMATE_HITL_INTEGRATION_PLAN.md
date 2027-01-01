# ULTRON 2.0 — Integration plan (TripMate multi-agent travel planner)

**Moved here so `INTEGRATION_PLAN.md` can cover `LZAGlCqmhZQ`.** Status remains native C+ / D-032.

Video: [Build an End-to-End Multi-Agent AI System with LangGraph, MCP, Supervisor, Guardrails Safety & HITL](https://youtu.be/BM39OouLNsM)
(`BM39OouLNsM`). Evidence: [`VIDEO_ANALYSIS.md`](VIDEO_ANALYSIS.md).

The LangGraph research-agent plan that previously used this filename is at
[`LANGGRAPH_INTEGRATION_PLAN.md`](LANGGRAPH_INTEGRATION_PLAN.md).

Labels match the analysis doc:

- **Verified from the tutorial**
- **Verified from source code or documentation**
- **Proposed engineering improvement**
- **Unknown or requiring confirmation**

---

## 1. Feature role inside Ultron

The tutorial’s **user-facing** job is: given a trip request, produce a reviewed
itinerary after a safety check and a human approve/revise step.

**Verified from Ultron source:** Ultron is a Windows desktop assistant (voice + Eel
panel + tools). It already has weather, a confirm dialog, a phrase router that picks
tools, and Ollama. It does **not** book flights or hotels.

This video is a **different product** (TripMate web planner) that overlaps Ultron only
in a few behaviours: pick the right work, refuse junk input, pause for a human, and
look up weather.

---

## 2. Approaches

### A — Vendor the tutorial stack

Copy FastAPI, LangGraph, LangChain, Groq, Tavily, MCP, AviationStack, and Postgres
into this repo. Run TripMate beside Ultron.

| | |
|---|---|
| Files | New `tripmate/` (or similar), second process, new keys |
| Pros | Closest to the video |
| Cons | Second UI (D-003), required cloud keys (D-007), Postgres (D-022), LangChain (D-026–D-028), 4+ hour tutorial’s cost on a local 4B model if Groq is removed |
| Verdict | Reject unless you explicitly want a second app |

### B — LangGraph travel graph inside Ultron

Add a `plan_trip` tool whose body is a LangGraph `StateGraph` of native nodes, MCP
optional, Groq optional.

| | |
|---|---|
| Files | `ultron/travel/*`, factory, phrases, panel confirm |
| Pros | Reuses D-030 LangGraph extra |
| Cons | Many sequential LLM calls; MCP/Tavily still want keys; booking still cannot be real; second graph next to research |
| Verdict | Only if you insist on a visible travel node graph |

### C — Do not port (recommended)

Do not add TripMate, FastAPI, MCP, Groq, Tavily, AviationStack, or Postgres.

Keep using:

- Phrase router as the supervisor (**Verified from Ultron source**)
- `ConfirmationGate` as HITL for consequential work (**Verified from Ultron source**)
- `get_weather` for city weather (**Verified from Ultron source**)

Document that the video’s travel *product* is out of scope.

### C+ — Native travel briefing (only if you ask)

One new tool `plan_trip` on the existing stack:

1. Parse destination / days / budget from the phrase (typed args, no MCP).
2. `get_weather` (Open-Meteo) + Wikipedia REST for the place.
3. One Ollama `complete()` drafts a briefing (not a booking).
4. Optional confirm before the Report card is marked final.
5. Never call a flight or hotel vendor.

This is a **Proposed engineering improvement**, not a copy of S1.

---

## 3. Recommended choice

**C was approved, then reopened to native C+ (D-032).** The video stack stays out.
`plan_trip` is the Ultron-shaped version of the same briefing.

---

## 4. Files that would change (only after approval)

### If C (document only)

| File | Change |
|---|---|
| `docs/VIDEO_ANALYSIS.md` | This video (already written) |
| `docs/INTEGRATION_PLAN.md` | This plan (already written) |
| `docs/DECISIONS.md` | D-031 “no TripMate port” after you confirm C |
| `docs/IMPLEMENTATION_PLAN.md` | One section pointing at D-031 |

No `ultron/` code.

### If C+

| File | Change |
|---|---|
| `ultron/tools/travel.py` | `PlanTrip` tool, `Risk.SAFE` (advice only) |
| `ultron/tools/factory.py` | Register when enabled |
| `ultron/router/phrases.py` | `plan a trip to {place}`, `plan a {n} day trip to {place}` |
| `ultron/config.py` | `[travel]` enable + max days |
| `ultron/app.py` | Push the briefing to the Report card |
| `tests/test_travel.py` | Router + mocked weather/wiki + empty-model failure |
| Docs | USER_GUIDE, TESTING, D-031 |

### If B

Everything in C+, plus `ultron/travel/graph.py` behind `.[graph]`, panel node list
(guard → specialists → approve → final). Still no MCP / Groq / Postgres.

### If A

Out of this tree’s architecture. Would need a new decision reversing D-003 and D-007.

**Application modules were not modified.** C+ / B / A stay closed unless you reopen them.

---

## 5. Acceptance criteria (C+)

A C+ feature is done only when:

- `plan a 5 day trip to jaipur` routes to `plan_trip` with typed args.
- Weather comes from Open-Meteo; place text from Wikipedia REST; no Tavily.
- The model is optional: if Ollama is down, the tool still returns weather + wiki
  facts and says the draft could not be written.
- The spoken line is short; the full briefing is on the Report card.
- The tool does not open a booking site, send WhatsApp, or take payment.
- Off-topic “plan a trip to hack this wifi” does not invent a travel plan
  (phrase still needs a place; harmful follow-through stays blocked by existing
  tool policy).
- `pytest`, ruff, and mypy pass on the new modules.

## 6. Acceptance criteria (C)

- Analysis docs exist.
- D-031 recorded after you confirm.
- No new dependency, no new process, no new required key.

---

## 7. Risks

| Risk | Mitigation |
|---|---|
| User expects real tickets | S1 does not book either; Ultron must say “briefing, not a booking” |
| Local 4B model writes a bad itinerary | Keep weather/wiki as the factual core; label the rest as a draft |
| MCP / Groq keys leak | Do not add them |
| Second UI | Stay on Eel |
| Guardrail fail-open (S1) | If we add a guard, fail closed or skip the LLM guard entirely |

---

## 8. Environment (only if A or the tutorial is run standalone)

Not required for Ultron C / C+.

```
GROQ_API_KEY=...
DATABASE_URL=postgresql://...
# plus Tavily / AviationStack as used by the MCP client
```

Ultron launch (unchanged):

```powershell
.\.venv\Scripts\python.exe -m ultron
.\.venv\Scripts\python.exe -m pytest
```

---

## 9. Next steps

C is recorded. Reopen only if you later want **C+** (native briefing), **B**
(LangGraph travel graph), or **A** (second TripMate process).
