# ULTRON 2.0 — Integration plan (water intake)

**Status: approach C implemented (2026-10-24).** This file remains the design record.

Video: [AI Agent for Tracking Daily Water Intake](https://youtu.be/pEiq3sI8dYQ) (`pEiq3sI8dYQ`).
Evidence and tutorial breakdown: [`VIDEO_ANALYSIS.md`](VIDEO_ANALYSIS.md).

This plan maps the **verified** tutorial behaviour (log ml → SQLite → short hydration
sentence → read history) onto ULTRON 2.0. It does not start a second assistant, a second
UI, or a second database.

Labels match the analysis doc:

- **Verified from the tutorial**
- **Verified from source code or documentation** (Ultron repo, or unofficial student copies)
- **Proposed engineering improvement**
- **Unknown or requiring confirmation**

---

## 1. Feature role inside Ultron

A **personal daily hydration log**, reachable by voice and by the typed panel, using the
same tool registry as notes and reminders.

| | Tutorial (verified) | Ultron v1 (proposed) |
|---|---|---|
| Who | `user_id` string | The one person at this machine |
| How they enter data | FastAPI JSON or Streamlit form | “I drank 250 ml” / “maine do glass pani piya” / typed equivalent |
| Where it is stored | `water_tracker.db` | Existing `%LOCALAPPDATA%\Ultron_2.0\ultron.db` |
| Feedback | GPT-4 via LangChain | Rule-based status always; optional Ollama `complete()` polish |
| History | All rows for a user id + Streamlit chart | Spoken today-total; optional recent list |
| Alerts | Mentioned, not built | Existing `create_reminder` phrases; no new scheduler |
| Off switch | None | `[water] enabled = false` leaves core assistant unchanged |

This is a **wellness counter**, not a medical device.
**Proposed engineering improvement:** every spoken analysis stays generic (“you are at
X of a Y ml goal”) and never claims to diagnose or prescribe.

---

## 2. User workflow (v1)

1. User says or types a log phrase (`I drank 300 ml`, `log 2 glasses of water`).
2. Router emits `log_water` with a validated amount and unit.
3. Tool converts to millilitres, rejects out-of-range values, inserts one row, sums
   **today** in the local timezone.
4. Tool speaks: amount just logged, today’s total, goal, and a short status.
5. If `[water] llm_feedback = true` and `complete()` is wired, that status may be
   rewritten into one spoken sentence. On timeout or `ProviderError`, the rule text is
   spoken unchanged.
6. `how much water have I had` / `water status` runs `water_status` (read-only).
7. `remind me to drink water in 30 minutes` already hits `create_reminder` — no new tool.

No panel confirm. Logging 250 ml is `Risk.LOCAL_ACTION`, same class as creating a note.
Shutdown / restart stay confirm-gated.

Typed panel input stays **wake-ungated** (existing rule). Spoken input follows the
existing wake gate when `voice.wake_word` is on.

---

## 3. Approach comparison

### A — Port the tutorial stack

Add FastAPI, Uvicorn, Streamlit, LangChain, `langchain-openai`, pandas, and a required
`OPENAI_API_KEY`. Run Uvicorn + Streamlit beside Eel.

Rejected unless you explicitly want a second window and a cloud key for this feature.
Conflicts with D-003 (one Eel panel), D-022 (one SQLite file), D-026 / D-027 (no
LangChain), D-007 (secrets only when the user opts into cloud LLM).

### B — Hybrid

Keep Ultron’s voice loop; POST to a vendored FastAPI `log-intake` and read
`water_tracker.db`.

Still a second process, a second DB, and a GPT-4 dependency. More moving parts than the
feature needs.

### C — Native tools (recommended)

Copy the tutorial’s **roles** only:

| Tutorial role | Ultron module |
|---|---|
| `log_intake` / `get_intake_history` | `Store.log_water` / `Store.water_today` |
| `WaterIntakeAgent.analyze_intake` | `ultron/tools/water.py` rule status + optional `complete()` |
| FastAPI routes | Phrase router → registry |
| Streamlit dashboard | Existing activity feed + spoken reply |
| `logger.py` | Existing structured logging + tool audit |
| Alert “next level” | Existing reminders |

No new third-party packages. No new process. Works offline.

**Chosen: C** (approved 2026-10-24). Same pattern as D-026 (deep research) and D-027
(meeting notes). Decision: D-028.

---

## 4. Modules and interfaces

### 4.1 New SQLite migration

`ultron/memory/migrations/003_water.sql`

```sql
CREATE TABLE IF NOT EXISTS water_intake (
    id INTEGER PRIMARY KEY,
    intake_ml INTEGER NOT NULL,
    logged_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS water_intake_logged
    ON water_intake (logged_at, id);
```

No `user_id`. Ultron is single-user.
**Proposed engineering improvement** vs the tutorial’s four-column table.

`logged_at` is a Unix timestamp (consistent with notes / reminders), not a `YYYY-MM-DD`
text column. “Today” is computed in the tool with `datetime.now().astimezone()`.

`Database` already applies numbered `*.sql` files once (`ultron/memory/db.py`). Existing
test `test_migrations_are_applied_once` currently expects ids `[1, 2]` and **must** be
updated to `[1, 2, 3]`.

### 4.2 Store

Add to `ultron/memory/store.py` (same file that already owns notes / tasks / reminders):

| Method | Behaviour |
|---|---|
| `log_water(intake_ml: int, logged_at: float) -> WaterEntry` | Insert; return the row |
| `water_between(start: float, end: float) -> list[WaterEntry]` | Inclusive-start, exclusive-end |
| `water_total(start: float, end: float) -> int` | `SUM(intake_ml)` or 0 |
| `list_water(limit: int) -> list[WaterEntry]` | Newest first, for the Data card later |

`Store.summary()` and `Store.clear()` gain a `water` key so the Data page can wipe logs
the same way it wipes notes.

`WaterEntry` is a frozen dataclass: `id`, `intake_ml`, `logged_at`.

### 4.3 Tools

New file `ultron/tools/water.py`.

```
LogWaterArgs
  amount: int          # 1 … max depending on unit
  unit: "ml" | "glass" | "liter" = "ml"

WaterStatusArgs
  (empty)
```

| Tool | Risk | Timeout | Result |
|---|---|---|---|
| `log_water` | `LOCAL_ACTION` | 20 s (60 s if LLM polish is on) | Insert + today’s sum + spoken status |
| `water_status` | `SAFE` | 20 s | Today’s sum + goal + spoken status; no write |

Conversion (**proposed**):

| Unit | Millilitres |
|---|---|
| `ml` | `amount` |
| `glass` | `amount * water.glass_ml` (default 250) |
| `liter` | `amount * 1000` |

Validation (**proposed**):

- After conversion, `1 <= intake_ml <= water.max_ml_per_log` (default 3000).
- Reject 0, negative, and non-integers at the pydantic boundary.
- A single log of 4000 ml is refused with a spoken reason, not inserted.

Daily analysis uses **today’s sum after the insert**, not the last sip.
That fixes the tutorial prompt bug (verified from the tutorial: `analyze_intake`
receives only `request.intake_ml`).

Rule status (**proposed**, always computed):

| Today / goal | Spoken band |
|---|---|
| 0 | nothing logged yet |
| `< 50%` | low |
| `< 100%` | on track |
| `>= 100%` | goal reached |
| `> 150%` | well past the goal (no medical warning) |

Optional LLM polish: one `complete(system, user)` call with the **numbers already
computed**. The model may rephrase; it must not invent a different total. If the
returned text is empty, times out, or raises, keep the rule sentence.

System prompt sketch (not executed until implementation):

> You are Ultron, speaking out loud. The user just logged water. Use only the
> millilitre numbers given. One or two short sentences. No diagnosis. No bullet list.

### 4.4 Phrases

Add to `ultron/router/phrases.py`. Longer templates first (existing router rule).

English (proposed):

- `i drank {n} ml` / `i drank {n} milliliters` / `i drank {n} millilitres`
- `log {n} ml of water` / `log {n} milliliters of water`
- `i drank {n} glasses` / `i drank {n} glasses of water` / `i had {n} glasses of water`
- `i drank {n} liters` / `i drank {n} litres` / `i drank {n} liter of water`
- `how much water have i had` / `how much water did i drink` / `water status`
- `hydration status` / `whats my water intake` / `whats my daily water`

Hinglish / Hindi (proposed):

- `maine {n} ml pani piya` / `maine {n} glass pani piya`
- `aaj kitna pani piya` / `pani kitna hua`

`heard.py` token fixes if needed after the first live STT pass (`drank`/`drunk`,
`milliliter`, `pani`). **Unknown until a microphone run.**

Collision check (verified from Ultron source): existing phrases use `{n}` for volume,
seek, and reminders. None start with `i drank` or `maine`. `remind me to drink water
in {n} minutes` already maps to `create_reminder` and must stay that way.

### 4.5 Configuration

New settings block. No new secret.

```toml
[water]
enabled = true
goal_ml = 2000
glass_ml = 250
max_ml_per_log = 3000
llm_feedback = true
```

| Key | Default | Meaning |
|---|---|---|
| `enabled` | `true` | When false, factory omits both tools; phrases miss and fall through to the LLM |
| `goal_ml` | `2000` | Daily target. Matches the tutorial’s “average adult” demo at 2000 ml and S1/S2 READMEs |
| `glass_ml` | `250` | Voice “glass” size |
| `max_ml_per_log` | `3000` | Per-row clamp |
| `llm_feedback` | `true` | If true **and** `complete` is available, polish the sentence |

Env overrides follow D-007: `ULTRON_WATER__GOAL_ML=2500`.
`.env.example` gets commented placeholders only. No `OPENAI_API_KEY` is added for this
feature. The existing optional cloud LLM key remains the only cloud credential.

2000 ml is a **configurable default**, not a medical recommendation.
The tutorial model also quoted 2000–2500 (women) and 2500–3700 (men)
(verified from the tutorial). Ultron will not hard-code sex-specific ranges in v1.

### 4.6 Factory and assistant wiring

`ultron/tools/factory.py`: if `store is not None` and `settings.water.enabled`, append
`LogWater` and `WaterStatus` with `complete=complete` and the water settings.

`build_registry` already receives `store` and `complete`. No new `app.py` service.
No new thread. No new event type required for v1 (the tool result already becomes
`Reply` + activity).

### 4.7 Optional v1 extras (off unless you ask)

| Extra | Why it is optional |
|---|---|
| Data-card list of water rows | Needs a small `export()` / UI addition; not needed to speak totals |
| Recurring “drink water” reminder | Tutorial outro only; one-shot `create_reminder` already works |
| Panel chart | Would pull Chart.js or similar into the Eel page for little gain |
| Sex-specific or weight-based goals | Not in the typed tutorial code; model ad-lib only |
| Multi-user `user_id` | Wrong model for this desktop |

---

## 5. Existing components to reuse

**Verified from Ultron source.**

- `Tool` / `ToolArgs` / `ToolResult` / `Risk` / `Registry` / `Runner`
- `Store` + `Database` + numbered migrations
- `app.complete()` (already 60 s floor) and `LLMProvider.chat`
- Phrase table + `{n}` slot + transliteration / squash
- `CreateReminder` + `Scheduler` + toast
- Structured logging and `AuditLog`
- Eel activity feed (tool `message` is already shown and spoken)
- Config precedence (CLI > env > `.env` > `config.toml` > defaults)

Do **not** reuse or add: FastAPI, Streamlit, LangChain, pandas, a second SQLite file,
SQLAlchemy, LlamaIndex, a dedicated OpenAI key.

---

## 6. Files

### Create (after approval)

| File | Role |
|---|---|
| `ultron/memory/migrations/003_water.sql` | Table + index |
| `ultron/tools/water.py` | Tools, conversion, rule status, optional `complete()` |
| `tests/test_water.py` | Unit tests listed in §11 |

### Modify (after approval)

| File | Change |
|---|---|
| `ultron/memory/store.py` | `WaterEntry` + log/sum/list/clear/summary |
| `ultron/tools/factory.py` | Register tools when enabled |
| `ultron/config.py` | `WaterSettings` on `Settings` |
| `config.example.toml` | `[water]` block |
| `.env.example` | Commented `ULTRON_WATER__*` lines |
| `ultron/router/phrases.py` | Log + status phrases |
| `ultron/router/heard.py` | Token fixes only if tests or a live pass need them |
| `tests/test_memory.py` | Migration ids `[1, 2, 3]`; store round-trip |
| `tests/test_config.py` | Default / override for `[water]` |
| `tests/test_router.py` or phrase tests | New utterances route |
| `docs/ARCHITECTURE.md` | One layout line + tool row |
| `docs/DECISIONS.md` | D-028 after implementation |
| `docs/TESTING.md` / `docs/USER_GUIDE.md` / `README.md` | Usage + limits |
| `docs/VIDEO_ANALYSIS.md` / this file | Mark implemented |

### Do not touch

Voice loop, WhatsApp, research pipeline, media-intel, wake gate, confirm dialog for
power, orb/gestures, Playwright browser session.

---

## 7. Dependencies and versions

**None.** The tutorial’s FastAPI / LangChain / Streamlit / pandas / GPT-4 stack is
intentionally not added.

Runtime needs that already exist:

- Python 3.11 in `.venv`
- SQLite via stdlib
- Optional: Ollama (`qwen3.5:4b` or whatever `llm.model` is) only when
  `llm_feedback = true`

`pyproject.toml` extra list does not change. `scripts/setup.ps1` does not change.

---

## 8. CPU, RAM, GPU, latency

Machine context (verified from Ultron docs): Windows 11, Ryzen 9 8940HX, 24 GB,
RTX 5060 Laptop 8 GB.

| Path | Expected cost | Label |
|---|---|---|
| Insert + `SUM` | Milliseconds, CPU, no GPU | Proposed |
| Rule status | Negligible | Proposed |
| Optional `complete()` | One short Ollama call; typically 1–5 s on this box; no extra VRAM load beyond the already-resident model | Proposed |
| FastAPI + Streamlit + GPT-4 port | Extra processes + cloud RTT; not chosen | Proposed |

The tool stays on the existing tool-runner thread. It must not block the Eel loop or
the mic callback (already guaranteed by `Runner`).

`timeout_s`: 20 s without LLM, 60 s with LLM polish. Hard cap remains
`tools.tool_timeout_s` (180).

---

## 9. Error handling and fallback

| Case | Behaviour |
|---|---|
| `water.enabled = false` | Tools absent; phrase misses; LLM may chat but cannot write a row |
| `store is None` | Factory omits tools (same as notes) |
| Amount missing / not a number | Phrase does not match; user can retry |
| Amount out of range | `ToolResult.failed` with the limit spoken |
| Unit unknown | pydantic reject → failed, nothing inserted |
| DB error | failed, logged, no crash |
| `complete` missing or `llm_feedback = false` | Rule sentence only |
| `ProviderError` / empty / timeout | Rule sentence only; log a warning |
| Repeated logs | Each is a new row; today is the sum |
| Clear data | `Store.clear("water")` deletes the table rows |

Cancellation: the tool is a single insert + optional LLM call. If the runner deadline
fires, the insert may already have landed; the spoken reply is the runner’s timeout
message. Tests will cover “LLM raises after insert” so the row is not rolled back
(logging succeeded; only polish failed). **Proposed.**

---

## 10. Privacy and security

**Proposed engineering improvement** unless noted.

- Intake rows stay in the local `ultron.db` (D-008 / D-022).
- No new cloud credential. If the user already set a cloud LLM, polish may leave the
  machine — same as any other `complete()` call. Default provider is Ollama.
- Do not put amounts in DEBUG logs beyond the existing redacting audit (`args_redacted`).
- No model-generated SQL or shell. The tool builds the `INSERT` / `SELECT`.
- No medical claims. No invented body-weight advice.
- Validate every argument with pydantic (`extra="forbid"`).
- Single-user table: nothing is exposed on a network port (unlike tutorial FastAPI).

Health-adjacent data is still personal. The Data card wipe path must include `water`
once the table exists.

---

## 11. Tests

New `tests/test_water.py` plus small updates listed in §6. No microphone, camera, or
live Ollama in the default suite.

| Case | Assertion |
|---|---|
| Normal log 250 ml | Row stored; today total 250; message contains 250 and the goal |
| Two logs 250 + 250 | Today total 500 |
| Glass unit | `amount=2, unit=glass` → 500 ml with default `glass_ml` |
| Liter unit | `1 liter` → 1000 ml |
| `water_status` empty day | ok, says nothing logged / 0 |
| Invalid 0 / negative | pydantic or tool failed; no row |
| Over `max_ml_per_log` | failed; no row |
| `complete()` success | spoken text is the model string; numbers still from the store |
| `complete()` raises | row exists; rule sentence spoken |
| `llm_feedback=false` | `complete` is not called |
| `enabled=false` | factory registry has no `log_water` |
| Phrase routing | listed utterances → `log_water` / `water_status` |
| Reminder phrase unchanged | `remind me to drink water in 30 minutes` → `create_reminder` |
| Migration | fresh DB has schema id 3 and table `water_intake` |
| `Store.clear("water")` | rows gone; other tables intact |
| Config override | `ULTRON_WATER__GOAL_ML` / toml `[water]` |

Integration / live (manual, not claimed as passed):

- Speak “I drank 250 ml” with the mic and confirm the reply + a DB row.
- Typed panel: same phrase while wake-word is on.
- Ollama down: log still succeeds.
- `remind me to drink water in 1 minute`: existing scheduler still fires.

---

## 12. Acceptance criteria

Implementation is done only when **all** of the following are true:

1. Approach C is in the tree: no FastAPI, Streamlit, LangChain, or new OpenAI key.
2. `I drank 250 ml` (typed) inserts 250 ml and speaks today’s total and the goal.
3. A second log the same day adds to the total; the spoken analysis uses the **sum**.
4. `water status` does not insert a row.
5. Out-of-range amounts are refused.
6. With Ollama stopped or `complete` raising, the log still persists and a rule
   sentence is spoken.
7. `[water] enabled = false` removes the tools; the rest of the assistant starts.
8. `remind me to drink water in 30 minutes` is still a reminder.
9. `pytest` for the new tests plus `tests/test_memory.py` / router / config is run;
   only executed results are reported.
10. Docs listed in §6 are updated. No credentials in those files.

---

## 13. Conflicts with existing decisions

| Decision | Tutorial | Ultron choice |
|---|---|---|
| D-003 one Eel panel | Streamlit | No second UI |
| D-007 secrets | Pasted `OPENAI_API_KEY` | No new key |
| D-022 one SQLite file | `water_tracker.db` | `003_water.sql` in `ultron.db` |
| D-026 / D-027 no LangChain | `ChatOpenAI` | `complete()` + rules |
| ARCHITECTURE “deterministic first” | LLM required for feedback | Rules first, LLM optional |

Least disruptive solution: **C**.

---

## 14. Missing information

None of these block approach C.

| Gap | Impact | Needed only if |
|---|---|---|
| Official repo / exact `requirements.txt` pins | None for C | You choose A or B |
| Official captions | Spoken walkthrough (V2) already covers the live coding | You want word-for-word quotes |
| Pasted Streamlit `else` block | Charts are out of v1 anyway | You want a tutorial-faithful dashboard |
| Video duration / publish date | Docs only | — |
| Sex-specific goal ranges | v1 uses one configurable `goal_ml` | You want those ranges in config |
| Preferred glass size | Default 250 ml | You want a different default |
| Whether a Data-card row list is wanted in v1 | Spoken totals work without it | You ask for it |
| Recurring hydration nag | Outro-only in the tutorial | You ask for a repeating reminder |

If you prefer A or B, the official tree (or a zip of the instructor project) is
required so we are not copying an unofficial student fork.

---

## 15. Implementation order (after approval)

1. Migration + `Store` methods + memory tests.
2. `WaterSettings` + example config.
3. `ultron/tools/water.py` + factory + unit tests (fake `complete`).
4. Phrases + router tests.
5. Docs (ARCHITECTURE, DECISIONS D-028, TESTING, USER_GUIDE, README).
6. Run the targeted pytest modules, then the full suite if those pass.
7. Report actual commands and outcomes. No claim that unrun tests passed.

No commit unless you ask.

---

## 16. Approval

**C approved and implemented** on 2026-10-24. Data-card count + delete is included so
water logs can be wiped with the other tables. A per-row list, panel chart, recurring
nag, and sex-specific goals were not added.
