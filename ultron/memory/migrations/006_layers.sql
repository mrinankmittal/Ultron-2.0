CREATE TABLE IF NOT EXISTS memory_session (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    updated_at REAL NOT NULL,
    process TEXT NOT NULL,
    project TEXT NOT NULL,
    workflow TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_episodes (
    id INTEGER PRIMARY KEY,
    started_at REAL NOT NULL,
    ended_at REAL,
    process TEXT NOT NULL,
    project TEXT NOT NULL,
    workflow TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS memory_episodes_open
    ON memory_episodes (ended_at, id DESC);

CREATE TABLE IF NOT EXISTS memory_facts (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_procedures (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    steps TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
