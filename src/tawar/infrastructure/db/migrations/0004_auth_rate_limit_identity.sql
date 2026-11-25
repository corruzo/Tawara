-- Keep a one-way identity key so unknown usernames/IDs can be throttled without
-- retaining raw submitted identifiers in the attempt log.
ALTER TABLE login_attempt ADD COLUMN identifier_key TEXT;

CREATE INDEX IF NOT EXISTS idx_login_attempt_identity
    ON login_attempt(identifier_key, at_utc);
