CREATE TABLE IF NOT EXISTS water_intake (
    id INTEGER PRIMARY KEY,
    intake_ml INTEGER NOT NULL,
    logged_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS water_intake_logged
    ON water_intake (logged_at, id);
