DROP INDEX IF EXISTS idx_realtime_event_topic_id;

CREATE TABLE realtime_event_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL CHECK (topic IN ('audit', 'users', 'inventory')),
    event_type TEXT NOT NULL CHECK (
        event_type IN ('audit.changed', 'users.changed', 'inventory.changed')
    ),
    audit_seq INTEGER NOT NULL REFERENCES audit_log(seq) ON DELETE CASCADE,
    created_at_utc TEXT NOT NULL,
    UNIQUE (topic, audit_seq)
);

INSERT INTO realtime_event_new (id, topic, event_type, audit_seq, created_at_utc)
SELECT id, topic, event_type, audit_seq, created_at_utc
FROM realtime_event
ORDER BY id ASC;

DROP TABLE realtime_event;
ALTER TABLE realtime_event_new RENAME TO realtime_event;

CREATE INDEX idx_realtime_event_topic_id
    ON realtime_event(topic, id);
