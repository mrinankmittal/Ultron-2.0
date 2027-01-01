CREATE TABLE IF NOT EXISTS workspace_context (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    process TEXT NOT NULL,
    title TEXT NOT NULL,
    project TEXT NOT NULL,
    workflow TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS workspace_context_at
    ON workspace_context (at DESC, id DESC);
