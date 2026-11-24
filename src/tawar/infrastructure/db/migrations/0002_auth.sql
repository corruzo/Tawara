-- Migración 0002: Usuarios, sesiones e intentos de login
CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    role TEXT NOT NULL,
    secret_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    failed_count INTEGER NOT NULL DEFAULT 0,
    locked_until_utc TEXT,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES user(id),
    device_id TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    last_seen_at_utc TEXT NOT NULL,
    locked_at_utc TEXT,
    revoked_at_utc TEXT
);

CREATE TABLE IF NOT EXISTS login_attempt (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    ip TEXT NOT NULL,
    user_id INTEGER REFERENCES user(id),
    success INTEGER NOT NULL,
    at_utc TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_session_user ON session(user_id);
CREATE INDEX IF NOT EXISTS idx_login_attempt_device ON login_attempt(device_id, at_utc);
CREATE INDEX IF NOT EXISTS idx_login_attempt_ip ON login_attempt(ip, at_utc);
