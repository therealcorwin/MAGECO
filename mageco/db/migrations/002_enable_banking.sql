-- mageco/db/migrations/002_enable_banking.sql
-- Support pour Open Banking (Enable Banking), configuration et connexions bancaires

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS bank_connections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL DEFAULT 'enable_banking',
    aspsp_name TEXT NOT NULL,
    aspsp_country TEXT NOT NULL,
    session_id TEXT NOT NULL UNIQUE,
    status TEXT DEFAULT 'ACTIVE',
    accounts_metadata TEXT,
    last_sync TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    expires_at TEXT
);

-- Colonnes de liaison pour les comptes bancaires synchronisés par API
ALTER TABLE accounts ADD COLUMN external_id TEXT;
ALTER TABLE accounts ADD COLUMN connection_id INTEGER REFERENCES bank_connections(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_accounts_external_id ON accounts(external_id);
CREATE INDEX IF NOT EXISTS idx_accounts_connection_id ON accounts(connection_id);
CREATE INDEX IF NOT EXISTS idx_bank_connections_session ON bank_connections(session_id);

