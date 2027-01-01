# ULTRON 2.0 — Agent catalog

**Status: removed (D-036).** The D-034 28-role overlay is gone.

Ultron is still one assistant with a phrase router and tools. There is no
`list agents` command and no separate agent processes.

What stayed:

- Research (`research_topic`, `deep_research`)
- Travel (`plan_trip`)
- Water (`log_water`, `water_status`)
- Video / meetings (`analyze_media`, `ask_meeting`)
- Coding (`code_assist`)
- Weather, news, WhatsApp, notes, tasks, documents, desktop tools

What was removed:

- `ultron/agents` catalog / registry / task log
- `list_agents` and its phrases
- `[agents]` settings

The `agent_tasks` SQLite table may still exist on this machine from migration
004. Nothing writes to it now.

Phase 3 adds one `consult` tool (`think about …`). It reads the workspace
session and stored memory, writes a short decision row, and may recommend
research or a code check. It does not restore the role catalog and it does
not run those tools itself.

Phase 5 adds `delegate …` / `offer a fix`. That stores one offer for pytest,
a file review, or a research lookup. `go ahead` is confirm-gated and then
runs the registered tool. It does not offer writes, sends, or a shell.

Phase 6 speaks those commands through the existing microphone and wake gate.
`quiet hours from 10 pm to 7 am` queues routine notices instead of saying
them. A question you just asked is still answered.

Phase 7 shows the current workspace, the notice queue, recent decisions, and
a waiting offer on the panel beside the hologram.

Phase 8 adds no tools. `tests/test_sovereign_proof.py` checks that older
commands still route, shutdown still asks, and a delegation cannot write,
send, or shut down.
