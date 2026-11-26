-- Migración 0005: nombre visible del usuario para perfiles e iniciales
ALTER TABLE user ADD COLUMN display_name TEXT NOT NULL DEFAULT '';
UPDATE user SET display_name = username WHERE display_name = '';
