CREATE TABLE IF NOT EXISTS notice_queue (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    marker TEXT NOT NULL UNIQUE,
    priority TEXT NOT NULL,
    summary TEXT NOT NULL,
    delivered_at REAL
);
