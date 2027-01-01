CREATE TABLE IF NOT EXISTS memory_decisions (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    query TEXT NOT NULL,
    summary TEXT NOT NULL,
    evidence TEXT NOT NULL,
    confidence TEXT NOT NULL,
    action TEXT NOT NULL,
    priority TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS memory_decisions_at
    ON memory_decisions (at DESC, id DESC);
