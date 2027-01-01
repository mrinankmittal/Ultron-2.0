CREATE TABLE IF NOT EXISTS agent_tasks (
    id TEXT PRIMARY KEY,
    parent_id TEXT,
    correlation_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    args_redacted TEXT NOT NULL,
    state TEXT NOT NULL,
    started_at REAL NOT NULL,
    finished_at REAL,
    duration_ms INTEGER,
    status TEXT,
    message TEXT
);

CREATE INDEX IF NOT EXISTS agent_tasks_started
    ON agent_tasks (started_at DESC, id);
