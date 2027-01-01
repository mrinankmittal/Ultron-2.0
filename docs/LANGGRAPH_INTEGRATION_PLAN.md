# ULTRON 2.0 — Integration plan (LangGraph research agent)

**Status: implemented (2026-10-24), then extended (same day).** Native analyst personas
on `deep_research` (D-029), plus optional LangGraph Studio and opt-in LangSmith (D-030).
No required OpenAI or Tavily. The Eel panel stays the user UI.

Video: [LangGraph FULL Project Research Agent (step-by-step)](https://youtu.be/fPQ-XjVr26E)
(`fPQ-XjVr26E`). Evidence: [`VIDEO_ANALYSIS.md`](VIDEO_ANALYSIS.md).

The water-intake plan that previously used this filename is at
[`WATER_INTEGRATION_PLAN.md`](WATER_INTEGRATION_PLAN.md).

Labels match the analysis doc:

- **Verified from the tutorial**
- **Verified from source code or documentation**
- **Proposed engineering improvement**
- **Unknown or requiring confirmation**

---

## 1. Feature role inside Ultron

The tutorial’s **user-facing** job is: given a topic, produce a cited multi-section
research report after optional human review.

**Verified from Ultron source:** that job is already `deep_research`
(`ultron/research/pipeline.py` + `ultron/tools/research.py`):

| Tutorial (V2 / S1) | Ultron today |
|---|---|
| Topic string | `deep research {query}` / `full report on {query}` |
| Analyst personas | Not present (one writer, one critic) |
| Studio interrupt to revise analysts | Not present; tool is `Risk.SAFE` and runs immediately |
| Parallel Tavily interviews | Wikipedia REST + official RSS, then one writer |
| Markdown `final_report` | Report card + spoken briefing + critic score |
| `and note it` | Saves the report as a note |
| LangGraph Studio | One Eel panel (D-003) |
| Required OpenAI + Tavily + LangSmith | Local Ollama; Tavily commented in `.env.example` only |

This is **not** a new class of desktop feature (voice, WhatsApp, water, vision).
It is a **second implementation** of research. Duplicating it would fight D-026.

---

## 2. User workflow today (already shipped)

1. Say or type `deep research fusion energy` (or `full report on …`).
2. Tool searches Wikipedia + official RSS, writes a short report, asks the critic.
3. Ultron speaks a briefing; the Report card shows the full markdown.
4. `… and note it` saves the report.

Typed input is never wake-gated. Spoken input follows the session wake gate.

---

## 3. Approach comparison

### A — Port the tutorial stack

Add LangGraph, LangChain, `langchain-openai`, Tavily, LangSmith, and
`langgraph dev` / Studio. Require `OPENAI_API_KEY` and `TAVILY_API_KEY`.
Python 3.12+ (S1) vs Ultron 3.11.

Rejected unless you explicitly want a second process and paid cloud keys.
Conflicts with D-002 (3.11), D-003 (one Eel panel), D-026 (no LangChain),
D-007 (no new required secret).

### B — Native multi-analyst interviews

Re-implement the **roles** (personas → optional confirm → N interview loops →
assemble intro/body/conclusion) with `complete()`, existing Wikipedia/RSS, and
optional Tavily if a key is set. No LangGraph.

This is a large new pipeline: many LLM calls, 2–5+ minutes on `qwen3.5:4b`,
harder timeouts, and a real risk of blocking the voice loop even on the tool
thread. It does **not** reuse LangGraph Studio’s interrupt UX; we would have to
invent a panel flow for “here are three analysts, approve or revise.”

Only choose B if you want that interview theatre and accept the latency.

### C — Do not add a second research agent (recommended)

Keep `deep_research`. Treat this video as a design record, same as we did when
Sheryians’ LangChain research video became native four stages (D-026).

Optional extras, **only if you name them**:

| Extra | What it would add | Cost |
|---|---|---|
| C1 confirm | Panel confirm before a deep research run (treat it as consequential) | Small |
| C2 Tavily opt-in | If `TAVILY_API_KEY` is set, add official Tavily hits next to Wikipedia/RSS | Medium; paid key; D-026 already allowed this later |
| C3 persona line | One `complete()` that names 2–3 focus angles in the spoken briefing | Small; still one writer |

No extra: C as “document and stop.”

**Recommendation: C with no extras.** The tutorial’s novel parts are LangGraph
pedagogy and cloud parallelism, not a missing Ultron capability.

---

## 4. If C is approved (no extras)

### Files

| Action | File |
|---|---|
| Already done | `docs/VIDEO_ANALYSIS.md` (this video) |
| Already done | this plan |
| Already done | water docs renamed to `VIDEO_WATER_ANALYSIS.md` / `WATER_INTEGRATION_PLAN.md` |
| After approval | `docs/DECISIONS.md` D-029: decline LangGraph port |
| After approval | One line in `docs/IMPLEMENTATION_PLAN.md` pointing here |

No new Python modules, dependencies, settings, or phrases.

### Acceptance

1. `deep research {topic}` still produces a report on the panel.
2. No `langgraph` / `langchain` import in `ultron/`.
3. No new required API key.
4. Water, meeting notes, and wake-once behaviour unchanged.

---

## 5. If B is approved instead

This section is a sketch only. It would be redesigned in a second pass.

- New `ultron/research/analysts.py` + extend `pipeline.py`.
- Phrase `deep research {query} with {n} analysts` or a setting
  `research.max_analysts` (default 2, max 3).
- Optional confirm listing persona names (`Risk.CONSEQUENTIAL` or a dedicated
  gate).
- Sources stay Wikipedia + RSS; Tavily only with a key (C2).
- Timeout ≥ 180 s; `complete()` already has a 60 s floor.
- Tests: persona parse, confirm cancel, missing model, no Tavily without key,
  existing `deep research photosynthesis` still works.
- Hardware: expect several minutes and a hot 4B model; do not load a second LLM.

Do **not** start B in this pass.

---

## 6. Dependencies

**Approach C:** none.

**Approach A:** LangGraph, LangChain, OpenAI, Tavily, LangSmith — not proposed.

**Approach B:** none required; optional `TAVILY_API_KEY` only.

---

## 7. CPU, RAM, GPU, latency

| Path | Cost | Label |
|---|---|---|
| Current `deep_research` | Two local `complete()` calls (writer + critic); typically under two minutes when warm | Verified from Ultron testing docs |
| Tutorial on gpt-4o, 2 analysts | Many cloud calls; Studio demo is minutes | Verified from the tutorial |
| Native B on `qwen3.5:4b` | 15–30 local chats; likely several minutes; Whisper already on the 8 GB GPU | Proposed |

---

## 8. Privacy and security

**Proposed** unless noted.

- Do not paste OpenAI / Tavily / LangSmith keys into the tree.
- Do not scrape open web (D-024). Tavily is an official API **if** you opt in.
- Do not execute model-generated code or shell from a research graph.
- Reports stay drafts (same as today’s critic).

---

## 9. Tests (C)

No new tests if no code changes. After D-029, run
`pytest tests/test_research_pipeline.py tests/test_router.py -q` to confirm no
regression from doc-only work. Report actual results then.

---

## 10. Missing information

None of these block approach C.

| Gap | Impact | Needed only if |
|---|---|---|
| Official caption track | V2 spoken walkthrough is enough | Word-for-word quotes |
| Chapter list | Docs only | — |
| Whether S1 search is Tavily-only | B would follow Ultron sources first | You choose B |
| Your Tavily key | Unused in C | You choose C2 or A |

---

## 11. Conflicts with existing decisions

| Decision | Tutorial | Ultron choice under C |
|---|---|---|
| D-002 Python 3.11 | S1 wants 3.12+ | Keep 3.11 |
| D-003 one Eel panel | LangGraph Studio | No Studio |
| D-007 secrets | Three required cloud keys | No new required key |
| D-024 official APIs | Tavily + WikipediaLoader | Keep Wikipedia REST + RSS |
| D-026 no LangChain | Full LangGraph port | Keep native `deep_research` |

Least disruptive solution: **C**.

---

## 12. Approval

**Chosen: native C3 + structured sections** (approved as “implement it”, 2026-10-24).

What shipped:

- One extra `complete()` that names 2–3 analyst personas (fallback if parse fails).
- Writer prompt covers intro + per-analyst insights + conclusion + sources.
- Phrase `deep research {query} with {n} analysts` (and `and note it`).
- `[research] max_analysts` (default 2; `1` skips the planner call).
- Panel Report card lists analysts above the critic notes.

What did **not** ship (still out of scope):

- Required OpenAI or Tavily.
- Per-analyst interview loops (full B).
- Confirm-before-research (C1).
- Replacing the Eel panel with Studio.

Added after the first pass (user request):

- `.[graph]` extra, `ultron/research/graph.py`, `langgraph.json`
- `python -m ultron --research-studio`
- Opt-in LangSmith (`research.langsmith` + `LANGSMITH_API_KEY`)

## 13. Files changed

| File | Change |
|---|---|
| `ultron/research/analysts.py` | Persona parse, fallbacks, clamp |
| `ultron/research/pipeline.py` | `analysts` stage + writer headings |
| `ultron/tools/research.py` | `max_analysts` arg; timeout 180 s |
| `ultron/tools/factory.py` | Pass `settings.research.max_analysts` |
| `ultron/config.py` / `config.example.toml` | `research.max_analysts` |
| `ultron/router/phrases.py` / `workflows.py` | `with {n} analysts` |
| `ultron/app.py` | Analysts on the Report card |
| `tests/test_research_pipeline.py` | Parse, fallback, skip, routing |

## 14. Acceptance (this pass)

1. `deep research {topic}` still produces a report; spoken line mentions analyst viewpoints.
2. `deep research {topic} with 3 analysts` sets `max_analysts=3`.
3. `research {topic}` is still the short Wikipedia briefing.
4. No `langgraph` / `langchain` import in `ultron/research/`.
5. No new required API key.
6. Planner failure uses fallback personas and still writes the report.
7. `max_analysts=1` skips the planner call.
