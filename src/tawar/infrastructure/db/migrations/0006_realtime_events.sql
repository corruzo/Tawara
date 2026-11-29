CREATE TABLE IF NOT EXISTS realtime_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL CHECK (topic IN ('audit', 'users')),
    event_type TEXT NOT NULL CHECK (event_type IN ('audit.changed', 'users.changed')),
    audit_seq INTEGER NOT NULL REFERENCES audit_log(seq) ON DELETE CASCADE,
    created_at_utc TEXT NOT NULL,
    UNIQUE (topic, audit_seq)
);

CREATE INDEX IF NOT EXISTS idx_realtime_event_topic_id
    ON realtime_event(topic, id);
